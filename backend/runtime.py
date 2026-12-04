"""Liga o coordenador à rede e à interface local (um único processo/worker).

Tarefas assíncronas tratam somente I/O e temporização; toda mutação do estado
acontece no coordenador, dentro do mesmo laço de eventos.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

from .adapters.udp import UdpGateway
from .application.coordinator import Coordinator
from .settings import Settings


class WsClient:
    def __init__(self, cid: str, queue_size: int) -> None:
        self.cid = cid
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=queue_size)
        self.needs_snapshot = True
        self.snapshot_reason = "conexao"


def dumps(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


class Runtime:
    def __init__(self, settings: Settings, coordinator: Coordinator | None = None, open_sockets: bool = True) -> None:
        self.settings = settings
        self.open_sockets = open_sockets
        self.gateway: UdpGateway | None = None
        self.coord = coordinator or Coordinator(settings)
        self.clients: dict[str, WsClient] = {}
        self._work = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        self.oversize = {"delta": 0, "snapshot": 0}

    # ------------------------------------------------------------------ ciclo
    async def start(self) -> None:
        coord = self.coord
        net = self.settings.network
        coord.wake = self._work.set
        if self.open_sockets:
            self.gateway = UdpGateway(self.settings.routes, bool(net.get("broadcast_enabled", False)),
                                      bool(net.get("udp_shared_ports", False)))
            coord.sender = self.gateway.send
            await self._open("principal", net["m3_udp_bind"], coord.on_main,
                             self.settings.limits.get("main_socket_receive_buffer_bytes", 1048576), primary=True)
            cep = self.settings.cep_limits
            if net.get("m5_cep_isolation", "processo") == "processo":
                self._start_cep_worker()
            else:
                info = await self._open("cep", net["m5_cep_bind"], coord.on_cep, cep.socket_receive_buffer_requested_bytes)
                if info and info.get("rcvbuf_efetivo", 0) < cep.socket_receive_buffer_minimum_bytes:
                    coord.degrade("cep_buffer", f"SO_RCVBUF efetivo {info['rcvbuf_efetivo']} bytes abaixo do mínimo de "
                                  f"projeto {cep.socket_receive_buffer_minimum_bytes}", hold=True)
            tr06 = net.get("m6_tr06", {})
            if tr06.get("enabled", False) and tr06.get("bind"):
                await self._open("m6_tr06", tr06["bind"], coord.on_m6tr06)
            m1 = net.get("m1_heitor", {})
            if m1.get("enabled", True) and m1.get("bind"):
                await self._open("m1", m1["bind"], coord.on_m1)
            for endpoint, profile in self.settings.external_profiles:
                pid = profile.get("profile_id", "?")
                if pid in coord.external:
                    await self._open(f"externo:{pid}", endpoint["bind"],
                                     lambda data, addr, pid=pid: coord.on_external(pid, data, addr))
        coord.start()
        loop = asyncio.get_running_loop()
        self._tasks = [loop.create_task(self._processor(), name="m3-processador"),
                       loop.create_task(self._periodic(0.05, coord.tick), name="m3-temporizadores"),
                       loop.create_task(self._periodic(self.settings.limits["ui_update_ms"] / 1000.0, self.flush_now),
                                        name="m3-lotes-ui")]

    def _start_cep_worker(self) -> None:
        """ADR-09: adaptador CEP em processo dedicado; lotes chegam por pipe anônimo privado."""
        import multiprocessing
        import threading

        from .adapters.cep_ingress import run_worker, worker_config

        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe(duplex=True)
        self._cep_conn = parent
        self._cep_proc = ctx.Process(target=run_worker, args=(child, worker_config(self.settings)),
                                     name="m3-adaptador-cep", daemon=True)
        self._cep_proc.start()
        child.close()
        loop = asyncio.get_running_loop()
        coord = self.coord

        def reader() -> None:
            while True:
                try:
                    batch = parent.recv()
                except (EOFError, OSError):
                    try:
                        loop.call_soon_threadsafe(coord.cep_worker_down)
                    except RuntimeError:
                        pass
                    return
                try:
                    loop.call_soon_threadsafe(coord.on_cep_batch, batch)
                except RuntimeError:
                    return

        threading.Thread(target=reader, name="m3-leitor-cep", daemon=True).start()

    def _stop_cep_worker(self) -> None:
        proc = getattr(self, "_cep_proc", None)
        if proc is None:
            return
        try:
            self._cep_conn.send("parar")
        except (OSError, ValueError):
            pass
        proc.join(2)
        if proc.is_alive():
            proc.terminate()
        self._cep_conn.close()
        self._cep_proc = None

    async def _open(self, name: str, bind: dict[str, Any], handler, rcvbuf: int | None = None,
                    primary: bool = False) -> dict[str, Any] | None:
        assert self.gateway is not None
        try:
            info = await self.gateway.open_input(bind["host"], int(bind["port"]), handler, rcvbuf, primary)
        except OSError as exc:
            # Erro de uma interface isolada bloqueia só essa interface e é diagnosticado.
            self.coord.sockets[name] = {"bind": f"{bind['host']}:{bind['port']}", "ok": False, "erro": str(exc)}
            self.coord.degrade(f"socket_{name}", f"porta UDP {bind['host']}:{bind['port']} indisponível: {exc}", hold=True)
            return None
        self.coord.sockets[name] = info
        self.coord.log("info", "rede", f"Entrada UDP '{name}' em {info['bind']}"
                       + (f" (SO_RCVBUF solicitado {info['rcvbuf_solicitado']}, efetivo {info['rcvbuf_efetivo']})"
                          if "rcvbuf_solicitado" in info else ""))
        return info

    async def stop(self) -> None:
        self.coord.stop()
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []
        self._stop_cep_worker()
        if self.gateway is not None:
            self.gateway.close()
        self.coord._set_state("PARADO")

    async def _processor(self) -> None:
        coord = self.coord
        while True:
            await self._work.wait()
            self._work.clear()
            while coord.has_work():
                coord.process(256)
                await asyncio.sleep(0)       # devolve o laço à recepção entre lotes

    async def _periodic(self, period: float, fn) -> None:
        loop = asyncio.get_running_loop()
        next_t = loop.time() + period
        while True:
            await asyncio.sleep(max(0.0, next_t - loop.time()))
            next_t = max(next_t + period, loop.time())
            try:
                fn()
            except Exception as exc:        # um ciclo com falha não derruba o serviço
                self.coord.log("erro", "serviço", f"Falha em ciclo periódico: {exc!r}")

    # -------------------------------------------------------------- interface
    def add_client(self) -> WsClient | None:
        cid = self.coord.client_connected()
        if cid is None:
            return None
        client = WsClient(cid, self.settings.limits["ws_queue_per_client"])
        self.clients[cid] = client
        self.flush_now()
        return client

    def remove_client(self, client: WsClient) -> None:
        self.clients.pop(client.cid, None)
        self.coord.client_gone(client.cid)

    def request_resync(self, client: WsClient, reason: str) -> None:
        client.needs_snapshot = True
        client.snapshot_reason = reason
        self.coord.client_resync(client.cid, reason)
        self.flush_now()

    def flush_now(self) -> None:
        """Um lote por revisão; cliente lento ressincroniza em vez de acumular dados."""
        coord = self.coord
        delta = coord.flush()
        limits = self.settings.limits
        if delta is not None and any(not c.needs_snapshot for c in self.clients.values()):
            text = dumps(delta)
            if len(text.encode("utf-8")) > limits["ui_delta_limit_bytes"]:
                self.oversize["delta"] += 1
                coord.degrade("delta_ui", "delta acima do limite configurado: clientes ressincronizados por snapshot")
                for client in self.clients.values():
                    if not client.needs_snapshot:
                        client.needs_snapshot, client.snapshot_reason = True, "delta_excede_limite"
            else:
                for client in self.clients.values():
                    if client.needs_snapshot:
                        continue
                    try:
                        client.queue.put_nowait(text)
                        coord.client_sent(client.cid)
                    except asyncio.QueueFull:
                        client.needs_snapshot, client.snapshot_reason = True, "fila_do_cliente_cheia"
                        coord.client_resync(client.cid, "fila_do_cliente_cheia")
        pending = [c for c in self.clients.values() if c.needs_snapshot]
        if not pending:
            return
        snapshot = coord.snapshot()
        for client in pending:
            snapshot["motivo"] = client.snapshot_reason
            snapshot["cliente"] = client.cid
            text = dumps(snapshot)
            while not client.queue.empty():          # descarta deltas obsoletos: o snapshot os substitui
                client.queue.get_nowait()
            if len(text.encode("utf-8")) > limits["ui_snapshot_limit_bytes"]:
                self.oversize["snapshot"] += 1
                coord.degrade("snapshot_ui", "snapshot acima do limite configurado: não enviado (sem truncar JSON)")
                text = dumps({"type": "error", "codigo": "snapshot_excede_limite", "rev": snapshot["rev"]})
            client.queue.put_nowait(text)
            client.needs_snapshot = False
