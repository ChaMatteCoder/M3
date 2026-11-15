"""Configuração do M3: rotas/limites (network) e catálogo de vínculos.

Os valores-padrão dos limites são os do memorial MEM-M3-001 rev. 2.0
(seção "Concorrência, retenção e atualização da interface"). São hipóteses de
dimensionamento a qualificar em ensaio, não capacidades comprovadas.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_NETWORK = ROOT / "config" / "network.local.json"
DEFAULT_CATALOG = ROOT / "config" / "catalog.demo.json"
SCHEMA_PATH = ROOT / "contratos" / "schemas" / "messages.schema.json"
FRONTEND_DIST = ROOT / "frontend" / "dist"


class ConfigError(ValueError):
    """Erro de configuração (catálogo/rotas); impede a partida."""


@dataclass(frozen=True, slots=True)
class Endpoint:
    host: str
    port: int


@dataclass(frozen=True, slots=True)
class Limits:
    max_datagram_bytes: int = 4096
    max_json_depth: int = 16
    telemetry_queue: int = 512
    telemetry_max_age_ms: int = 250
    max_mus: int = 32
    history_seconds: int = 60
    # Teto de pontos por série (memorial: projeção RMS urgente, 3601 pontos/60 s).
    max_points_per_series: int = 3601
    ui_update_ms: int = 200
    state_stale_ms: int = 2000
    max_ws_clients: int = 2
    ws_queue_per_client: int = 2


@dataclass(frozen=True, slots=True)
class Settings:
    udp_bind: Endpoint
    http_bind: Endpoint
    limits: Limits
    catalog_revision: str
    mu_assets: dict[str, str]  # mu_id -> asset_id (vínculo explícito do catálogo)
    schema_path: Path = SCHEMA_PATH


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"não foi possível ler {path}: {exc}") from exc


def _mu_assets(catalog: dict) -> dict[str, str]:
    """Valida os vínculos MU-ativo: IDs duplicados e ativo inexistente são erro (M3-RI-01)."""
    asset_ids = [a["id"] for a in catalog.get("assets", [])]
    if len(asset_ids) != len(set(asset_ids)):
        raise ConfigError("catálogo: ID de ativo duplicado")
    links: dict[str, str] = {}
    for mu in catalog.get("mus", []):
        if mu["id"] in links:
            raise ConfigError(f"catálogo: MU duplicada: {mu['id']}")
        if mu["asset_id"] not in asset_ids:
            raise ConfigError(f"catálogo: MU {mu['id']} ligada a ativo inexistente")
        links[mu["id"]] = mu["asset_id"]
    return links


def load_settings(network_path: Path | None = None, catalog_path: Path | None = None) -> Settings:
    network = _load(Path(network_path or os.environ.get("M3_NETWORK_CONFIG") or DEFAULT_NETWORK))
    catalog = _load(Path(catalog_path or os.environ.get("M3_CATALOG") or DEFAULT_CATALOG))
    known = {f.name for f in fields(Limits)}
    limits = Limits(**{k: v for k, v in network.get("limits", {}).items() if k in known})
    try:
        return Settings(
            udp_bind=Endpoint(**network["m3_udp_bind"]),
            http_bind=Endpoint(**network["m3_http_bind"]),
            limits=limits,
            catalog_revision=str(catalog.get("revision", "?")),
            mu_assets=_mu_assets(catalog),
        )
    except (KeyError, TypeError) as exc:
        raise ConfigError(f"configuração incompleta: {exc}") from exc
