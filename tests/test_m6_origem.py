"""VI-05: origem do M6 escolhida em operação, por chave.

Cada chave fica na configuração de partida (na demonstração, o simulador neste computador) ou passa a um
M6 externo no formato TR-06 (IP e porta informados na interface). A troca não reinicia o backend, valida
tudo antes de mudar qualquer chave, é recusada com comando em andamento e devolve a posição da chave
trocada para "desconhecida" até o novo M6 relatar.
"""
from __future__ import annotations

import copy
import json

import pytest
from fastapi.testclient import TestClient

from conftest import FakeClock, switch_state

from backend.adapters.api import create_app
from backend.adapters.strict_json import wire
from backend.adapters.udp import UdpGateway
from backend.application.coordinator import M6_EXTERNAL_ROUTE, Coordinator
from backend.domain.switching import M6OriginBlocked
from backend.runtime import Runtime
from backend.settings import load_settings

ESP = ("10.132.160.50", 5006)


def est(estado, req=0, ts=1000, chave="CH-01", bloq=False):
    return {"tipo": "EST_CHAVE", "idChave": chave, "estado": estado, "bloqueadaTrip": bloq,
            "idRequisicao": req, "timestampMs": ts}


def feed_est(env, obj, addr=ESP):
    env.coord.on_main(wire(obj), addr)          # EST_CHAVE chega na porta do M3 (5003)
    env.coord.process()


def external(env, chaves=None, host=ESP[0], port=5006, only=True):
    return env.coord.set_m6_origin(host, port, only, {"g1-q-001": "CH-01"} if chaves is None else chaves)


def cmd_chave(env):
    return [(route, obj) for route, obj in env.sent if obj.get("tipo") == "CMD_CHAVE"][-1]


def coordinator(network_patch):
    settings = load_settings(session_id="boot01")
    settings.network = copy.deepcopy(settings.network)
    network_patch(settings.network)
    sent = []
    coord = Coordinator(settings, clock=FakeClock(), wall=lambda: 1.8e9,
                        sender=lambda route, payload: sent.append((route, json.loads(payload))))
    coord.start()
    return coord, settings


def test_na_partida_todas_as_chaves_seguem_o_simulador_local(env):
    view = env.coord.m6_origin_view()
    assert view["externo"] == {"host": None, "porta": 5006, "filtrar_origem": True}
    for item in view["chaves"].values():
        assert item["origem"] == "partida" and item["protocolo"] == "sctr-json" and item["rota"] == "m6_local"
        assert item["partida"]["local"] is True and item["destino"] == item["partida"]["destino"]
    assert env.coord.snapshot()["m6_origem"] == view


def test_chave_no_m6_externo_recebe_cmd_chave_no_ip_informado(env):
    routes = []
    env.coord.on_route_change = lambda name, host, port: routes.append((name, host, port))
    env.feed(switch_state("g1-q-001", "closed", 1))                         # posição relatada pelo simulador
    sw = env.coord.switchboard.switches["g1-q-001"]
    assert sw.position == "closed"
    view = external(env)
    assert routes == [(M6_EXTERNAL_ROUTE, "10.132.160.50", 5006)]
    assert env.settings.routes[M6_EXTERNAL_ROUTE] == {"host": "10.132.160.50", "port": 5006}
    q1 = view["chaves"]["g1-q-001"]
    assert q1["origem"] == "externo" and q1["protocolo"] == "m6-tr06" and q1["id_externo"] == "CH-01"
    assert q1["destino"] == "10.132.160.50:5006" and view["chaves"]["g1-q-002"]["origem"] == "partida"
    assert sw.position == "unknown" and sw.quality == "desconhecido"        # a posição do simulador deixa de valer
    assert env.coord.flush()["m6_origem"] == view

    cmd = env.coord.request_command("g1-q-001", "open")
    route, obj = cmd_chave(env)
    assert route == M6_EXTERNAL_ROUTE and obj["idChave"] == "CH-01" and obj["acao"] == "ABRIR"
    assert cmd["destino"] == "m6_externo (10.132.160.50:5006)"
    env.clock.advance(0.01)
    feed_est(env, est("ABERTA", obj["idRequisicao"], ts=5000))
    done = env.coord.switchboard.commands[cmd["id"]]
    assert done.status == "state_observed" and done.ack_status == "eco"
    assert sw.position == "open" and sw.feedback == "software"

    env.feed(switch_state("g1-q-001", "closed", 2))                         # simulador não sobrescreve o externo
    assert sw.position == "open"
    env.coord.request_command("g1-q-002", "open")                           # Q2 continua no simulador
    assert [route for route, o in env.sent if o.get("type") == "command"][-1] == "m6_local"
    assert any("M6 externo 10.132.160.50:5006" in e["texto"] for e in env.coord.journal.tail(20))


def test_filtro_de_origem_recusa_o_mesmo_idchave_vindo_de_outro_ip(env):
    external(env)
    sw = env.coord.switchboard.switches["g1-q-001"]
    feed_est(env, est("FECHADA"), addr=("127.0.0.2", 5006))                 # atuador simulado com o mesmo idChave
    assert sw.position == "unknown" and env.coord.reject_codes["origem_sem_vinculo"] == 1
    feed_est(env, est("FECHADA"))
    assert sw.position == "closed" and sw.quality == "atual"


def test_sem_filtro_aceita_o_estado_de_qualquer_ip(env):
    external(env, only=False)
    feed_est(env, est("FECHADA"), addr=("192.168.0.9", 5006))
    assert env.coord.switchboard.switches["g1-q-001"].position == "closed"


def test_voltar_para_a_partida_restaura_o_simulador_e_lembra_o_ip(env):
    external(env)
    view = env.coord.set_m6_origin("10.132.160.50", 5006, True, {})
    q1 = view["chaves"]["g1-q-001"]
    assert q1["origem"] == "partida" and q1["protocolo"] == "sctr-json" and q1["rota"] == "m6_local"
    assert view["externo"]["host"] == "10.132.160.50"
    env.feed(switch_state("g1-q-001", "closed", 1))
    assert env.coord.switchboard.switches["g1-q-001"].position == "closed"
    env.coord.request_command("g1-q-001", "open")
    assert [route for route, o in env.sent if o.get("type") == "command"][-1] == "m6_local"


@pytest.mark.parametrize("host,port,chaves,code", [
    ("10.0.0.300", 5006, {"g1-q-001": "CH-01"}, "host_invalido"),
    ("", 5006, {"g1-q-001": "CH-01"}, "host_invalido"),
    ("0.0.0.0", 5006, {"g1-q-001": "CH-01"}, "host_invalido"),
    ("10.0.0.5", 0, {"g1-q-001": "CH-01"}, "porta_invalida"),
    ("10.0.0.5", 70000, {"g1-q-001": "CH-01"}, "porta_invalida"),
    ("10.0.0.5", "abc", {"g1-q-001": "CH-01"}, "porta_invalida"),
    ("10.0.0.5", 5006, {"g1-q-009": "CH-01"}, "chave_sem_vinculo"),
    ("10.0.0.5", 5006, {"g1-q-001": ""}, "id_externo_invalido"),
    ("10.0.0.5", 5006, {"g1-q-001": "CH 01"}, "id_externo_invalido"),
    ("10.0.0.5", 5006, {"g1-q-001": "CH-01", "g1-q-002": "CH-01"}, "id_externo_repetido"),
])
def test_entrada_invalida_nao_muda_nenhuma_chave(env, host, port, chaves, code):
    before = env.coord.m6_origin_view()
    with pytest.raises(M6OriginBlocked) as exc:
        env.coord.set_m6_origin(host, port, True, chaves)
    assert exc.value.code == code
    assert env.coord.m6_origin_view() == before and M6_EXTERNAL_ROUTE not in env.settings.routes


def test_porta_em_texto_numerico_e_aceita(env):
    assert external(env, port="5006")["chaves"]["g1-q-001"]["destino"] == "10.132.160.50:5006"


def test_troca_recusada_com_comando_em_andamento(env):
    cmd = env.coord.request_command("g1-q-002", "open")
    with pytest.raises(M6OriginBlocked) as exc:
        external(env)
    assert exc.value.code == "comando_pendente" and cmd["id"] in exc.value.message
    assert env.coord.m6_origin_view()["chaves"]["g1-q-001"]["origem"] == "partida"


def test_idchave_do_atuador_de_partida_nao_se_repete_no_externo():
    coord, _ = coordinator(lambda net: net["m6_tr06"].update(enabled=True, switches={"g1-q-003": "CH-01"}))
    with pytest.raises(M6OriginBlocked) as exc:
        coord.set_m6_origin("10.132.160.50", 5006, True, {"g1-q-001": "CH-01"})
    assert exc.value.code == "id_externo_repetido"
    view = coord.set_m6_origin("10.132.160.50", 5006, True, {"g1-q-003": "CH-01"})   # a própria Q3 pode migrar
    assert view["chaves"]["g1-q-003"]["rota"] == M6_EXTERNAL_ROUTE
    assert view["chaves"]["g1-q-003"]["partida"]["rota"] == "m6_tr06"


def test_configuracao_pode_partir_com_m6_externo():
    coord, settings = coordinator(lambda net: net["m6_externo"].update(host="10.132.160.50",
                                                                       switches={"g1-q-001": "CH-01"}))
    assert coord.state == "OPERACIONAL"
    assert coord.m6_origin_view()["chaves"]["g1-q-001"]["origem"] == "externo"
    assert settings.routes[M6_EXTERNAL_ROUTE] == {"host": "10.132.160.50", "port": 5006}


def test_configuracao_de_m6_externo_invalida_vira_problema_de_configuracao():
    coord, _ = coordinator(lambda net: net["m6_externo"].update(host="nao-e-ip", switches={"g1-q-001": "CH-01"}))
    assert any(p.startswith("m6_externo:") for p in coord.config_problems)
    assert coord.m6_origin_view()["chaves"]["g1-q-001"]["origem"] == "partida"


def test_gateway_troca_o_destino_em_operacao():
    gw = UdpGateway({"m6_local": {"host": "127.0.0.1", "port": 5006}})
    try:
        gw.set_route(M6_EXTERNAL_ROUTE, "10.0.0.5", "5006")
        assert gw.routes[M6_EXTERNAL_ROUTE] == ("10.0.0.5", 5006) and gw.routes["m6_local"] == ("127.0.0.1", 5006)
    finally:
        gw.close()


def test_api_troca_a_origem_e_recusa_entrada_invalida():
    settings = load_settings(session_id="boot01")
    coord = Coordinator(settings, sender=lambda route, payload: None)
    runtime = Runtime(settings, coord, open_sockets=False)
    with TestClient(create_app(runtime), base_url="http://127.0.0.1:8000") as client:
        r = client.post("/api/m6", json={"host": "10.132.160.50", "porta": 5006, "filtrar_origem": True,
                                         "chaves": {"g1-q-001": "CH-01"}})
        assert r.status_code == 200 and r.json()["chaves"]["g1-q-001"]["origem"] == "externo"
        assert client.get("/api/m6").json()["externo"]["host"] == "10.132.160.50"
        r = client.post("/api/m6", json={"host": "x", "chaves": {"g1-q-002": "CH-02"}})
        assert r.status_code == 409 and r.json()["detail"]["codigo"] == "host_invalido"
        assert client.get("/api/diagnostics").json()["m6_origem"]["chaves"]["g1-q-002"]["origem"] == "partida"
