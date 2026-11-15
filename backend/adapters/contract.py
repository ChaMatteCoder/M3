"""Contrato SCTR-JSON 1.0: decodificação estrita, schema e checagens semânticas.

Regras do contrato (contratos/Contrato_SCTR_JSON_v1_0.md, seção 7): UTF-8, sem
chaves repetidas, sem NaN/Infinity, profundidade e tamanho limitados, horários
com offset explícito. O schema sozinho não cobre tudo, por isso as checagens
adicionais abaixo.
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

from backend.domain.models import Measurement, Sample


class ContractError(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ContractError("duplicate_key")
    return obj


def _reject_constant(name: str) -> float:
    raise ContractError("non_finite", name)


def _depth(value: object) -> int:
    if isinstance(value, dict):
        return 1 + max(map(_depth, value.values()), default=0)
    if isinstance(value, list):
        return 1 + max(map(_depth, value), default=0)
    return 0


def _check_time(name: str, value: object) -> None:
    if value is None:
        return
    text = str(value)
    if text.endswith("-00:00"):
        raise ContractError("time", f"{name}: offset -00:00 não aceito")
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ContractError("time", f"{name}: {exc}") from exc


class ContractDecoder:
    def __init__(self, schema_path: Path, max_bytes: int, max_depth: int) -> None:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        self._validator = Draft202012Validator(schema)
        self._max_bytes = max_bytes
        self._max_depth = max_depth

    def decode(self, raw: bytes) -> dict:
        """Devolve o envelope validado ou levanta ContractError com um código de rejeição."""
        if len(raw) > self._max_bytes:
            raise ContractError("too_large", f"{len(raw)} bytes")
        try:
            message = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates,
                                 parse_constant=_reject_constant)
        except UnicodeDecodeError as exc:
            raise ContractError("encoding", str(exc)) from exc
        except json.JSONDecodeError as exc:
            raise ContractError("json", exc.msg) from exc
        except RecursionError as exc:
            raise ContractError("depth") from exc
        if _depth(message) > self._max_depth:
            raise ContractError("depth")
        error = best_match(self._validator.iter_errors(message))
        if error is not None:
            where = "/".join(str(p) for p in error.absolute_path) or "(raiz)"
            raise ContractError("schema", f"{where}: {error.message}")
        _check_time("sent_at", message["sent_at"])
        for key, value in message["data"].items():
            if key.endswith("_at"):
                _check_time(key, value)
        return message


def to_measurement(message: dict) -> Measurement:
    """Normaliza um envelope `measurement` já validado para o modelo interno."""
    data = message["data"]
    channels = [s["channel"] for s in data["samples"]]
    if len(channels) != len(set(channels)):
        raise ContractError("duplicate_channel")
    samples = []
    for s in data["samples"]:
        value = float(s["value"])
        if not math.isfinite(value):  # ex.: 1e999 vira inf no parser
            raise ContractError("non_finite", s["channel"])
        samples.append(Sample(s["channel"], value))
    source = message["source"]
    return Measurement(
        mu_id=data["mu_id"],
        node_id=source["node_id"],
        session_id=source["session_id"],
        sequence=message["sequence"],
        measured_at=data["measured_at"],
        samples=tuple(samples),
    )
