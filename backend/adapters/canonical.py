"""Contrato canônico SCTR-JSON 1.0: validação estrita e montagem de envelopes.

A especificação formal é `memorial/contratos/schemas/messages.schema.json`.
Este validador escrito à mão evita o custo do JSON Schema no caminho de
recepção; os testes comparam seu veredito com o schema nas fixtures e nos
casos negativos do memorial (equivalência verificada, não presumida).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from .strict_json import Reject

PROTOCOL = "sctr-json"
VERSION = "1.0"
PROFILE_ID = "sctr-json-1.0"

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*\Z")
_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})\Z")

# Papéis emissores admitidos por tipo (source.module).
TYPE_MODULES: dict[str, tuple[int, ...]] = {
    "measurement": (1,),
    "protection": (2,),
    "geographic_event": (5,),
    "switch_state": (6,),
    "command": (2, 3),
    "command_ack": (6,),
    "supervisor_state": (3,),
}

_ENVELOPE_KEYS = frozenset(("protocol", "version", "type", "message_id", "source", "sequence", "sent_at", "data"))
_SOURCE_KEYS = frozenset(("module", "node_id", "session_id"))


def _keys(obj: Any, expected: frozenset[str], where: str) -> None:
    if not isinstance(obj, dict):
        raise Reject("estrutura_invalida", f"{where} não é objeto")
    got = obj.keys()
    if got != expected:
        missing = expected - got
        extra = got - expected
        if missing:
            raise Reject("campo_ausente", f"{where}: {', '.join(sorted(missing))}")
        raise Reject("campo_extra", f"{where}: {', '.join(sorted(extra))}")


def _id(value: Any, where: str, max_len: int = 64) -> str:
    if not isinstance(value, str) or not (1 <= len(value) <= max_len) or not _ID.match(value):
        raise Reject("id_invalido", where)
    return value


def _nullable_id(value: Any, where: str) -> str | None:
    return None if value is None else _id(value, where)


def _int(value: Any, where: str, lo: int, hi: int) -> int:
    # JSON Schema trata 1.0 como inteiro; booleano nunca é número.
    if isinstance(value, bool):
        raise Reject("tipo_invalido", where)
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if not isinstance(value, int) or not (lo <= value <= hi):
        raise Reject("inteiro_invalido", where)
    return value


def parse_time(value: Any, where: str) -> str | None:
    """Valida o subconjunto RFC 3339 do perfil; devolve o texto original ou None."""
    if value is None:
        return None
    if not isinstance(value, str) or not _TIME.match(value) or value.endswith("-00:00"):
        raise Reject("horario_invalido", where)
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise Reject("horario_invalido", where) from None
    return value


def _enum(value: Any, allowed: tuple[Any, ...], where: str) -> Any:
    if isinstance(value, bool) or value not in allowed:
        raise Reject("enum_invalido", f"{where}={value!r}")
    return value


def _measurement(d: Any) -> dict[str, Any]:
    _keys(d, frozenset(("mu_id", "measured_at", "samples")), "data")
    samples = d["samples"]
    if not isinstance(samples, list) or not (1 <= len(samples) <= 3):
        raise Reject("amostras_invalidas", "samples deve ter 1 a 3 itens")
    out: list[tuple[str, float]] = []
    seen: set[str] = set()
    for s in samples:
        _keys(s, frozenset(("channel", "quantity", "value", "unit")), "sample")
        channel = _enum(s["channel"], ("A", "B", "C"), "channel")
        if s["quantity"] != "current_rms":
            raise Reject("grandeza_incompativel", str(s["quantity"])[:40])
        if s["unit"] != "A":
            raise Reject("unidade_incompativel", str(s["unit"])[:40])
        value = s["value"]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise Reject("valor_invalido", "value não numérico")
        if value < 0:
            raise Reject("rms_negativo", str(value))
        if channel in seen:
            raise Reject("canal_repetido", channel)
        seen.add(channel)
        out.append((channel, float(value)))
    return {"mu_id": _id(d["mu_id"], "mu_id"), "measured_at": parse_time(d["measured_at"], "measured_at"),
            "samples": tuple(out)}


def _protection(d: Any) -> dict[str, Any]:
    _keys(d, frozenset(("mu_id", "protection_id", "function", "state", "observed_at")), "data")
    function = d["function"]
    if isinstance(function, float) and function.is_integer():
        function = int(function)
    return {"mu_id": _id(d["mu_id"], "mu_id"), "protection_id": _id(d["protection_id"], "protection_id"),
            "function": _enum(function, (50, 51), "function"),
            "state": _enum(d["state"], ("trip", "normal", "unknown"), "state"),
            "observed_at": parse_time(d["observed_at"], "observed_at")}


def _geographic_event(d: Any) -> dict[str, Any]:
    _keys(d, frozenset(("event_id", "event_code", "occurred_at", "affected_asset_ids")), "data")
    ids = d["affected_asset_ids"]
    if not isinstance(ids, list) or not (1 <= len(ids) <= 16):
        raise Reject("lista_invalida", "affected_asset_ids deve ter 1 a 16 IDs")
    clean = [_id(x, "affected_asset_ids") for x in ids]
    if len(set(clean)) != len(clean):
        raise Reject("id_repetido", "affected_asset_ids")
    return {"event_id": _id(d["event_id"], "event_id"),
            "event_code": _int(d["event_code"], "event_code", 0, 65535),
            "occurred_at": parse_time(d["occurred_at"], "occurred_at"),
            "affected_asset_ids": tuple(clean)}


def _switch_state(d: Any) -> dict[str, Any]:
    _keys(d, frozenset(("switch_id", "position", "observed_at", "feedback", "command_id")), "data")
    return {"switch_id": _id(d["switch_id"], "switch_id"),
            "position": _enum(d["position"], ("open", "closed", "unknown"), "position"),
            "observed_at": parse_time(d["observed_at"], "observed_at"),
            "feedback": _enum(d["feedback"], ("software", "contact_sensor", "simulated"), "feedback"),
            "command_id": _nullable_id(d["command_id"], "command_id")}


def _command(d: Any) -> dict[str, Any]:
    _keys(d, frozenset(("command_id", "switch_id", "action")), "data")
    return {"command_id": _id(d["command_id"], "command_id"), "switch_id": _id(d["switch_id"], "switch_id"),
            "action": _enum(d["action"], ("open", "close"), "action")}


def _command_ack(d: Any) -> dict[str, Any]:
    _keys(d, frozenset(("command_id", "switch_id", "status", "reason")), "data")
    reason = d["reason"]
    if reason is not None and (not isinstance(reason, str) or not (1 <= len(reason) <= 160)):
        raise Reject("motivo_invalido", "reason")
    status = _enum(d["status"], ("accepted", "rejected", "duplicate"), "status")
    if status == "rejected" and reason is None:
        raise Reject("rejeicao_sem_motivo", "reason obrigatório em rejected")
    return {"command_id": _id(d["command_id"], "command_id"), "switch_id": _id(d["switch_id"], "switch_id"),
            "status": status, "reason": reason}


def _supervisor_state(d: Any) -> dict[str, Any]:
    _keys(d, frozenset(("asset_id", "mu_id", "switch_id", "position", "state_quality", "protection_state",
                        "last_command_id", "last_command_status", "topology_revision", "updated_at")), "data")
    return {"asset_id": _id(d["asset_id"], "asset_id"), "mu_id": _nullable_id(d["mu_id"], "mu_id"),
            "switch_id": _nullable_id(d["switch_id"], "switch_id"),
            "position": _enum(d["position"], ("open", "closed", "unknown"), "position"),
            "state_quality": _enum(d["state_quality"], ("good", "stale", "unknown"), "state_quality"),
            "protection_state": _enum(d["protection_state"], ("trip", "normal", "unknown"), "protection_state"),
            "last_command_id": _nullable_id(d["last_command_id"], "last_command_id"),
            "last_command_status": _enum(d["last_command_status"],
                                         ("none", "sent", "accepted", "state_observed", "rejected", "unconfirmed"),
                                         "last_command_status"),
            "topology_revision": _id(d["topology_revision"], "topology_revision"),
            "updated_at": parse_time(d["updated_at"], "updated_at")}


_DATA = {"measurement": _measurement, "protection": _protection, "geographic_event": _geographic_event,
         "switch_state": _switch_state, "command": _command, "command_ack": _command_ack,
         "supervisor_state": _supervisor_state}


def validate(obj: dict[str, Any]) -> dict[str, Any]:
    """Valida um envelope SCTR-JSON 1.0 e devolve um dicionário normalizado.

    Chaves do resultado: type, message_id, module, node_id, session_id,
    sequence, sent_at e data (já validado conforme o tipo).
    """
    if obj.get("protocol") != PROTOCOL:
        raise Reject("protocolo_desconhecido", str(obj.get("protocol"))[:40])
    version = obj.get("version")
    if version != VERSION or not isinstance(version, str):
        raise Reject("versao_incompativel", repr(version)[:40])
    _keys(obj, _ENVELOPE_KEYS, "envelope")
    kind = obj["type"]
    if not isinstance(kind, str) or kind not in _DATA:
        raise Reject("tipo_desconhecido", str(kind)[:40])
    source = obj["source"]
    _keys(source, _SOURCE_KEYS, "source")
    module = _int(source["module"], "source.module", 1, 6)
    if module not in TYPE_MODULES[kind]:
        raise Reject("papel_incompativel", f"module {module} não emite {kind}")
    return {
        "type": kind,
        "message_id": _id(obj["message_id"], "message_id", 96),
        "module": module,
        "node_id": _id(source["node_id"], "source.node_id"),
        "session_id": _id(source["session_id"], "source.session_id"),
        "sequence": _int(obj["sequence"], "sequence", 0, 2147483647),
        "sent_at": parse_time(obj["sent_at"], "sent_at"),
        "data": _DATA[kind](obj["data"]),
    }


def utc_now_text() -> str:
    """Horário UTC com milissegundos no subconjunto RFC 3339 do perfil."""
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


class EnvelopeFactory:
    """Gera envelopes de um emissor (nó + sessão), com sequência crescente."""

    def __init__(self, module: int, node_id: str, session_id: str) -> None:
        self.module = module
        self.node_id = node_id
        self.session_id = session_id
        self.sequence = 0

    def build(self, kind: str, data: dict[str, Any], sent_at: str | None = "now") -> dict[str, Any]:
        self.sequence += 1
        if self.sequence > 2147483647:
            raise RuntimeError("sequência esgotada: iniciar nova sessão")
        return {
            "protocol": PROTOCOL,
            "version": VERSION,
            "type": kind,
            "message_id": f"{self.node_id}-{self.session_id}-{self.sequence:06d}",
            "source": {"module": self.module, "node_id": self.node_id, "session_id": self.session_id},
            "sequence": self.sequence,
            "sent_at": utc_now_text() if sent_at == "now" else sent_at,
            "data": data,
        }
