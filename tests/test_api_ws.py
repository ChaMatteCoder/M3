"""API local HTTP/WebSocket: snapshot, deltas por revisão, ACK, ressincronização e proteção de origem."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from conftest import ADDR, FakeClock, measurement, switch_state

from backend.adapters.api import create_app
from backend.adapters.strict_json import wire
from backend.application.coordinator import Coordinator
from backend.runtime import Runtime
from backend.settings import load_settings

BASE = "http://127.0.0.1:8000"
WS = {"headers": {"Host": "127.0.0.1:8000"}}     # o TestClient usa "testserver" como Host no WebSocket


@pytest.fixture
def stack():
    settings = load_settings(session_id="boot01")
    sent = []
    coord = Coordinator(settings, sender=lambda route, payload: sent.append((route, json.loads(payload))))
    runtime = Runtime(settings, coord, open_sockets=False)
    app = create_app(runtime)
    with TestClient(app, base_url=BASE) as client:
        def inject(*objects):
            def run():
                for obj in objects:
                    coord.on_main(wire(obj), ADDR)
                coord.process()
                runtime.flush_now()
            client.portal.call(run)
        yield client, coord, runtime, inject, sent


def read_until(ws, predicate, limit=40):
    for _ in range(limit):
        msg = json.loads(ws.receive_text())
        if predicate(msg):
            return msg
    raise AssertionError("mensagem esperada não chegou")


def test_snapshot_inicial_delta_incremental_e_ack(stack):
    client, coord, runtime, inject, _ = stack
    with client.websocket_connect("/ws", **WS) as ws:
        snap = json.loads(ws.receive_text())
        assert snap["type"] == "snapshot" and snap["motivo"] == "conexao" and snap["cliente"] == "c1"
        assert snap["servico"]["estado"] == "OPERACIONAL" and snap["catalogo"]["revision"] == "demo-1"
        assert {s["id"] for s in snap["chaves"]} == {"g1-q-001", "g1-q-002", "g1-q-003"}
        assert snap["limites"]["atualizacao_ms"] == 200 and snap["area"]["municipio"] == "Uberlandia"
        inject(measurement("g1-mu-001", 1, a=10.0), switch_state("g1-q-001", "closed", 1))
        delta = read_until(ws, lambda m: m["type"] == "delta" and "mus" in m)
        assert delta["rev_from"] >= snap["rev"] and delta["rev"] == delta["rev_from"] + 1
        assert delta["mus"][0]["ch"]["A"]["v"] == [10.0] and delta["chaves"][0]["posicao"] == "closed"
        ws.send_text(json.dumps({"type": "ack", "rev": delta["rev"]}))
        ws.send_text(json.dumps({"type": "resync", "motivo": "lacuna"}))
        again = read_until(ws, lambda m: m["type"] == "snapshot")
        assert again["motivo"] == "lacuna" and again["mus"][0]["ch"]["A"]["v"] == [10.0]
        stats = client.portal.call(lambda: coord.clients["c1"]["lat"].count)
        assert stats == 1                                              # o ACK fechou a medição da revisão
    assert client.portal.call(lambda: len(coord.clients)) == 0


def test_limite_de_dois_clientes(stack):
    client, _coord, _runtime, _inject, _ = stack
    with client.websocket_connect("/ws", **WS) as a, client.websocket_connect("/ws", **WS) as b:
        assert json.loads(a.receive_text())["type"] == "snapshot"
        assert json.loads(b.receive_text())["type"] == "snapshot"
        with client.websocket_connect("/ws", **WS) as c:
            refused = json.loads(c.receive_text())
            assert refused["type"] == "error" and refused["codigo"] == "limite_de_clientes"
            with pytest.raises(WebSocketDisconnect):
                c.receive_text()


def test_comando_e_parametro_por_http(stack):
    client, coord, _runtime, inject, sent = stack
    inject(switch_state("g1-q-001", "closed", 1))
    ok = client.post("/api/commands", json={"switch_id": "g1-q-001", "action": "open"})
    assert ok.status_code == 202 and ok.json()["status"] == "sent" and ok.json()["chave"] == "g1-q-001"
    again = client.post("/api/commands", json={"switch_id": "g1-q-001", "action": "close"})
    assert again.status_code == 409 and again.json()["detail"]["codigo"] == "comando_pendente"
    bad = client.post("/api/commands", json={"switch_id": "g1-q-002", "action": "toggle"})
    assert bad.status_code == 409 and bad.json()["detail"]["codigo"] == "acao_desconhecida"
    assert client.post("/api/commands", json={"switch_id": "g1-q-002"}).status_code == 422
    commands = [obj for _route, obj in sent if obj.get("type") == "command"]
    assert len(commands) == 1 and commands[0]["data"]["action"] == "open"
    par = client.post("/api/parameters", json={"mu_id": "g1-mu-001", "parametro": "pickup_F50", "valor": 12.5})
    assert par.status_code == 202 and par.json()["status"] == "enviado"
    out = client.post("/api/parameters", json={"mu_id": "g1-mu-001", "parametro": "pickup_F50", "valor": 99999})
    assert out.status_code == 409 and out.json()["detail"]["codigo"] in ("solicitacao_pendente", "faixa_invalida")
    assert client.get("/api/cep/houses", params={"key": "g1-m5:7"}).status_code == 404
    diag = client.get("/api/diagnostics").json()
    assert diag["servico"]["estado"] == "OPERACIONAL" and all(diag["balanco_filas_fecha"].values())
    assert client.get("/api/health").json()["ok"] is True
    assert "attachment" in client.get("/api/evidence").headers["content-disposition"]


def test_origem_e_host_externos_sao_recusados():
    settings = load_settings(session_id="boot01")
    runtime = Runtime(settings, Coordinator(settings), open_sockets=False)
    app = create_app(runtime)
    with TestClient(app, base_url="http://evil.example") as outsider:
        assert outsider.get("/api/health").status_code == 403          # Host fora da lista (DNS rebinding)
    with TestClient(app, base_url=BASE) as client:
        assert client.get("/api/health").status_code == 200
        cross = client.post("/api/commands", json={"switch_id": "g1-q-001", "action": "open"},
                            headers={"Origin": "http://evil.example"})
        assert cross.status_code == 403
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws", headers={"Host": "127.0.0.1:8000", "Origin": "http://evil.example"}):
                pass
        same = client.post("/api/commands", json={"switch_id": "g1-q-002", "action": "open"},
                           headers={"Origin": BASE})
        assert same.status_code == 202, same.text


def test_cliente_lento_ressincroniza_em_vez_de_acumular():
    """Fila de dois lotes por cliente: o terceiro lote força snapshot; nada cresce sem limite."""
    settings = load_settings(session_id="boot01")
    clock = FakeClock()
    coord = Coordinator(settings, clock=clock, wall=lambda: 1.8e9)
    runtime = Runtime(settings, coord, open_sockets=False)
    coord.start()
    client = runtime.add_client()
    first = json.loads(client.queue.get_nowait())
    assert first["type"] == "snapshot" and client.queue.empty()
    for seq in range(1, 4):                                            # três lotes sem o cliente consumir
        clock.advance(0.2)
        coord.on_main(wire(measurement("g1-mu-001", seq, a=float(seq))), ADDR)
        coord.process()
        runtime.flush_now()
    assert client.queue.qsize() == 1                                   # deltas obsoletos descartados
    resync = json.loads(client.queue.get_nowait())
    assert resync["type"] == "snapshot" and resync["motivo"] == "fila_do_cliente_cheia"
    assert resync["mus"][0]["ch"]["A"]["v"] == [1.0, 2.0, 3.0]
    assert coord.clients[client.cid]["resyncs"] == 1
    clock.advance(0.2)
    coord.on_main(wire(measurement("g1-mu-001", 4, a=4.0)), ADDR)
    coord.process()
    runtime.flush_now()
    follow = json.loads(client.queue.get_nowait())
    assert follow["type"] == "delta" and follow["rev_from"] == resync["rev"]   # continuidade após o snapshot


def test_delta_acima_do_limite_nao_e_truncado():
    settings = load_settings(session_id="boot01")
    settings.limits = dict(settings.limits, ui_delta_limit_bytes=200)
    clock = FakeClock()
    coord = Coordinator(settings, clock=clock, wall=lambda: 1.8e9)
    runtime = Runtime(settings, coord, open_sockets=False)
    coord.start()
    client = runtime.add_client()
    client.queue.get_nowait()
    coord.on_main(wire(measurement("g1-mu-001", 1, a=1.0, b=2.0, c=3.0)), ADDR)
    coord.process()
    runtime.flush_now()
    msg = json.loads(client.queue.get_nowait())
    assert msg["type"] == "snapshot" and msg["motivo"] == "delta_excede_limite"
    assert runtime.oversize["delta"] == 1 and "delta_ui" in coord.degradations
