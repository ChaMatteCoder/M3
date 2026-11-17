"""Montagem de mensagens do perfil CEP 0.4 pelo lado PRODUTOR (papel do M5).

Cada parte é um JSON completo: repete os metadados do alarme e leva apenas o
seu subconjunto de casas/IDs. O corte respeita o alvo de bytes do datagrama;
"16 casas por parte" é estimativa, não regra de empacotamento.
"""
from __future__ import annotations

import math
import time
from typing import Any

from .common import wire


def now_text() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def houses_grid(n: int, first_id: int, lat0: float, lon0: float, cols: int = 32, step: float = 0.0001) -> list[dict]:
    """Casas sintéticas em grade (IDs e coordenadas estáveis durante o cenário)."""
    return [{"id": first_id + i, "lat": round(lat0 - (i // cols) * step, 6), "lon": round(lon0 + (i % cols) * step, 6)}
            for i in range(n)]


def region(houses: list[dict]) -> tuple[float, float, int]:
    """Centro e raio (m) que resumem a região; o círculo não prova que todo o interior está afetado."""
    if not houses:
        return 0.0, 0.0, 0
    lat = sum(h["lat"] for h in houses) / len(houses)
    lon = sum(h["lon"] for h in houses) / len(houses)
    k = 111_320.0
    radius = max(math.hypot((h["lat"] - lat) * k, (h["lon"] - lon) * k * math.cos(math.radians(lat))) for h in houses)
    return round(lat, 6), round(lon, 6), int(radius) + 10


def alarm_message(session: str, alarm_id: int, num_msg: int, houses: list[dict], tipo: str = "ALARME_CEP",
                  regra: int = 1, cod_evento: int = 1, qtd_pacotes: int | None = None,
                  timestamp: str | None = None) -> dict[str, Any]:
    lat, lon, radius = region(houses)
    return {"tipo": tipo, "idSessao": session, "idAlarme": alarm_id, "numMsg": num_msg, "regra": regra,
            "codEvento": cod_evento, "qtdPacotes": len(houses) + len(houses) // 2 if qtd_pacotes is None else qtd_pacotes,
            "idsCasas": [h["id"] for h in houses], "casas": houses, "centroLat": lat, "centroLon": lon,
            "raioM": radius, "timestamp": timestamp or now_text()}


def split_parts(msg: dict[str, Any], max_bytes: int = 1200, max_houses: int = 16) -> list[dict[str, Any]]:
    base = {k: v for k, v in msg.items() if k not in ("casas", "idsCasas")}

    def payload(houses: list[dict]) -> dict[str, Any]:
        return {**base, "parte": 128, "totalPartes": 128, "idsCasas": [h["id"] for h in houses], "casas": houses}

    parts: list[dict[str, Any]] = []
    chunk: list[dict] = []
    for house in msg["casas"]:
        candidate = chunk + [house]
        if len(candidate) > max_houses or len(wire(payload(candidate))) > max_bytes:
            if not chunk:
                raise ValueError("uma casa com os metadados não cabe no datagrama")
            parts.append(payload(chunk))
            chunk = [house]
        else:
            chunk = candidate
    if chunk or not parts:
        parts.append(payload(chunk))
    for index, part in enumerate(parts, 1):
        part["parte"] = index
        part["totalPartes"] = len(parts)
    return parts


def end_message(session: str, alarm_id: int, num_msg: int, regra: int, timestamp: str | None = None) -> dict[str, Any]:
    return {"tipo": "FIM_ALARME_CEP", "idSessao": session, "idAlarme": alarm_id, "numMsg": num_msg, "regra": regra,
            "parte": 1, "totalPartes": 1, "timestamp": timestamp or now_text()}


def start_message(session: str, num_msg: int, timestamp: str | None = None) -> dict[str, Any]:
    return {"tipo": "INICIO_SESSAO_CEP", "idSessao": session, "numMsg": num_msg, "parte": 1, "totalPartes": 1,
            "timestamp": timestamp or now_text()}


def manifest_message(session: str, num_msg: int, active_ids: list[int], timestamp: str | None = None) -> dict[str, Any]:
    return {"tipo": "SESSAO_CEP", "idSessao": session, "numMsg": num_msg, "idsAlarmesAtivos": list(active_ids),
            "timestamp": timestamp or now_text()}
