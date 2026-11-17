"""Carga da configuração local (rotas, limites, catálogo e perfis)."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .adapters.cep_wire import CepLimits

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "config" / "network.local.json"


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass(slots=True)
class Settings:
    config_path: Path
    config_dir: Path
    network: dict[str, Any]
    catalog_raw: dict[str, Any]
    area: dict[str, Any] | None
    m1_profile: dict[str, Any]
    m2_profile: dict[str, Any]
    cep_profile: dict[str, Any]
    external_profiles: list[tuple[dict[str, Any], dict[str, Any]]]
    limits: dict[str, Any]
    cep_limits: CepLimits
    node_id: str
    session_id: str
    frontend_dir: Path
    problems: list[str] = field(default_factory=list)

    @property
    def routes(self) -> dict[str, Any]:
        return self.network["routes"]

    def fanout(self, name: str) -> list[str]:
        return list(self.network.get("fanout", {}).get(name, []))


def new_session_id() -> str:
    """Nova sessão a cada inicialização (não muda a cada pacote)."""
    return time.strftime("s%Y%m%dT%H%M%S", time.gmtime())


def load_settings(config_path: Path | str | None = None, session_id: str | None = None) -> Settings:
    path = Path(config_path) if config_path else DEFAULT_CONFIG
    base = path.parent
    network = _load(path)
    problems: list[str] = []

    def optional(rel: str | None, what: str) -> dict[str, Any] | None:
        if not rel:
            return None
        try:
            return _load(base / rel)
        except (OSError, ValueError) as exc:
            problems.append(f"{what} indisponível ({rel}): {exc}")
            return None

    catalog_raw = _load(base / network.get("catalog", "catalog.demo.json"))
    area = optional(network.get("area"), "área de demonstração")
    profiles = network.get("external_profiles", {})
    m1_profile = _load(base / profiles["M1"])
    m2_profile = _load(base / profiles["M2"])
    cep_profile = _load(base / network["m5_cep_profile"])
    external = []
    for endpoint in network.get("external_endpoints", []):
        if endpoint.get("enabled", True):
            prof = optional(endpoint.get("profile"), "perfil externo")
            if prof is not None:
                external.append((endpoint, prof))
    return Settings(
        config_path=path, config_dir=base, network=network, catalog_raw=catalog_raw, area=area,
        m1_profile=m1_profile, m2_profile=m2_profile, cep_profile=cep_profile, external_profiles=external,
        limits=network["limits"], cep_limits=CepLimits.from_config(network["m5_cep_limits"]),
        node_id=network.get("node_id", "g1-m3"), session_id=session_id or new_session_id(),
        frontend_dir=ROOT / "frontend" / "dist", problems=problems)
