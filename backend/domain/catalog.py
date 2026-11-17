"""Catálogo de identidades e vínculos MU–ativo–chave–posição (M3-RI-01).

O catálogo NÃO é uma lista obrigatória de MUs: uma MU nova é descoberta pela
primeira medição válida e fica com vínculo pendente. Topologia e posição nunca
são deduzidas de nomes ou de endereços IP.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class CatalogError(Exception):
    """Erro impeditivo de configuração (leva o serviço a FALHA DE CONFIGURAÇÃO)."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass(slots=True)
class Catalog:
    revision: str
    raw: dict[str, Any]
    assets: dict[str, dict[str, Any]] = field(default_factory=dict)
    mu_asset: dict[str, str] = field(default_factory=dict)      # mu_id -> asset_id
    mu_producer: dict[str, str] = field(default_factory=dict)   # mu_id -> node_id esperado
    asset_mu: dict[str, str] = field(default_factory=dict)      # asset_id -> mu_id
    switches: dict[str, dict[str, Any]] = field(default_factory=dict)
    asset_switch: dict[str, str] = field(default_factory=dict)  # asset_id -> switch_id
    event_types: dict[int, str] = field(default_factory=dict)

    def position_of(self, asset_id: str) -> tuple[float, float] | None:
        asset = self.assets.get(asset_id)
        if asset is None or "position" not in asset:
            return None
        return asset["position"]["lat"], asset["position"]["lon"]


def _unique(items: list[dict[str, Any]], what: str, problems: list[str]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for item in items:
        ident = item.get("id")
        if not isinstance(ident, str) or not ident:
            problems.append(f"{what} sem id válido")
        elif ident in out:
            problems.append(f"ID duplicado em {what}: {ident}")
        else:
            out[ident] = item
    return out


def load_catalog(raw: dict[str, Any], routes: dict[str, Any]) -> Catalog:
    """Valida vínculos explícitos; qualquer inconsistência é erro de configuração."""
    problems: list[str] = []
    revision = raw.get("revision")
    if not isinstance(revision, str) or not revision:
        problems.append("catálogo sem revisão (revision)")
        revision = "sem-revisao"
    assets = _unique(raw.get("assets", []), "assets", problems)
    nodes = _unique(raw.get("nodes", []), "nodes", problems)
    mus = _unique(raw.get("mus", []), "mus", problems)
    switches = _unique(raw.get("switches", []), "switches", problems)
    catalog = Catalog(revision=revision, raw=raw, assets=assets, switches=switches)

    for asset_id, asset in assets.items():
        pos = asset.get("position")
        if pos is not None:
            lat, lon = pos.get("lat"), pos.get("lon")
            ok = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (lat, lon))
            if not ok or not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
                problems.append(f"posição inválida do ativo {asset_id}")
    for mu_id, mu in mus.items():
        asset_id = mu.get("asset_id")
        if asset_id not in assets:
            problems.append(f"MU {mu_id} ligada a ativo inexistente: {asset_id}")
            continue
        if asset_id in catalog.asset_mu:
            problems.append(f"vínculo ambíguo: ativo {asset_id} com MUs {catalog.asset_mu[asset_id]} e {mu_id}")
            continue
        catalog.mu_asset[mu_id] = asset_id
        catalog.asset_mu[asset_id] = mu_id
        if isinstance(mu.get("producer_id"), str):
            catalog.mu_producer[mu_id] = mu["producer_id"]
    for switch_id, switch in switches.items():
        asset_id = switch.get("asset_id")
        if asset_id not in assets:
            problems.append(f"chave {switch_id} ligada a ativo inexistente: {asset_id}")
            continue
        if asset_id in catalog.asset_switch:
            problems.append(f"vínculo ambíguo: ativo {asset_id} com chaves {catalog.asset_switch[asset_id]} e {switch_id}")
            continue
        catalog.asset_switch[asset_id] = switch_id
        if switch_id not in nodes:
            problems.append(f"chave {switch_id} ausente dos nós do unifilar")
        route = switch.get("route")
        if route is not None and route not in routes:
            problems.append(f"chave {switch_id} com rota não configurada: {route}")
    for edge in raw.get("edges", []):
        for end in ("from", "to"):
            if edge.get(end) not in nodes:
                problems.append(f"conexão com nó inexistente: {edge.get(end)}")
    for item in raw.get("event_types", []):
        code = item.get("code")
        if isinstance(code, int) and not isinstance(code, bool):
            catalog.event_types[code] = str(item.get("name", ""))
    if problems:
        raise CatalogError(problems)
    return catalog
