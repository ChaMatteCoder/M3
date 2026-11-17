"""Inventário de MUs, séries RMS e qualidade temporal (M3-RF-01..04, M3-RQ-05).

* Uma MU é criada pela primeira medição válida; mesma identidade atualiza a
  MU existente, nunca cria outra (nem em reinício do emissor).
* As curvas são valores RMS no tempo de RECEPÇÃO do M3 (relógio monotônico
  local projetado em milissegundos de época); o relógio do produtor é
  preservado como proveniência, sem ser misturado entre origens.
* Fase ausente permanece ausente: nenhum zero sintético é criado.
* Projeção limitada: por janela de 50 ms guardam-se no máximo 3 pontos
  (todos, ou mínimo/máximo/último na cadência urgente), com contagem do que
  foi agregado. Isso é projeção declarada, não perda.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

CHANNELS = ("A", "B", "C")


@dataclass(slots=True)
class MeasurementIn:
    """Entrada de aplicação comum a todos os perfis e simuladores."""
    t_rx: float                      # relógio monotônico do M3 na recepção
    profile: str
    origin: str                      # endpoint de rede "ip:porta" (proveniência)
    mu_id: str
    samples: tuple                   # ((canal, ampere_rms), ...)
    node_id: str | None = None
    session_id: str | None = None
    sequence: int | None = None
    message_id: str | None = None
    producer_time: str | None = None
    producer_time_kind: str = "desconhecido"   # utc | contador_bruto | desconhecido
    flags: dict[str, Any] | None = None
    unit_in: str = "A"


class Series:
    """Série limitada de um canal: pontos fechados + janela aberta de 50 ms."""

    __slots__ = ("t", "v", "window_ms", "bucket_ms", "bucket_id", "open", "open_count", "new_t", "new_v",
                 "sent_open", "dirty", "total", "reduced", "last_t", "last_v")

    def __init__(self, window_ms: float, bucket_ms: float, max_points: int) -> None:
        self.t: deque = deque(maxlen=max_points)
        self.v: deque = deque(maxlen=max_points)
        self.window_ms = window_ms
        self.bucket_ms = bucket_ms
        self.bucket_id = -1
        self.open: list[tuple[float, float]] = []
        self.open_count = 0
        self.new_t: list[float] = []
        self.new_v: list[float] = []
        self.sent_open = 0
        self.dirty = False
        self.total = 0
        self.reduced = 0
        self.last_t = 0.0
        self.last_v = 0.0

    def _close(self) -> None:
        t, v, new_t, new_v = self.t, self.v, self.new_t, self.new_v
        for pt, pv in self.open:
            t.append(pt)
            v.append(pv)
            new_t.append(pt)
            new_v.append(pv)
        self.open = []
        self.open_count = 0
        if t:
            limit = t[-1] - self.window_ms
            while t and t[0] < limit:
                t.popleft()
                v.popleft()

    def add(self, t_ms: float, value: float) -> None:
        bucket = int(t_ms // self.bucket_ms)
        if bucket != self.bucket_id:
            self._close()
            self.bucket_id = bucket
        self.open_count += 1
        self.total += 1
        if len(self.open) < 3:
            self.open.append((t_ms, value))
        else:
            # Cadência acima de 3 amostras por janela: preservar mínimo, máximo e último.
            cands = self.open + [(t_ms, value)]
            keep = {min(cands, key=lambda p: p[1]), max(cands, key=lambda p: p[1]), cands[-1]}
            self.open = sorted(keep)
            self.reduced += 1
        self.last_t, self.last_v = t_ms, value
        self.dirty = True

    def take_delta(self) -> dict[str, Any] | None:
        """Lote incremental: 'cut' remove do cliente a cauda provisória já enviada."""
        if not self.dirty:
            return None
        cut = self.sent_open
        t = self.new_t + [p[0] for p in self.open]
        v = self.new_v + [p[1] for p in self.open]
        self.new_t, self.new_v = [], []
        self.sent_open = len(self.open)
        self.dirty = False
        return {"cut": cut, "t": [round(x) for x in t], "v": v}

    def full(self) -> dict[str, Any]:
        """Janela completa (snapshot). Chamar logo após take_delta para manter 'cut' coerente."""
        return {"t": [round(x) for x in self.t] + [round(p[0]) for p in self.open],
                "v": list(self.v) + [p[1] for p in self.open]}

    def points(self) -> int:
        return len(self.t) + len(self.open)


@dataclass(slots=True)
class MuRecord:
    mu_id: str
    profile: str
    origin: str
    node_id: str | None
    session_id: str | None
    first_seen_ms: float
    asset_id: str | None
    last_rx_ms: float = 0.0
    last_rx_mono: float = 0.0
    last_sequence: int | None = None
    quality: str = "atual"            # atual | desatualizada
    channels: dict[str, Series] = field(default_factory=dict)
    producer_time: str | None = None
    producer_time_kind: str = "desconhecido"
    flags: dict[str, Any] | None = None
    unit_in: str = "A"
    accepted: int = 0
    late: int = 0
    sessions: int = 1
    retired_sessions: list[str] = field(default_factory=list)

    def meta(self) -> dict[str, Any]:
        return {"id": self.mu_id, "perfil": self.profile, "origem": self.origin, "no": self.node_id,
                "sessao": self.session_id, "ativo": self.asset_id, "primeira_ms": self.first_seen_ms,
                "ultima_ms": self.last_rx_ms, "qualidade": self.quality, "grandeza": "current_rms", "unidade": "A",
                "unidade_origem": self.unit_in, "ref_tempo": "recepcao_m3", "tempo_produtor": self.producer_time,
                "tempo_produtor_tipo": self.producer_time_kind, "flags": self.flags, "aceitas": self.accepted,
                "tardias": self.late, "sessoes": self.sessions, "seq": self.last_sequence,
                "ultimo": {ch: [round(s.last_t), s.last_v] for ch, s in self.channels.items()},
                "amostras": {ch: s.total for ch, s in self.channels.items()},
                "agregadas": {ch: s.reduced for ch, s in self.channels.items()}}


class Inventory:
    def __init__(self, max_mus: int, history_seconds: float, bucket_ms: float, max_points: int,
                 stale_ms: float, mu_asset: dict[str, str], mu_producer: dict[str, str]) -> None:
        self.max_mus = max_mus
        self.window_ms = history_seconds * 1000.0
        self.bucket_ms = bucket_ms
        self.max_points = max_points
        self.stale_s = stale_ms / 1000.0
        self.mu_asset = mu_asset
        self.mu_producer = mu_producer
        self.mus: dict[str, MuRecord] = {}
        self.dirty: set[str] = set()
        self.capacity_rejections = 0

    def apply(self, m: MeasurementIn, wall_ms: float) -> str:
        """Aplica uma medição validada. Resultado: criada | atualizada | tardia |
        capacidade | origem_conflitante | sessao_anterior."""
        mu = self.mus.get(m.mu_id)
        expected = self.mu_producer.get(m.mu_id)
        if expected is not None and m.node_id is not None and m.node_id != expected:
            return "origem_conflitante"
        created = False
        if mu is None:
            if len(self.mus) >= self.max_mus:
                self.capacity_rejections += 1
                return "capacidade"
            mu = MuRecord(mu_id=m.mu_id, profile=m.profile, origin=m.origin, node_id=m.node_id,
                          session_id=m.session_id, first_seen_ms=wall_ms, asset_id=self.mu_asset.get(m.mu_id))
            self.mus[m.mu_id] = mu
            created = True
        else:
            if m.node_id != mu.node_id or m.profile != mu.profile:
                return "origem_conflitante"      # mesma identidade vinda de outra instância/perfil
            if m.session_id != mu.session_id:
                if m.session_id in mu.retired_sessions:
                    mu.late += 1
                    self.dirty.add(mu.mu_id)
                    return "sessao_anterior"
                # Reinício do emissor: novo segmento temporal, mesma MU.
                if mu.session_id is not None:
                    mu.retired_sessions.append(mu.session_id)
                    del mu.retired_sessions[:-8]
                mu.session_id = m.session_id
                mu.sessions += 1
                mu.last_sequence = None
            elif m.sequence is not None and mu.last_sequence is not None and m.sequence <= mu.last_sequence:
                mu.late += 1                     # atrasada/repetida: não faz o gráfico regredir
                self.dirty.add(mu.mu_id)
                return "tardia"
        t_ms = wall_ms
        for channel, value in m.samples:
            series = mu.channels.get(channel)
            if series is None:
                series = mu.channels[channel] = Series(self.window_ms, self.bucket_ms, self.max_points)
            series.add(t_ms, value)
        mu.last_sequence = m.sequence
        mu.last_rx_ms = wall_ms
        mu.last_rx_mono = m.t_rx
        mu.origin = m.origin
        mu.producer_time = m.producer_time
        mu.producer_time_kind = m.producer_time_kind
        mu.flags = m.flags
        mu.unit_in = m.unit_in
        mu.accepted += 1
        mu.quality = "atual"
        self.dirty.add(mu.mu_id)
        return "criada" if created else "atualizada"

    def refresh_quality(self, mono: float) -> list[str]:
        """Marca como desatualizada a MU sem recepção válida há mais de 2 s (limite local)."""
        changed = []
        for mu in self.mus.values():
            if mu.quality == "atual" and mono - mu.last_rx_mono > self.stale_s:
                mu.quality = "desatualizada"
                self.dirty.add(mu.mu_id)
                changed.append(mu.mu_id)
        return changed

    def total_points(self) -> int:
        return sum(s.points() for mu in self.mus.values() for s in mu.channels.values())
