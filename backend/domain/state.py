"""Estado único do M3: inventário de MUs e séries RMS com retenção limitada.

Cobre M3-RF-01..04 (inventário, gráfico por MU, descoberta automática) e
M3-RQ-03 (capacidades explícitas). Não faz I/O: é mutado apenas pelo
coordenador de aplicação.
"""
from __future__ import annotations

from collections import deque
from enum import Enum

from backend.config import Limits
from backend.domain.models import QUANTITY, UNIT, Measurement, Reception

Point = tuple[int, float]  # (instante de recepção em ms epoch, valor RMS em A)


class Outcome(Enum):
    NEW_MU = "new_mu"
    UPDATED = "updated"
    OUT_OF_ORDER = "out_of_order"  # repetida ou atrasada: não regride o estado
    CAPACITY = "mu_capacity"  # limite de MUs atingido: diagnóstico explícito


class MuState:
    __slots__ = ("mu_id", "asset_id", "session_id", "last_sequence", "last_rx_mono",
                 "measured_at", "series", "pending", "truncated")

    def __init__(self, mu_id: str, asset_id: str | None) -> None:
        self.mu_id = mu_id
        self.asset_id = asset_id
        self.session_id = ""
        self.last_sequence = -1
        self.last_rx_mono = 0.0
        self.measured_at: str | None = None
        self.series: dict[str, deque[Point]] = {}
        self.pending: dict[str, list[Point]] = {}
        self.truncated = 0


class SupervisorState:
    def __init__(self, limits: Limits, mu_assets: dict[str, str]) -> None:
        self._limits = limits
        self._mu_assets = mu_assets
        self._mus: dict[str, MuState] = {}
        self.revision = 0
        self._drained_revision = 0

    def apply_measurement(self, m: Measurement, rx: Reception) -> Outcome:
        mu = self._mus.get(m.mu_id)
        outcome = Outcome.UPDATED
        if mu is None:
            if len(self._mus) >= self._limits.max_mus:
                return Outcome.CAPACITY
            # Descoberta pela primeira mensagem válida; vínculo vem só do catálogo.
            mu = self._mus[m.mu_id] = MuState(m.mu_id, self._mu_assets.get(m.mu_id))
            outcome = Outcome.NEW_MU
        elif m.session_id == mu.session_id and m.sequence <= mu.last_sequence:
            return Outcome.OUT_OF_ORDER
        # Sessão nova (reinício do emissor) mantém a mesma MU e reinicia a sequência.
        mu.session_id = m.session_id
        mu.last_sequence = m.sequence
        mu.last_rx_mono = rx.mono
        mu.measured_at = m.measured_at
        horizon = rx.wall_ms - self._limits.history_seconds * 1000
        for s in m.samples:  # fase ausente permanece ausente: nenhum zero sintético
            series = mu.series.setdefault(s.channel, deque())
            point = (rx.wall_ms, s.value)
            series.append(point)
            mu.pending.setdefault(s.channel, []).append(point)
            while series and series[0][0] < horizon:
                series.popleft()
            while len(series) > self._limits.max_points_per_series:
                series.popleft()
                mu.truncated += 1
        self.revision += 1
        return outcome

    def _meta(self, mu: MuState, now_mono: float) -> dict:
        age_ms = int((now_mono - mu.last_rx_mono) * 1000)
        return {
            "mu_id": mu.mu_id,
            "asset_id": mu.asset_id,
            "linked": mu.asset_id is not None,
            "session_id": mu.session_id,
            "quantity": QUANTITY,
            "unit": UNIT,
            "time_reference": "reception",  # eixo do tempo = recepção no M3
            "measured_at": mu.measured_at,
            "age_ms": age_ms,
            "quality": "stale" if age_ms > self._limits.state_stale_ms else "good",
            "history_truncated": mu.truncated,
        }

    def snapshot(self, now_mono: float) -> list[dict]:
        """Estado completo. Chamar logo após drain_delta() para alinhar revisões."""
        return [
            {**self._meta(mu, now_mono),
             "channels": {ch: list(pts) for ch, pts in sorted(mu.series.items())}}
            for mu in self._mus.values()
        ]

    def drain_delta(self, now_mono: float) -> tuple[int, int, list[dict]]:
        """Pontos novos desde a drenagem anterior: (revisão inicial, final, MUs)."""
        start, self._drained_revision = self._drained_revision, self.revision
        mus = []
        for mu in self._mus.values():
            mus.append({**self._meta(mu, now_mono), "points": mu.pending})
            mu.pending = {}
        return start, self.revision, mus

    @property
    def mu_count(self) -> int:
        return len(self._mus)
