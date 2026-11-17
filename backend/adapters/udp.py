"""Transporte UDP: recebe/envia bytes com endpoint e instante; nada de domínio aqui.

Entradas usam o suporte de datagramas do asyncio; cada porta tem dono único
(sem compartilhamento de porta com outro programa). A saída usa um socket
próprio, só de envio: um destino ausente não afeta as portas de recepção.
"""
from __future__ import annotations

import asyncio
import socket
import sys
from typing import Any, Callable


class _Receiver(asyncio.DatagramProtocol):
    def __init__(self, handler: Callable[[bytes, tuple], None], info: dict[str, Any]) -> None:
        self.handler = handler
        self.info = info

    def datagram_received(self, data: bytes, addr: tuple) -> None:
        self.handler(data, addr)

    def error_received(self, exc: Exception) -> None:   # ICMP etc.: contar, nunca derrubar a recepção
        self.info["erros"] = self.info.get("erros", 0) + 1


def bind_udp(host: str, port: int, rcvbuf: int | None = None) -> tuple[socket.socket, dict[str, Any]]:
    """Cria o socket de recepção; devolve também os valores solicitado/efetivo de SO_RCVBUF."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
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


class UdpGateway:
    def __init__(self, routes: dict[str, Any], broadcast: bool = False) -> None:
        self.routes = {name: (r["host"], int(r["port"])) for name, r in routes.items()}
        self.transports: list[asyncio.DatagramTransport] = []
        self.out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if broadcast:
            self.out.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.out.setblocking(False)

    async def open_input(self, host: str, port: int, handler: Callable[[bytes, tuple], None],
                         rcvbuf: int | None = None) -> dict[str, Any]:
        sock, info = bind_udp(host, port, rcvbuf)
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(lambda: _Receiver(handler, info), sock=sock)
        self.transports.append(transport)
        return info

    def send(self, route: str, payload: bytes) -> None:
        """Envia um datagrama completo ao destino configurado (nunca extraído de mensagem recebida)."""
        destination = self.routes.get(route)
        if destination is None:
            raise OSError(f"rota não configurada: {route}")
        self.out.sendto(payload, destination)

    def close(self) -> None:
        for transport in self.transports:
            transport.close()
        self.transports.clear()
        self.out.close()
