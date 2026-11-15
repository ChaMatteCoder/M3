"""Coordenador de aplicação: único dono das mutações do estado do M3.

Recepção UDP e simuladores entram por `submit_datagram`; a UI recebe um
snapshot ao conectar e depois lotes de deltas a cada `ui_update_ms`. Tudo roda
em um único loop asyncio (um worker), então não há coleções compartilhadas
entre threads.
"""
from __future__ import annotations

import asyncio
import json
import time
from collections import Counter, deque

from backend.adapters.contract import ContractDecoder, ContractError, to_measurement
from backend.config import Settings
from backend.domain.models import Reception
from backend.domain.state import Outcome, SupervisorState

_BATCH = 64  # datagramas processados antes de ceder o loop


class TooManyClients(Exception):
    pass


class Coordinator:
    def __init__(self, settings: Settings) -> None:
        self._limits = settings.limits
        self._catalog_revision = settings.catalog_revision
        self.state = SupervisorState(settings.limits, settings.mu_assets)
        self._decoder = ContractDecoder(settings.schema_path, settings.limits.max_datagram_bytes,
                                        settings.limits.max_json_depth)
        self._queue: deque[tuple[bytes, Reception]] = deque()
        self._wake = asyncio.Event()
        self._clients: set[asyncio.Queue[str]] = set()
        self.counters: Counter[str] = Counter()
        self._rejections: deque[dict] = deque(maxlen=20)

    # ---- entrada (mesmo caminho para rede e simuladores) -------------------
    def submit_datagram(self, raw: bytes, origin: str, mono: float, wall_ms: int) -> None:
        self.counters["received"] += 1
        if len(self._queue) >= self._limits.telemetry_queue:
            self._queue.popleft()  # política: descartar a mais antiga, contando a perda
            self.counters["dropped_queue_overflow"] += 1
        self._queue.append((raw, Reception(mono, wall_ms, origin)))
        self._wake.set()

    def _process(self, raw: bytes, rx: Reception) -> None:
        if (time.monotonic() - rx.mono) * 1000 > self._limits.telemetry_max_age_ms:
            self.counters["dropped_queue_age"] += 1
            return
        try:
            message = self._decoder.decode(raw)
            if message["type"] != "measurement":
                # Válida no contrato, mas ainda sem tratamento nesta base.
                self.counters[f"unhandled_{message['type']}"] += 1
                return
            outcome = self.state.apply_measurement(to_measurement(message), rx)
        except ContractError as exc:
            self._reject(rx, exc.code, exc.detail)
            return
        if outcome in (Outcome.OUT_OF_ORDER, Outcome.CAPACITY):
            self._reject(rx, outcome.value, "")
        else:
            self.counters["accepted"] += 1

    def _reject(self, rx: Reception, code: str, detail: str) -> None:
        self.counters[f"rejected_{code}"] += 1
        self._rejections.append({"t": rx.wall_ms, "origin": rx.origin, "code": code,
                                 "detail": detail[:200]})

    def process_pending(self, limit: int | None = None) -> None:
        count = 0
        while self._queue and (limit is None or count < limit):
            self._process(*self._queue.popleft())
            count += 1

    # ---- projeção para a UI -------------------------------------------------
    def _diagnostics(self) -> dict:
        return {"counters": dict(self.counters), "queue_depth": len(self._queue),
                "recent_rejections": list(self._rejections), "ui_clients": len(self._clients)}

    def _envelope(self, kind: str, **body: object) -> str:
        return json.dumps({"kind": kind, "server_time_ms": time.time_ns() // 1_000_000,
                           **body, "diagnostics": self._diagnostics()},
                          separators=(",", ":"), allow_nan=False)

    def snapshot_message(self) -> str:
        """Drena deltas para os clientes atuais e devolve um snapshot na mesma revisão."""
        self._broadcast_delta()
        limits = self._limits
        return self._envelope(
            "snapshot", revision=self.state.revision, catalog_revision=self._catalog_revision,
            limits={"history_seconds": limits.history_seconds, "ui_update_ms": limits.ui_update_ms,
                    "state_stale_ms": limits.state_stale_ms, "max_mus": limits.max_mus},
            mus=self.state.snapshot(time.monotonic()))

    def _broadcast_delta(self) -> None:
        start, end, mus = self.state.drain_delta(time.monotonic())
        if not self._clients:
            return
        text = self._envelope("delta", from_revision=start, to_revision=end, mus=mus)
        for client in self._clients:
            if client.full():
                self._needs_resync(client)
            else:
                client.put_nowait(text)

    def _needs_resync(self, client: asyncio.Queue[str]) -> None:
        """Cliente lento: descarta o acumulado e pede novo snapshot (sem fila ilimitada)."""
        while not client.empty():
            client.get_nowait()
        client.put_nowait('{"kind":"resync_required"}')
        self.counters["ui_resync"] += 1

    def attach_client(self) -> asyncio.Queue[str]:
        if len(self._clients) >= self._limits.max_ws_clients:
            raise TooManyClients
        text = self.snapshot_message()
        client: asyncio.Queue[str] = asyncio.Queue(self._limits.ws_queue_per_client)
        client.put_nowait(text)
        self._clients.add(client)
        return client

    def resync_client(self, client: asyncio.Queue[str]) -> None:
        text = self.snapshot_message()
        while not client.empty():
            client.get_nowait()
        client.put_nowait(text)

    def detach_client(self, client: asyncio.Queue[str]) -> None:
        self._clients.discard(client)

    # ---- tarefas -------------------------------------------------------------
    async def run(self) -> None:
        async with asyncio.TaskGroup() as group:
            group.create_task(self._consume())
            group.create_task(self._tick())

    async def _consume(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            while self._queue:
                self.process_pending(_BATCH)
                await asyncio.sleep(0)

    async def _tick(self) -> None:
        period = self._limits.ui_update_ms / 1000
        while True:
            await asyncio.sleep(period)
            self._broadcast_delta()
