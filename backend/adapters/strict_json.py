"""Interpretação estrita de JSON recebido por UDP (M3-RQ-01).

Rejeita, de forma isolada e diagnosticada: tamanho acima do limite, UTF-8
inválido, JSON truncado, chaves repetidas, NaN/Infinity/overflow e aninhamento
acima do limite. Nenhuma dessas condições altera o estado válido anterior.
"""
from __future__ import annotations

import json

from typing import Any


class Reject(Exception):
    """Rejeição diagnosticada de uma entrada. `code` é estável e contável."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def _pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in items:
        if key in result:
            raise Reject("chave_repetida", key)
        result[key] = value
    return result


def _constant(token: str) -> Any:
    raise Reject("numero_nao_finito", token)


def _scan(value: Any, limit: int) -> str | None:
    """Uma passada: profundidade <= limit e números finitos (overflow como 1e999 vira inf no parser).
    Só contêineres entram na pilha; cada folha custa um teste de tipo."""
    stack = [(value, 1)]
    pop, push = stack.pop, stack.append
    while stack:
        item, depth = pop()
        for child in (item.values() if type(item) is dict else item):
            kind = type(child)
            if kind is dict or kind is list:
                if depth >= limit:
                    return "profundidade_excedida"
                push((child, depth + 1))
            elif kind is float and child - child != 0.0:      # inf - inf e nan - nan são nan
                return "numero_nao_finito"
    return None


def loads_strict(data: bytes, max_bytes: int = 4096, max_depth: int = 16) -> dict[str, Any]:
    """Converte um datagrama em objeto JSON ou levanta `Reject`."""
    if len(data) > max_bytes:
        raise Reject("tamanho_excedido", f"{len(data)} > {max_bytes} bytes")
    try:
        text = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise Reject("utf8_invalido", str(exc.reason)) from None
    try:
        value = json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant)
    except Reject:
        raise
    except RecursionError:
        raise Reject("profundidade_excedida", "aninhamento acima do suportado") from None
    except ValueError as exc:
        raise Reject("json_invalido", str(exc)[:120]) from None
    if not isinstance(value, dict):
        raise Reject("nao_objeto", type(value).__name__)
    problem = _scan(value, max_depth)
    if problem is not None:
        raise Reject(problem, f"limite de profundidade {max_depth}" if problem == "profundidade_excedida" else "")
    return value


def wire(value: Any) -> bytes:
    """Serialização compacta UTF-8 usada em todas as saídas UDP."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
