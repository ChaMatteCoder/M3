"""Inicia o M3: `python -m backend`. Um único worker, sem recarga automática (ADR-02)."""
import logging

import uvicorn

from backend.adapters.api import create_app
from backend.config import load_settings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    settings = load_settings()
    uvicorn.run(create_app(settings), host=settings.http_bind.host, port=settings.http_bind.port,
                workers=1, reload=False)


if __name__ == "__main__":
    main()
