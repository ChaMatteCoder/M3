"""Transporte UDP: recebe bytes, origem e instantes de recepção. Sem regra de domínio."""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

from backend.config import Endpoint

log = logging.getLogger("m3.udp")

# (bytes, "ip:porta", instante monotônico em s, relógio de parede em ms)
Sink = Callable[[bytes, str, float, int], None]


class _Receiver(asyncio.DatagramProtocol):
    def __init__(self, sink: Sink) -> None:
        self._sink = sink

    def datagram_received(self, data: bytes, addr: tuple) -> None:
        self._sink(data, f"{addr[0]}:{addr[1]}", time.monotonic(), time.time_ns() // 1_000_000)

    def error_received(self, exc: Exception) -> None:
        log.warning("erro de socket UDP: %s", exc)


async def open_udp(bind: Endpoint, sink: Sink) -> asyncio.DatagramTransport:
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(
        lambda: _Receiver(sink), local_addr=(bind.host, bind.port))
    log.info("UDP escutando em %s:%s", *transport.get_extra_info("sockname")[:2])
    return transport
