"""Apoio comum aos ensaios: relógio controlado, coordenador sem rede e fábricas de mensagens.

Nível 'Domínio' da campanha: entradas conhecidas, asserções por regra e sem
tempo real. Os ensaios de rede entre processos ficam em test_rede_*.py.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.adapters.strict_json import wire  # noqa: E402
from backend.application.coordinator import Coordinator  # noqa: E402
from backend.settings import load_settings  # noqa: E402

CONTRATOS = ROOT / "memorial" / "contratos"
ADDR = ("127.0.0.1", 50000)


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def fixture_json(rel: str) -> dict:
    return json.loads((CONTRATOS / rel).read_text(encoding="utf-8"))


def envelope(kind: str, module: int, node: str, seq: int, data: dict, session: str = "boot01") -> dict:
    return {"protocol": "sctr-json", "version": "1.0", "type": kind, "message_id": f"{node}-{session}-{seq:06d}",
            "source": {"module": module, "node_id": node, "session_id": session}, "sequence": seq,
            "sent_at": "2026-11-16T21:00:00Z", "data": data}


def measurement(mu: str, seq: int, session: str = "boot01", node: str | None = None, **phases: float) -> dict:
    samples = [{"channel": ch.upper(), "quantity": "current_rms", "value": value, "unit": "A"}
               for ch, value in phases.items()]
    return envelope("measurement", 1, node or mu, seq,
                    {"mu_id": mu, "measured_at": "2026-11-16T21:00:00Z", "samples": samples}, session)


def switch_state(switch: str, position: str, seq: int, command_id: str | None = None, node: str = "g1-m6",
                 session: str = "boot01", feedback: str = "simulated") -> dict:
    return envelope("switch_state", 6, node, seq,
                    {"switch_id": switch, "position": position, "observed_at": "2026-11-16T21:00:00Z",
                     "feedback": feedback, "command_id": command_id}, session)


def command_ack(command_id: str, switch: str, status: str, seq: int, reason: str | None = None) -> dict:
    return envelope("command_ack", 6, "g1-m6", seq,
                    {"command_id": command_id, "switch_id": switch, "status": status, "reason": reason})


@pytest.fixture
def env():
    clock = FakeClock()
    sent: list[tuple[str, dict]] = []
    settings = load_settings(session_id="boot01")
    settings.network = copy.deepcopy(settings.network)
    coord = Coordinator(settings, clock=clock, wall=lambda: 1_800_000_000.0,
                        sender=lambda route, payload: sent.append((route, json.loads(payload))))
    coord.start()

    def feed(obj, addr=ADDR, process=True):
        coord.on_main(obj if isinstance(obj, bytes) else wire(obj), addr)
        if process:
            coord.process()

    def cep(obj, addr=ADDR, process=True):
        coord.on_cep(obj if isinstance(obj, bytes) else wire(obj), addr)
        if process:
            coord.process()

    def commands_sent():
        return [obj for route, obj in sent if obj.get("type") == "command"]

    return SimpleNamespace(coord=coord, clock=clock, sent=sent, settings=settings, feed=feed, cep=cep,
                           commands_sent=commands_sent)
