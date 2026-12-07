"""API local HTTP/WebSocket (somente loopback). A interface nunca fala UDP com os módulos.

Proteções locais: verificação de Host/Origin (uma página externa aberta no
navegador não consegue ler o estado nem solicitar comandos) e limite de clientes.
"""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import __version__
from ..domain.supervision import ParameterBlocked
from ..domain.switching import CommandBlocked, M6OriginBlocked
from ..runtime import Runtime

FALLBACK = """<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>M3 — interface não compilada</title>
<body style="font-family:system-ui;margin:3rem;max-width:44rem"><h1>Supervisório M3</h1>
<p>O backend está em execução, mas a interface web ainda não foi compilada.</p>
<p>Execute <code>scripts\\build.ps1</code> (ou <code>npm install</code> e <code>npm run build</code> em
<code>frontend/</code>) e recarregue esta página.</p>
<p>Diagnóstico da API: <a href="/api/diagnostics">/api/diagnostics</a></p></body></html>"""


class CommandIn(BaseModel):
    switch_id: str
    action: str


class ParameterIn(BaseModel):
    mu_id: str
    parametro: str
    valor: Any


class M6OriginIn(BaseModel):
    """Chaves no M6 externo (chave do catálogo -> idChave TR-06); as demais ficam na configuração de partida."""
    host: str | None = None
    porta: Any = 5006
    filtrar_origem: bool = True
    chaves: dict[str, Any] = Field(default_factory=dict)


def create_app(runtime: Runtime, check_origin: bool = True) -> FastAPI:
    settings = runtime.settings
    coord = runtime.coord
    origins = set(settings.network.get("http_allowed_origins", []))
    hosts = {urlsplit(o).netloc for o in origins}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await runtime.start()
        try:
            yield
        finally:
            await runtime.stop()

    app = FastAPI(title="Supervisório M3", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)

    def allowed(headers) -> bool:
        if not check_origin:
            return True
        if headers.get("host") not in hosts:
            return False
        origin = headers.get("origin")
        return origin is None or origin in origins

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if not allowed(request.headers):
            return JSONResponse({"codigo": "origem_nao_permitida", "mensagem": "Acesso somente pela interface local."},
                                status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
        return response

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"ok": coord.accepting, "estado": coord.state, "versao": __version__, "sessao": settings.session_id,
                "rev": coord.rev}

    @app.get("/api/diagnostics")
    async def diagnostics() -> dict[str, Any]:
        data = coord.diagnostics()
        data["versao"] = __version__
        data["interface_fora_do_limite"] = runtime.oversize
        return data

    @app.get("/api/evidence")
    async def evidence() -> JSONResponse:
        """Pacote de evidência do ensaio corrente (contadores, latências, diário)."""
        data = coord.diagnostics()
        data.update(versao=__version__, diario=coord.journal.tail(2000), historico_cep=coord.cep_history.tail(2000),
                    comandos=[c.view() for c in coord.switchboard.commands.values()],
                    chaves=[sw.view() for sw in coord.switchboard.switches.values()],
                    parametros=[r.view() for r in coord.params.requests.values()])
        return JSONResponse(data, headers={"Content-Disposition": 'attachment; filename="evidencia_m3.json"'})

    @app.post("/api/commands", status_code=202)
    async def post_command(body: CommandIn) -> dict[str, Any]:
        try:
            view = coord.request_command(body.switch_id, body.action)
        except CommandBlocked as exc:
            runtime.flush_now()
            raise HTTPException(status_code=409, detail={"codigo": exc.code, "mensagem": exc.message}) from None
        runtime.flush_now()
        return view

    @app.post("/api/parameters", status_code=202)
    async def post_parameter(body: ParameterIn) -> dict[str, Any]:
        try:
            view = coord.request_parameter(body.mu_id, body.parametro, body.valor)
        except ParameterBlocked as exc:
            raise HTTPException(status_code=409, detail={"codigo": exc.code, "mensagem": exc.message}) from None
        runtime.flush_now()
        return view

    @app.get("/api/m6")
    async def get_m6() -> dict[str, Any]:
        return coord.m6_origin_view()

    @app.post("/api/m6")
    async def post_m6(body: M6OriginIn) -> dict[str, Any]:
        try:
            view = coord.set_m6_origin(body.host, body.porta, body.filtrar_origem, body.chaves)
        except M6OriginBlocked as exc:
            raise HTTPException(status_code=409, detail={"codigo": exc.code, "mensagem": exc.message}) from None
        runtime.flush_now()
        return view

    @app.get("/api/cep/houses")
    async def cep_houses(key: str, offset: int = 0, limit: int = 1000) -> dict[str, Any]:
        page = coord.cep_houses(key, offset, limit)
        if page is None:
            raise HTTPException(status_code=404, detail={"codigo": "alarme_inexistente", "mensagem": key})
        return page

    @app.get("/api/basemap")
    async def basemap():
        rel = settings.network.get("basemap")
        path = (settings.config_dir / rel) if rel else None
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail={"codigo": "base_ausente",
                                                         "mensagem": "Base cartográfica local não preparada."})
        return FileResponse(path, media_type="application/geo+json")

    @app.get("/api/basemap/provenance")
    async def basemap_provenance():
        rel = settings.network.get("basemap")
        path = (settings.config_dir / rel).with_suffix(".proveniencia.json") if rel else None
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail={"codigo": "proveniencia_ausente", "mensagem": ""})
        return json.loads(path.read_text(encoding="utf-8"))

    @app.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        if not allowed(websocket.headers):
            await websocket.close(code=1008)
            return
        await websocket.accept()
        client = runtime.add_client()
        if client is None:
            await websocket.send_text(json.dumps({"type": "error", "codigo": "limite_de_clientes",
                                                  "mensagem": f"Limite de {settings.limits['max_ws_clients']} clientes atingido."}))
            await websocket.close(code=1013)
            return

        async def pump() -> None:
            while True:
                await websocket.send_text(await client.queue.get())

        sender = asyncio.create_task(pump())
        try:
            while True:
                msg = json.loads(await websocket.receive_text())
                kind = msg.get("type") if isinstance(msg, dict) else None
                if kind == "ack":
                    coord.client_ack(client.cid, msg.get("rev"))
                elif kind == "resync":
                    runtime.request_resync(client, str(msg.get("motivo", "solicitado"))[:40])
        except (WebSocketDisconnect, ValueError, RuntimeError):
            pass
        finally:
            sender.cancel()
            runtime.remove_client(client)

    dist: Path = settings.frontend_dir
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="interface")
    else:
        @app.get("/")
        async def fallback() -> HTMLResponse:
            return HTMLResponse(FALLBACK)

    return app
