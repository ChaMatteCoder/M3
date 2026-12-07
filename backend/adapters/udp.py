"""Transporte UDP: recebe/envia bytes com endpoint e instante; nada de domínio aqui.

Entradas usam o suporte de datagramas do asyncio; cada porta tem dono único
(sem compartilhamento de porta com outro programa). As saídas partem da porta
principal do M3 (53003), para que um módulo que responda "ao remetente" atinja
o M3. No Windows, o aviso ICMP de destino inalcançável é desligado no socket
(SIO_UDP_CONNRESET), para que um destino ausente não interrompa a recepção.
"""
from __future__ import annotations

import asyncio
import socket
import sys
from collections import OrderedDict
from typing import Any, Callable


class _Receiver(asyncio.DatagramProtocol):
    def __init__(self, handler: Callable[[bytes, tuple], None], info: dict[str, Any]) -> None:
        self.handler = handler
        self.info = info

    def datagram_received(self, data: bytes, addr: tuple) -> None:
        self.handler(data, addr)

    def error_received(self, exc: Exception) -> None:   # ICMP etc.: contar, nunca derrubar a recepção
        self.info["erros"] = self.info.get("erros", 0) + 1


def bind_udp(host: str, port: int, rcvbuf: int | None = None, shared: bool = False) -> tuple[socket.socket, dict[str, Any]]:
    """Cria o socket de recepção; devolve também os valores solicitado/efetivo de SO_RCVBUF.

    `shared=True` (SO_REUSEADDR) permite que outros programas do mesmo computador escutem a mesma porta:
    todos recebem os broadcasts, mas um unicast chega a apenas um deles. Sem isso, a porta é exclusiva."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR if shared else socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                sock.ioctl(socket.SIO_UDP_CONNRESET, False)   # ICMP "porta inalcançável" não vira erro de recv
            except (AttributeError, OSError, ValueError):
                pass
        elif shared:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        info: dict[str, Any] = {"bind": f"{host}:{port}", "ok": True, "erros": 0}
        if rcvbuf:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf)
            info["rcvbuf_solicitado"] = rcvbuf
        info["rcvbuf_efetivo"] = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
        sock.bind((host, port))
        sock.setblocking(False)
        info["bind"] = "%s:%d" % sock.getsockname()[:2]
        return sock, info
    except OSError:
        sock.close()
        raise


def local_ipv4s(targets: list[str]) -> set[str]:
    """Endereços IPv4 deste computador: o do nome da máquina e o de saída para cada destino informado
    (conectar um socket UDP não envia nada; só escolhe a interface)."""
    ips: set[str] = set()
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    for host in targets:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            probe.connect((host, 9))
            ips.add(probe.getsockname()[0])
        except OSError:
            pass
        finally:
            probe.close()
    ips.discard("0.0.0.0")
    return ips


class CrossPortDedup:
    """Mesmo datagrama (mesmo IP de origem e mesmos bytes) chegando por duas portas do M3 dentro da janela:
    só a primeira cópia segue. Repetições na mesma porta não são tocadas (o tratamento atual continua)."""

    def __init__(self, window_s: float, capacity: int = 20000) -> None:
        self.window = window_s
        self.capacity = capacity
        self._seen: OrderedDict[tuple[str, bytes], tuple[str, float]] = OrderedDict()

    def duplicate(self, host: str, data: bytes, port_name: str, mono: float) -> bool:
        seen = self._seen
        while seen:
            oldest = next(iter(seen.values()))
            if mono - oldest[1] <= self.window and len(seen) < self.capacity:
                break
            seen.popitem(last=False)
        key = (host, data)
        prev = seen.get(key)
        if prev is not None and prev[0] != port_name and mono - prev[1] <= self.window:
            return True
        seen[key] = (port_name, mono)
        seen.move_to_end(key)
        return False

    def __len__(self) -> int:
        return len(self._seen)


class UdpGateway:
    def __init__(self, routes: dict[str, Any], broadcast: bool = False, shared_ports: bool = False) -> None:
        self.shared_ports = shared_ports
        self.routes = {name: (r["host"], int(r["port"])) for name, r in routes.items()}
        self.transports: list[asyncio.DatagramTransport] = []
        self.broadcast = broadcast
        self.primary: asyncio.DatagramTransport | None = None
        self.out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)    # reserva, se a porta principal falhar
        if broadcast:
            self.out.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.out.setblocking(False)

    async def open_input(self, host: str, port: int, handler: Callable[[bytes, tuple], None],
                         rcvbuf: int | None = None, primary: bool = False) -> dict[str, Any]:
        sock, info = bind_udp(host, port, rcvbuf, self.shared_ports)
        info["porta_compartilhada"] = self.shared_ports
        if primary and self.broadcast:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(lambda: _Receiver(handler, info), sock=sock)
        self.transports.append(transport)
        if primary:
            self.primary = transport
            info["origem_das_saidas"] = True
        return info

    def set_route(self, name: str, host: str, port: int) -> None:
        """Destino escolhido em operação (M6 externo indicado na interface)."""
        self.routes[name] = (host, int(port))

    def send(self, route: str, payload: bytes) -> None:
        """Envia um datagrama completo ao destino configurado (nunca extraído de mensagem recebida)."""
        destination = self.routes.get(route)
        if destination is None:
            raise OSError(f"rota não configurada: {route}")
        if self.primary is not None and not self.primary.is_closing():
            self.primary.sendto(payload, destination)
        else:
            self.out.sendto(payload, destination)

    def close(self) -> None:
        for transport in self.transports:
            transport.close()
        self.transports.clear()
        self.out.close()
