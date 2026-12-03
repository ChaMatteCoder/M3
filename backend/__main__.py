"""Execução: python -m backend [--config config/network.local.json] [--abrir]

Um único worker e sem recarga automática: o estado em memória exige um único
processo de backend (ADR-02).
"""
from __future__ import annotations

import argparse
import threading
import webbrowser

import uvicorn

from . import __version__
from .adapters.api import create_app
from .runtime import Runtime
from .settings import DEFAULT_CONFIG, load_settings


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m backend", description="Supervisório do Módulo 3")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="arquivo de rede/limites (JSON)")
    parser.add_argument("--abrir", action="store_true", help="abre a interface no navegador padrão")
    parser.add_argument("--m6-tr06", default="", metavar="CHAVE=ID,...",
                        help="chaves comandadas no formato TR-06, ex.: g1-q-001=CH-01 (substitui o mapa da configuração)")
    args = parser.parse_args()

    settings = load_settings(args.config)
    if args.m6_tr06:
        mapping = dict(item.split("=", 1) for item in args.m6_tr06.split(",") if "=" in item)
        settings.network.setdefault("m6_tr06", {}).update(enabled=True, switches=mapping)
    bind = settings.network["m3_http_bind"]
    runtime = Runtime(settings)
    app = create_app(runtime)
    url = f"http://{bind['host']}:{bind['port']}/"
    print(f"Supervisório M3 {__version__} | nó {settings.node_id} | sessão {settings.session_id}")
    print(f"Configuração: {settings.config_path}")
    print(f"Interface local: {url}   (Ctrl+C para encerrar)")
    if args.abrir:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    uvicorn.run(app, host=bind["host"], port=int(bind["port"]), workers=1, reload=False, log_level="warning",
                ws="websockets-sansio", access_log=False)


if __name__ == "__main__":
    main()
