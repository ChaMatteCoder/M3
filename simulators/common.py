"""Apoio comum dos simuladores: configuração de rotas, sockets e relógio de execução."""
from __future__ import annotations

import json
import socket
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_CONFIG = ROOT / "config" / "network.local.json"


def load_network(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_CONFIG).read_text(encoding="utf-8"))


def load_catalog(network: dict[str, Any], config_path: str | Path | None = None) -> dict[str, Any]:
    base = Path(config_path or DEFAULT_CONFIG).parent
    return json.loads((base / network.get("catalog", "catalog.demo.json")).read_text(encoding="utf-8"))


def wire(obj: Any) -> bytes:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def bind(host: str, port: int, timeout: float | None = 0.05) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    if sys.platform == "win32":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    sock.bind((host, port))
    sock.settimeout(timeout)
    return sock


class Sender:
    """Envia a mesma mensagem (mesmo ID) a cada destino configurado."""

    def __init__(self, network: dict[str, Any], sock: socket.socket | None = None, broadcast: bool = False) -> None:
        self.routes = {name: (r["host"], int(r["port"])) for name, r in network["routes"].items()}
        self.sock = sock or socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if broadcast:
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.sent = 0

    def send(self, obj: Any, routes: list[str]) -> bytes:
        payload = obj if isinstance(obj, bytes) else wire(obj)
        for name in routes:
            try:
                self.sock.sendto(payload, self.routes[name])
                self.sent += 1
            except OSError:
                pass          # destino ausente em teste individual: UDP não garante entrega
        return payload


def recv(sock: socket.socket) -> tuple[bytes, tuple] | None:
    """recvfrom tolerante: tempo esgotado e ICMP 'porta inalcançável' não encerram o laço."""
    try:
        return sock.recvfrom(65535)
    except (socket.timeout, BlockingIOError, ConnectionResetError):
        return None
    except OSError:
        return None


def session_id(prefix: str = "sim") -> str:
    return time.strftime(f"{prefix}%H%M%S", time.gmtime())


def log(name: str, text: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {name}: {text}", flush=True)
