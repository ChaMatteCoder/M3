"""VD-04/VD-05/VI-05 com um M6 no formato TR-06 (CMD_CHAVE 103/2 e EST_CHAVE 103/1).

Formato e semântica conforme o reporte técnico TR-06 de um atuador ESP32 da disciplina:
- sem aceite separado: o EST_CHAVE que repete o idRequisicao do pedido pendente é a confirmação;
- FECHAR em BLOQUEADA_TRIP é respondido com ABERTA + bloqueadaTrip=true (recusa por proteção);
- heartbeat a cada 1 s repete o último idRequisicao processado;
- estado mantido em variável de software (feedback "software").
"""
from __future__ import annotations

import copy
import json

import pytest

from conftest import ADDR, FakeClock, switch_state

from backend.adapters.strict_json import wire
from backend.application.coordinator import Coordinator
from backend.settings import load_settings

ESP = ("192.168.0.60", 5002)


@pytest.fixture
def tr(env):
    settings = load_settings(session_id="boot01")
    settings.network = copy.deepcopy(settings.network)
    settings.network["m6_tr06"].update(enabled=True, switches={"g1-q-001": "CH-01"})
    clock = FakeClock()
    sent = []
    coord = Coordinator(settings, clock=clock, wall=lambda: 1.8e9,
                        sender=lambda route, payload: sent.append((route, json.loads(payload))))
    coord.start()
    env.coord, env.clock, env.sent, env.settings = coord, clock, sent, settings
    return env


def est(estado, req=0, bloq=False, ts=1000, chave="CH-01", **extra):
    return {"tipo": "EST_CHAVE", "idChave": chave, "estado": estado, "bloqueadaTrip": bloq,
            "idRequisicao": req, "timestampMs": ts, **extra}


def feed_tr06(env, obj, addr=ESP):
    env.coord.on_m6tr06(obj if isinstance(obj, bytes) else wire(obj), addr)
    env.coord.process()


def last_cmd(env):
    return [obj for route, obj in env.sent if obj.get("tipo") == "CMD_CHAVE"][-1]


def test_comando_sai_no_formato_tr06_so_para_a_chave_mapeada(tr):
    sb = tr.coord.switchboard
    assert sb.switches["g1-q-001"].protocol == "m6-tr06" and sb.switches["g1-q-001"].external_id == "CH-01"
    view = tr.coord.request_command("g1-q-001", "close")
    route, obj = [(r, o) for r, o in tr.sent if o.get("tipo") == "CMD_CHAVE"][-1]
    assert route == "m6_tr06"
    assert obj["tipo"] == "CMD_CHAVE" and obj["origem"] == "MODULO3" and obj["idChave"] == "CH-01"
    assert obj["acao"] == "FECHAR" and isinstance(obj["idRequisicao"], int) and obj["idRequisicao"] > 1
    assert tr.coord.m6tr06.command_for(obj["idRequisicao"]) == view["id"]
    tr.coord.request_command("g1-q-002", "open")                        # chave fora do mapa: contrato canônico
    route, obj = [(r, o) for r, o in tr.sent if o.get("type") == "command"][-1]
    assert route == "m6_local" and obj["type"] == "command"


def test_eco_do_idrequisicao_confirma_o_comando(tr):
    view = tr.coord.request_command("g1-q-001", "close")
    req = last_cmd(tr)["idRequisicao"]
    tr.clock.advance(0.008)
    feed_tr06(tr, est("FECHADA", req, ts=2000, extra_desconhecido=1))   # campo extra é ignorado
    cmd = tr.coord.switchboard.commands[view["id"]]
    sw = tr.coord.switchboard.switches["g1-q-001"]
    assert cmd.status == "state_observed" and cmd.ack_status == "eco" and cmd.ack_latency_ms == 8.0
    assert sw.position == "closed" and sw.feedback == "software" and sw.lockout is False
    assert sw.state_command_id == view["id"] and sw.pending_command_id is None
    assert any("software" in n for n in cmd.notes)
    assert not any("sem aceite prévio" in n for n in cmd.notes)


def test_fechar_em_bloqueio_por_trip_e_recusa(tr):
    feed_tr06(tr, est("ABERTA", 0, bloq=True, ts=1000))                 # heartbeat: bloqueada por TRIP
    sw = tr.coord.switchboard.switches["g1-q-001"]
    assert sw.lockout is True and sw.position == "open"
    view = tr.coord.request_command("g1-q-001", "close")
    req = last_cmd(tr)["idRequisicao"]
    feed_tr06(tr, est("ABERTA", req, bloq=True, ts=1100))
    cmd = tr.coord.switchboard.commands[view["id"]]
    assert cmd.status == "rejected" and "bloqueada por proteção" in cmd.reason
    assert sw.pending_command_id is None
    # ABRIR durante o bloqueio é aceito (mantém aberta).
    view2 = tr.coord.request_command("g1-q-001", "open")
    feed_tr06(tr, est("ABERTA", last_cmd(tr)["idRequisicao"], bloq=True, ts=1200))
    assert tr.coord.switchboard.commands[view2["id"]].status == "state_observed"
    # TRIP FIM: bloqueio liberado, chave continua aberta.
    feed_tr06(tr, est("ABERTA", last_cmd(tr)["idRequisicao"], bloq=False, ts=2200))
    assert sw.lockout is False and sw.position == "open"


def test_heartbeat_com_id_antigo_nao_correlaciona(tr):
    view = tr.coord.request_command("g1-q-001", "close")
    req = last_cmd(tr)["idRequisicao"]
    feed_tr06(tr, est("FECHADA", req, ts=1000))
    # Depois, o M2 abre a chave por TRIP; o heartbeat ainda traz o último idRequisicao (do FECHAR).
    feed_tr06(tr, est("ABERTA", req, bloq=True, ts=3000))
    sw = tr.coord.switchboard.switches["g1-q-001"]
    cmd = tr.coord.switchboard.commands[view["id"]]
    assert sw.position == "open" and sw.lockout is True and sw.state_command_id is None
    assert cmd.status == "state_observed"                               # o FECHAR continua confirmado


def test_eco_perdido_heartbeat_seguinte_confirma(tr):
    view = tr.coord.request_command("g1-q-001", "close")
    req = last_cmd(tr)["idRequisicao"]
    tr.clock.advance(0.9)                                               # resposta imediata perdida na rede
    feed_tr06(tr, est("FECHADA", req, ts=1900))                         # heartbeat de 1 s com o mesmo id
    assert tr.coord.switchboard.commands[view["id"]].status == "state_observed"


def test_sem_resposta_fica_nao_confirmado_sem_reenvio(tr):
    view = tr.coord.request_command("g1-q-001", "close")
    tr.clock.advance(1.05)
    tr.coord.tick()
    cmd = tr.coord.switchboard.commands[view["id"]]
    assert cmd.status == "unconfirmed"
    tr.clock.advance(1.0)
    tr.coord.tick()
    assert tr.coord.switchboard.switches["g1-q-001"].pending_command_id is None
    assert len([o for _r, o in tr.sent if o.get("tipo") == "CMD_CHAVE"]) == 1


def test_entradas_invalidas_e_porta_principal(tr):
    feed_tr06(tr, est("MEIO", 0))
    feed_tr06(tr, est("ABERTA", 0, chave="CH-99"))
    feed_tr06(tr, est("ABERTA", -1))
    feed_tr06(tr, b'{"tipo":"EST_CHAVE",')
    codes = tr.coord.reject_codes
    assert codes["enum_invalido"] == 1 and codes["chave_sem_vinculo"] == 1
    assert codes["campo_invalido"] == 1 and codes["json_invalido"] == 1
    assert tr.coord.switchboard.switches["g1-q-001"].position == "unknown"
    tr.coord.on_main(wire(est("FECHADA", 0, ts=5000)), ADDR)            # também aceito na porta 53003
    tr.coord.process()
    assert tr.coord.switchboard.switches["g1-q-001"].position == "closed"
    # Estado no formato canônico para a chave TR-06 vem de outra origem: não substitui.
    tr.coord.on_main(wire(switch_state("g1-q-001", "open", 1)), ADDR)
    tr.coord.process()
    assert tr.coord.switchboard.switches["g1-q-001"].position == "closed"


def test_ordem_e_reinicio_da_placa(tr):
    sw = tr.coord.switchboard.switches["g1-q-001"]
    feed_tr06(tr, est("FECHADA", 0, ts=50_000))
    feed_tr06(tr, est("ABERTA", 0, ts=49_500))                          # atrasado: não regride
    assert sw.position == "closed"
    feed_tr06(tr, est("ABERTA", 0, ts=1_200))                           # millis() voltou: placa reiniciou
    assert sw.position == "open" and sw.session_id.endswith("boot1")


def test_projecao_m4_usa_estado_do_tr06(tr):
    feed_tr06(tr, est("FECHADA", 0, ts=1000))
    msgs = [o for r, o in tr.sent if r == "m4_local" and o["data"]["asset_id"] == "g1-casa-001"]
    assert msgs[-1]["data"]["position"] == "closed" and msgs[-1]["data"]["state_quality"] == "good"
