"""Perfil M2 v0.2 (combinado em 05/12/2026): TRIP pelo 200/3, alarmes do 200/4, arbitragem do FECHAR,
tipo_curva, regra pickup_F50 > pickup_F51 e 200/1/200/2 no M6 simulado."""
from __future__ import annotations

import json

import pytest

from conftest import switch_state

from backend.domain.switching import CommandBlocked
from backend.domain.supervision import M2_PROTECTION_ID, ParameterBlocked


def ev(kind: str, id_mu: int = 3, t: str = "2026-12-05T14:03:22.123Z") -> dict:
    return {"URI": "200/3", "idMU": id_mu, "timeStamping": t, "tipoEvento": kind, "descricao": "teste"}


def failure(code: str, id_mu: int = 3, t: str = "2026-12-05T14:03:22.423Z") -> dict:
    return {"URI": "200/4", "idMU": id_mu, "timeStamping": t, "codigoErro": code, "descricao": "teste",
            "estadoSistema": "E5 - Erro de rede"}


def test_200_3_liga_e_desliga_o_trip_com_a_funcao(env):
    prot = env.coord.protection
    env.feed(ev("INICIO_CURTO_51"))
    state = prot.states[("g1-mu-003", M2_PROTECTION_ID)]
    assert state["estado"] == "trip" and state["funcao"] == 51 and state["evento"] == "INICIO_CURTO_51"
    assert prot.state_of_mu("g1-mu-003") == "trip"
    assert env.coord.switchboard.switches["g1-q-003"].position == "unknown"    # trip não é posição
    env.feed(ev("FIM_EVENTO", t="2026-12-05T14:03:25.000Z"))
    assert prot.state_of_mu("g1-mu-003") == "normal" and prot.states[("g1-mu-003", M2_PROTECTION_ID)]["funcao"] == 51
    env.feed(ev("INICIO_CURTO_50", t="2026-12-05T14:03:24.000Z"))             # fora de ordem: não regride
    assert prot.state_of_mu("g1-mu-003") == "normal"
    assert env.coord.outcomes["m2_evento_fora_de_ordem"] == 1
    env.feed(ev("INICIO_CURTO_50", t="2026-12-05T14:03:26.000Z"))
    assert prot.states[("g1-mu-003", M2_PROTECTION_ID)]["funcao"] == 50
    assert any("TRIP ligado na g1-mu-003" in e["texto"] for e in env.coord.journal.tail(50))


def test_rotulo_desconhecido_e_idmu_sem_vinculo_nao_inventam_estado(env):
    env.feed(ev("INICIO_EVENTO"))
    env.feed(ev("INICIO_CURTO_50", id_mu=9))
    assert env.coord.protection.state_of_mu("g1-mu-003") == "unknown"
    assert [e["estado_mapeado"] for e in env.coord.protection.m2_events] == [None, "trip"]
    assert env.coord.outcomes["m2_sem_vinculo"] == 1


def test_fechar_recusado_enquanto_o_trip_estiver_ligado(env):
    env.feed(switch_state("g1-q-003", "open", 1))
    env.feed(ev("INICIO_CURTO_50"))
    with pytest.raises(CommandBlocked) as info:
        env.coord.request_command("g1-q-003", "close")
    assert info.value.code == "trip_protecao_ativo" and not env.commands_sent()
    env.coord.request_command("g1-q-002", "close")                            # outra MU: liberado
    env.feed(switch_state("g1-q-003", "closed", 2))
    env.coord.request_command("g1-q-003", "open")                             # ABRIR nunca é bloqueado pelo trip
    env.feed(ev("FIM_EVENTO", t="2026-12-05T14:03:30.000Z"))
    env.feed(switch_state("g1-q-003", "open", 3))
    assert env.coord.protection.state_of_mu("g1-mu-003") == "normal"


def test_alarmes_200_4_abertos_e_encerrados_pelos_avisos_combinados(env):
    prot = env.coord.protection
    env.feed(failure("TIMEOUT_REDE_WDT"))
    env.feed(failure("TIMEOUT_REDE_WDT", t="2026-12-05T14:03:23.000Z"))
    alarm = prot.m2_alarms[("g1-mu-003", "TIMEOUT_REDE_WDT")]
    assert alarm["ativo"] and alarm["ocorrencias"] == 2
    env.feed(ev("MU_RESTABELECIDA", t="2026-12-05T14:03:24.000Z"))
    assert not alarm["ativo"] and alarm["encerrado_por"] == "MU_RESTABELECIDA"
    assert prot.state_of_mu("g1-mu-003") == "unknown"                          # aviso de MU não é estado de proteção
    env.feed(failure("FALHA_MECANICA_50BF", t="2026-12-05T14:03:25.000Z"))
    assert prot.m2_alarms[("g1-mu-003", "FALHA_MECANICA_50BF")]["ativo"]
    env.feed(ev("FIM_EVENTO", t="2026-12-05T14:03:26.000Z"))
    assert not prot.m2_alarms[("g1-mu-003", "FALHA_MECANICA_50BF")]["ativo"]
    env.feed(failure("TIMEOUT_REDE_WDT", t="2026-12-05T14:03:27.000Z"))
    env.feed(ev("MU_REMOVIDA", t="2026-12-05T14:03:37.000Z"))
    assert prot.m2_alarms[("g1-mu-003", "TIMEOUT_REDE_WDT")]["encerrado_por"] == "MU_REMOVIDA"
    snap = env.coord.snapshot()
    assert {a["codigo"] for a in snap["alarmes_m2"]} == {"TIMEOUT_REDE_WDT", "FALHA_MECANICA_50BF"}


def test_tipo_curva_liberado_com_codigos_inteiros(env):
    view = env.coord.request_parameter("g1-mu-001", "tipo_curva", 2.0)
    sent = [obj for _route, obj in env.sent if obj.get("URI") == "100/11"]
    assert sent[-1]["valor"] == 2 and isinstance(sent[-1]["valor"], int)
    assert json.dumps(sent[-1]["valor"]) == "2"
    env.feed({"URI": "100/11", "idMU": 1, "parametro": "tipo_curva", "valor": 2, "reconhecimento": True})
    assert env.coord.params.requests[view["id"]].status == "reconhecido"
    curve = next(p for p in env.coord.params.options()["parametros"] if p["nome"] == "tipo_curva")
    assert curve["disponivel"] and [o["valor"] for o in curve["opcoes"]] == [0, 1, 2, 3]


def test_regra_pickup_50_maior_que_51_com_valores_em_vigor(env):
    params = env.coord.params
    # Sem valor em vigor conhecido, o M3 envia e o M2 decide.
    first = env.coord.request_parameter("g1-mu-003", "pickup_F51", 25.0)
    env.feed({"URI": "100/11", "idMU": 3, "parametro": "pickup_F51", "valor": 25.0, "reconhecimento": True})
    assert params.requests[first["id"]].status == "reconhecido"
    with pytest.raises(ParameterBlocked) as info:
        env.coord.request_parameter("g1-mu-003", "pickup_F50", 20.0)
    assert info.value.code == "regra_pickup"
    env.coord.request_parameter("g1-mu-003", "pickup_F50", 40.0)
    env.feed({"URI": "100/11", "idMU": 3, "parametro": "pickup_F50", "valor": 40.0, "reconhecimento": True})
    with pytest.raises(ParameterBlocked) as info:
        env.coord.request_parameter("g1-mu-003", "pickup_F51", 45.0)
    assert info.value.code == "regra_pickup"
    env.coord.request_parameter("g1-mu-001", "pickup_F50", 20.0)              # outra MU: valores desconhecidos
    assert params.options()["regras"] == [{"maior": "pickup_F50", "menor": "pickup_F51"}]


def test_simulador_m6_abre_disjuntores_do_200_1_e_do_200_2():
    from simulators.common import load_catalog, load_network
    from simulators.m6_chaves import M6Simulator

    network = load_network(None)
    sim = M6Simulator(network, load_catalog(network, None), quiet=True)
    sim.sender.send = lambda obj, routes: b""                                 # sem rede neste teste
    sim.handle(json.dumps({"URI": "200/1", "idMU": 3, "idAtivo": "DJ-03", "timeStamping": "2026-12-05T14:03:22.123Z",
                           "funcaoAtuada": "F51", "correnteTrip": 240.5, "comando": 1}).encode())
    for _ in range(50):
        sim.step()
        if sim.position["g1-q-003"] == "open":
            break
        __import__("time").sleep(0.002)
    assert sim.position == {"g1-q-001": "closed", "g1-q-002": "closed", "g1-q-003": "open"}
    assert not any(sim.trip.values())                                         # sem bloqueio guardado no M6
    sim.on_control({"controle": "falha", "modo": "sem_estado", "chave": "g1-q-001"})
    sim.handle(json.dumps({"URI": "200/2", "idMU": 1, "idAtivo": "DJ-MONTANTE", "timeStamping": "x",
                           "motivoFalha": "teste", "comando": 1}).encode())
    for _ in range(50):
        sim.step()
        if sim.position["g1-q-002"] == "open":
            break
        __import__("time").sleep(0.002)
    assert sim.position == {"g1-q-001": "closed", "g1-q-002": "open", "g1-q-003": "open"}


def test_simulador_m2_regras_e_curva():
    from simulators.m2_protecao import accept_parameter, curve_time

    current = {"pickup_F50": 100.0, "pickup_F51": 80.0, "dial_F51": 0.05, "tipo_curva": 0.0}
    assert accept_parameter("pickup_F50", 25.0, current) is None              # 25 < pickup_F51 em vigor
    assert accept_parameter("pickup_F51", 25.0, current) == 25.0
    assert accept_parameter("tipo_curva", 2, current) == 2.0
    assert accept_parameter("tipo_curva", 1.5, current) is None and accept_parameter("tipo_curva", 4, current) is None
    assert accept_parameter("dial_F51", 0, current) is None
    assert curve_time(20.0, 25.0, 0.05, 0) == float("inf")
    assert 1.0 < curve_time(32.0, 25.0, 0.05, 0) < 1.5
