"""API local do supervisório: HTTP/WebSocket para a UI (comunicação interna do M3)."""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Response, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from backend.adapters.udp import open_udp
from backend.application.coordinator import Coordinator, TooManyClients
from backend.config import FRONTEND_DIST, Settings, load_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        coordinator = Coordinator(settings)
        transport = await open_udp(settings.udp_bind, coordinator.submit_datagram)
        task = asyncio.create_task(coordinator.run())
        app.state.coordinator = coordinator
        try:
            yield
        finally:
            transport.close()
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="M3 - Supervisório SCTR", lifespan=lifespan)

    @app.get("/api/health")
    async def health() -> dict:
        c: Coordinator = app.state.coordinator
        return {"status": "ok", "udp_bind": f"{settings.udp_bind.host}:{settings.udp_bind.port}",
                "revision": c.state.revision, "mus": c.state.mu_count,
                "counters": dict(c.counters)}

    @app.get("/api/snapshot")
    async def snapshot() -> Response:
        return Response(app.state.coordinator.snapshot_message(), media_type="application/json")

    @app.websocket("/ws")
    async def stream(ws: WebSocket) -> None:
        coordinator: Coordinator = app.state.coordinator
        await ws.accept()
        try:
            client = coordinator.attach_client()
        except TooManyClients:
            await ws.close(code=1013, reason="limite de clientes da UI atingido")
            return

        async def send() -> None:
            while True:
                text = await client.get()
                if text == '{"kind":"resync_required"}':
                    coordinator.resync_client(client)
                    continue
                await ws.send_text(text)

        async def receive() -> None:
            while True:
                with suppress(json.JSONDecodeError):
                    if json.loads(await ws.receive_text()).get("kind") == "resync":
                        coordinator.resync_client(client)

        tasks = [asyncio.create_task(send()), asyncio.create_task(receive())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                exc = t.exception()
                if exc and not isinstance(exc, WebSocketDisconnect):
                    raise exc
        finally:
            for t in tasks:
                t.cancel()
            coordinator.detach_client(client)

    if FRONTEND_DIST.is_dir():  # frontend compilado servido pelo próprio backend
        app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="ui")
    return app
