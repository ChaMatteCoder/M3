"""Liga o coordenador à rede e à interface local (um único processo/worker).

Tarefas assíncronas tratam somente I/O e temporização; toda mutação do estado
acontece no coordenador, dentro do mesmo laço de eventos.
"""
from __future__ import annotations

import asyncio
import functools
import json
import time
from typing import Any, Callable

from .adapters.cep_ingress import is_cep_datagram
from .adapters.udp import CrossPortDedup, UdpGateway, local_ipv4s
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


class _TolerantPort:
    """Uma porta da escuta tolerante: descarta o eco dos próprios envios do M3 e registra no diário a primeira
    origem vista, antes do mesmo tratamento da porta principal."""

    def __init__(self, coord: Coordinator, port: int, inner: Callable[[bytes, tuple], None],
                 own_port: int, own_ips: set[str]) -> None:
        self.coord = coord
        self.port = port
        self.inner = inner
        self.own_port = own_port
        self.own_ips = own_ips
        self.info: dict[str, Any] = {"eco_proprio": 0}
        self.sources: set[str] = set()

    def __call__(self, data: bytes, addr: tuple) -> None:
        if addr[1] == self.own_port and (addr[0] in self.own_ips or addr[0].startswith("127.")):
            self.info["eco_proprio"] += 1          # broadcast do próprio M3 (estado ao M4, 100/11 ao M2)
            return
        if addr[0] not in self.sources and len(self.sources) < 64:
            self.sources.add(addr[0])
            self.coord.log("aviso", "rede", f"Escuta tolerante: {addr[0]} enviando para a porta {self.port}, de outro "
                           f"módulo; o M3 trata como se tivesse chegado na {self.own_port}")
        self.inner(data, addr)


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
        # CEP na porta principal: datagramas *_CEP seguem em lotes para o adaptador dedicado.
        self._cep_feed = None
        self._cep_buf: list[tuple[bytes, tuple, float]] = []
        self._cep_flush_armed = False
        self._loop: asyncio.AbstractEventLoop | None = None
        self._xport: CrossPortDedup | None = None

    # ------------------------------------------------------------------ ciclo
    async def start(self) -> None:
        coord = self.coord
        net = self.settings.network
        coord.wake = self._work.set
        self._loop = asyncio.get_running_loop()
        if self.open_sockets:
            self.gateway = UdpGateway(self.settings.routes, bool(net.get("broadcast_enabled", False)),
                                      bool(net.get("udp_shared_ports", False)))
            coord.sender = self.gateway.send
            coord.on_route_change = self.gateway.set_route
            cep = self.settings.cep_limits
            main_bind = net["m3_udp_bind"]
            tolerant = net.get("escuta_tolerante") or {}
            if tolerant.get("enabled", False):
                self._xport = CrossPortDedup(float(tolerant.get("janela_duplicata_ms", 1000)) / 1000.0)
            isolated = net.get("m5_cep_isolation", "processo") == "processo"
            # Tabela de portas do grupo (porta de quem recebe): o CEP do M5 chega na mesma porta do M3.
            shared_ingress = int(net["m5_cep_bind"]["port"]) == int(main_bind["port"])
            rcvbuf = self.settings.limits.get("main_socket_receive_buffer_bytes", 1048576)
            handler = coord.on_main
            if shared_ingress:
                rcvbuf = max(rcvbuf, cep.socket_receive_buffer_requested_bytes)
                handler = self._main_with_cep if isolated else self._main_with_cep_local
            main_info = await self._open("principal", main_bind, self._guard("principal", handler), rcvbuf,
                                         primary=True)
            if shared_ingress:
                cep_info = dict(main_info or {"bind": f"{main_bind['host']}:{main_bind['port']}", "ok": False,
                                              "erro": "porta principal indisponível"})
                if isolated:
                    self._start_cep_worker(cep_info)
                else:
                    coord.sockets["cep"] = dict(cep_info, entrada="porta principal, separada pelo tipo *_CEP")
            elif isolated:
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
                await self._open("m1", m1["bind"], self._guard("m1", coord.on_m1))
            for endpoint, profile in self.settings.external_profiles:
                pid = profile.get("profile_id", "?")
                if pid in coord.external:
                    await self._open(f"externo:{pid}", endpoint["bind"],
                                     lambda data, addr, pid=pid: coord.on_external(pid, data, addr))
            if self._xport is not None:
                await self._open_tolerant(tolerant, main_bind, handler)
        coord.start()
        loop = asyncio.get_running_loop()
        self._tasks = [loop.create_task(self._processor(), name="m3-processador"),
                       loop.create_task(self._periodic(0.05, coord.tick), name="m3-temporizadores"),
                       loop.create_task(self._periodic(self.settings.limits["ui_update_ms"] / 1000.0, self.flush_now),
                                        name="m3-lotes-ui")]

    def _main_with_cep(self, data: bytes, addr: tuple, endpoint: str = "principal") -> None:
        """Porta principal compartilhada com o CEP: só a separação por bytes acontece neste laço."""
        if not is_cep_datagram(data):
            self.coord.on_main(data, addr, endpoint=endpoint)
            return
        self._cep_buf.append((data, addr, time.monotonic()))
        if len(self._cep_buf) >= 64:
            self._flush_cep()
        elif not self._cep_flush_armed and self._loop is not None:
            self._cep_flush_armed = True
            self._loop.call_later(0.002, self._flush_cep)

    def _main_with_cep_local(self, data: bytes, addr: tuple, endpoint: str = "principal") -> None:
        if is_cep_datagram(data):
            self.coord.on_cep(data, addr)
        else:
            self.coord.on_main(data, addr, endpoint=endpoint)

    def _guard(self, name: str, handler: Callable[[bytes, tuple], None]) -> Callable[[bytes, tuple], None]:
        """Com a escuta tolerante, a cópia que já chegou por outra porta do M3 é contada como duplicada."""
        xport = self._xport
        if xport is None:
            return handler
        coord = self.coord

        def guarded(data: bytes, addr: tuple) -> None:
            if xport.duplicate(addr[0], data, name, time.monotonic()):
                coord.cross_port_duplicate(name)
                return
            handler(data, addr)
        return guarded

    async def _open_tolerant(self, cfg: dict[str, Any], main_bind: dict[str, Any], handler) -> None:
        """Escuta tolerante (rede do grupo): também ouve as portas de outros módulos, com o tratamento da porta
        principal, para o colega que publica na própria porta em vez da porta de quem recebe. É opcional: uma
        porta ocupada neste computador fica de fora sem degradar o serviço."""
        assert self.gateway is not None
        coord = self.coord
        own_port = int(main_bind["port"])
        own_ips = local_ipv4s([host for host, _ in self.gateway.routes.values()])
        in_use = {int(str(info["bind"]).rsplit(":", 1)[1]) for info in coord.sockets.values() if info.get("ok")}
        opened = []
        for port in [int(p) for p in cfg.get("portas", [])]:
            if port in in_use:
                continue
            name = f"tolerante:{port}"
            receiver = _TolerantPort(coord, port, self._guard(name, functools.partial(handler, endpoint=name)),
                                     own_port, own_ips)
            try:
                info = await self.gateway.open_input(main_bind["host"], port, receiver)
            except OSError as exc:
                coord.sockets[name] = {"bind": f"{main_bind['host']}:{port}", "ok": False, "opcional": True,
                                       "erro": str(exc)}
                coord.log("aviso", "rede", f"Escuta tolerante na porta {port} indisponível ({exc}); "
                          "o M3 segue recebendo nas portas da tabela")
                continue
            info.update(eco_proprio=0, opcional=True)
            receiver.info = info
            coord.sockets[name] = info
            opened.append(port)
        if opened:
            coord.log("info", "rede", "Escuta tolerante nas portas " + ", ".join(map(str, opened))
                      + f": tratadas como a {own_port}, sem o eco do próprio M3 e sem a cópia que chega por duas portas")

    def _flush_cep(self) -> None:
        self._cep_flush_armed = False
        if not self._cep_buf or self._cep_feed is None:
            return                                   # adaptador ainda subindo: o lote segue no próximo envio
        batch, self._cep_buf = self._cep_buf, []
        try:
            self._cep_feed.send(batch)
        except (OSError, ValueError):
            pass                                     # adaptador encerrado: cep_worker_down já sinaliza a degradação

    def _start_cep_worker(self, main_socket_info: dict[str, Any] | None = None) -> None:
        """ADR-09: adaptador CEP em processo dedicado; lotes chegam por pipe anônimo privado.

        Com `main_socket_info`, o CEP divide a porta principal: o adaptador não abre socket e recebe os
        datagramas *_CEP por um segundo pipe, só de ida."""
        import multiprocessing
        import threading

        from .adapters.cep_ingress import run_worker, worker_config

        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe(duplex=True)
        self._cep_conn = parent
        cfg = worker_config(self.settings)
        feed_rx = None
        if main_socket_info is not None:
            cfg["socket_info"] = main_socket_info
            feed_rx, self._cep_feed = ctx.Pipe(duplex=False)
        self._cep_proc = ctx.Process(target=run_worker, args=(child, cfg, feed_rx),
                                     name="m3-adaptador-cep", daemon=True)
        self._cep_proc.start()
        child.close()
        if feed_rx is not None:
            feed_rx.close()
        if self._cep_buf:
            self._flush_cep()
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
        if self._cep_feed is not None:
            self._cep_feed.close()
            self._cep_feed = None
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
