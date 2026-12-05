"""VI-02, VI-03, VI-04, VI-08 e VQ-05 — perfis externos, proteção, saída M4 e parametrização."""
from __future__ import annotations

import json

import pytest
from jsonschema import Draft202012Validator

from conftest import command_ack, envelope, fixture_json, measurement, switch_state

from backend.adapters import canonical
from backend.adapters.profiles import DeclarativeRmsProfile
from backend.adapters.strict_json import wire
from backend.domain.supervision import ParameterBlocked

SCHEMA = Draft202012Validator(fixture_json("schemas/messages.schema.json"))
M1_ADDR = ("192.168.0.11", 4210)


# ------------------------------------------------------------- VI-02 / VQ-05
def test_vi02_mesma_medicao_em_dois_perfis_resulta_no_mesmo_estado_normalizado(env):
    """M3-RI-02: 12300/11900/12100 mA do perfil externo == 12,3/11,9/12,1 A do canônico."""
    canonical_msg = fixture_json("examples/01_measurement.json")
    external_msg = fixture_json("examples_external/measurement_ma.json")
    profile = DeclarativeRmsProfile(fixture_json("profiles/external_rms_ma.example.json"))
    normalized = profile.normalize(external_msg, ("127.0.0.1", 5000), 1.0)
    expected = canonical.validate(canonical_msg)["data"]
    assert normalized.mu_id == expected["mu_id"] == "g1-mu-001"
    assert [ch for ch, _ in normalized.samples] == [ch for ch, _ in expected["samples"]]
    for (_, got), (_, want) in zip(normalized.samples, expected["samples"]):
        assert got == pytest.approx(want, rel=1e-12)
    assert normalized.unit_in == "mA" and normalized.producer_time == "2026-10-27T21:00:00Z"
    # Pelo endpoint externo do produto, o estado do domínio fica em ampere.
    env.coord.on_external("external-rms-ma-demo-1", wire(external_msg), ("127.0.0.1", 5000))
    env.coord.process()
    mu = env.coord.inventory.mus["g1-mu-001"]
    assert mu.channels["A"].last_v == pytest.approx(12.3) and mu.meta()["unidade_origem"] == "mA"


def test_vq05_conversao_declarada_e_grandeza_incompativel(env):
    """M3-RQ-05: 12000 mA -> 12 A; valor instantâneo não vira RMS por rótulo ou escala."""
    msg = {"relay": "rele-01", "timestamp": "2026-10-27T21:00:00Z", "currents_rms_ma": {"a": 12000}}
    env.coord.on_external("external-rms-ma-demo-1", wire(msg), ("127.0.0.1", 5000))
    env.coord.process()
    mu = env.coord.inventory.mus["g1-mu-001"]
    assert mu.channels["A"].last_v == pytest.approx(12.0) and sorted(mu.channels) == ["A"]   # fases B/C ausentes
    bad_profile = fixture_json("profiles/external_rms_ma.example.json")
    bad_profile["quantity"] = "current_instantaneous"
    with pytest.raises(ValueError):
        DeclarativeRmsProfile(bad_profile)
    instantaneous = measurement("g1-mu-002", 1, a=5.0)
    instantaneous["data"]["samples"][0]["quantity"] = "current_instantaneous"
    env.feed(instantaneous)
    no_clock = fixture_json("examples/09_new_mu_without_clock.json")    # MU sem relógio próprio
    env.feed(no_clock)
    assert "g1-mu-002" not in env.coord.inventory.mus and env.coord.reject_codes["grandeza_incompativel"] == 1
    meta = env.coord.inventory.mus["g2-mu-099"].meta()
    assert meta["tempo_produtor"] is None and meta["tempo_produtor_tipo"] == "desconhecido"
    assert meta["ref_tempo"] == "recepcao_m3"                           # origem temporal identificada
    # Mesma identidade vinda por outro perfil/instância é conflito de origem, não fusão silenciosa.
    env.feed(measurement("g1-mu-001", 1, a=99.0))
    assert mu.channels["A"].last_v == pytest.approx(12.0) and env.coord.outcomes["medicao_origem_conflitante"] == 1


def test_vi02_perfil_m1_achatado_identidade_por_origem_e_contador_bruto(env):
    """S-09: sem idMU no JSON; contador local preservado, não convertido para UTC."""
    doc = fixture_json("examples_peers/m1_heitor_documentado.json")
    env.coord.on_m1(wire(doc), M1_ADDR)
    env.coord.on_main(wire(doc), ("192.168.0.12", 4210))                # também aceito na porta principal
    env.coord.process()
    inv = env.coord.inventory.mus
    assert sorted(inv) == ["m1-192.168.0.11-4210", "m1-192.168.0.12-4210"]   # chave temporária de descoberta
    mu = inv["m1-192.168.0.11-4210"]
    assert (mu.channels["A"].last_v, mu.channels["B"].last_v, mu.channels["C"].last_v) == (12.04, 11.98, 12.1)
    meta = mu.meta()
    assert meta["tempo_produtor"] == "18274635" and meta["tempo_produtor_tipo"] == "contador_bruto"
    assert meta["flags"] == {"pickup_ativo": False, "anomalia": False} and meta["ativo"] is None
    bad = dict(doc, rms_fase_a=-3)
    env.coord.on_m1(wire(bad), M1_ADDR)
    assert env.coord.reject_codes["rms_negativo"] == 1


def test_vi02_alias_configurado_vincula_origem_m1_ao_catalogo(env):
    from backend.adapters.profiles import HeitorM1Profile
    env.coord.m1 = HeitorM1Profile(env.settings.m1_profile,
                                   {"origins": [{"host": "192.168.0.11", "port": None, "mu_id": "g1-mu-001"}],
                                    "discover_unknown_origins": False})
    doc = fixture_json("examples_peers/m1_heitor_documentado.json")
    env.coord.on_m1(wire(doc), M1_ADDR)
    env.coord.on_m1(wire(doc), ("192.168.0.99", 1))                      # origem sem perfil: rejeitada
    env.coord.process()
    assert env.coord.inventory.mus["g1-mu-001"].asset_id == "g1-casa-001"
    assert env.coord.reject_codes["origem_sem_perfil"] == 1


def test_sem_perfil_e_formato_desconhecido_sao_diagnosticados(env):
    env.feed({"corrente": 12.0, "id": "x"})
    env.feed({"URI": "999/9", "idMU": 1})
    assert env.coord.reject_codes["sem_perfil"] == 1 and env.coord.reject_codes["uri_desconhecida"] == 1


# -------------------------------------------------------------------- VI-03
def test_vi03_avisos_m2_repetido_mudanca_e_silencio(env):
    """M3-RI-03: condição recebida, disponibilidade e estado reportado pelo M6 são distintos."""
    def protection(seq, state):
        return envelope("protection", 2, "g1-m2", seq, {"mu_id": "g1-mu-001", "protection_id": "f50-g1-mu-001",
                                                         "function": 50, "state": state,
                                                         "observed_at": "2026-11-16T21:00:01Z"})
    env.feed(switch_state("g1-q-001", "closed", 1))
    env.feed(protection(1, "trip"))
    env.feed(protection(2, "trip"))                                     # aviso repetido
    key = ("g1-mu-001", "f50-g1-mu-001")
    assert env.coord.protection.states[key]["estado"] == "trip" and env.coord.protection.states[key]["repeticoes"] == 1
    assert env.coord.switchboard.switches["g1-q-001"].position == "closed"   # trip não comprova abertura
    env.clock.advance(30)
    env.coord.tick()
    assert env.coord.protection.states[key]["estado"] == "trip"         # silêncio não significa normalização
    env.feed(protection(3, "normal"))
    assert env.coord.protection.state_of_mu("g1-mu-001") == "normal"
    env.feed(protection(2, "trip"))                                     # atrasada: não regride
    assert env.coord.protection.state_of_mu("g1-mu-001") == "normal"


def test_vi03_recursos_m2_por_uri_sem_inventar_trip(env):
    env.feed(fixture_json("examples_peers/m2_200_3_exemplo_proposto.json"))
    env.feed(fixture_json("examples_peers/m2_200_4_exemplo_sintetico.json"))
    events = list(env.coord.protection.m2_events)
    assert [e["classe"] for e in events] == ["evento", "diagnostico"]
    assert events[0]["mu"] == "g1-mu-003" and events[0]["tipo_evento"] == "INICIO_EVENTO"
    assert events[0]["estado_mapeado"] is None                          # rótulo sem mapeamento no perfil
    assert events[1]["codigo_erro"] == "TIMEOUT_REDE_WDT" and events[1]["estado_sistema"] == "E5"
    assert env.coord.protection.state_of_mu("g1-mu-003") == "unknown"   # diagnóstico não é estado de proteção
    assert env.coord.switchboard.switches["g1-q-003"].position == "unknown"   # nem posição de chave


# -------------------------------------------------------------------- VI-04
def m4(env):
    return [obj for route, obj in env.sent if route == "m4_local" and obj["type"] == "supervisor_state"]


def test_vi04_projecao_m4_valida_e_coerente_com_o_estado(env):
    """M3-RI-04: supervisor_state por ativo; RMS sozinho não dispara a saída."""
    env.coord.tick()
    first = m4(env)
    assert {m["data"]["asset_id"] for m in first} == {"g1-casa-001", "g1-casa-002", "g1-casa-003"}
    for msg in first:
        SCHEMA.validate(msg)
        canonical.validate(json.loads(wire(msg)))
        assert msg["source"]["module"] == 3 and msg["data"]["topology_revision"] == "demo-1"
        assert msg["data"]["position"] == "unknown" and msg["data"]["state_quality"] == "unknown"
        assert msg["data"]["last_command_status"] == "none" and msg["data"]["last_command_id"] is None
    count = len(m4(env))
    env.feed(measurement("g1-mu-001", 1, a=10.0))                       # atualização só de RMS
    assert len(m4(env)) == count
    env.feed(switch_state("g1-q-001", "closed", 1))
    changed = m4(env)[count:]
    assert len(changed) == 1 and changed[0]["data"]["position"] == "closed"
    assert changed[0]["data"]["state_quality"] == "good" and changed[0]["data"]["mu_id"] == "g1-mu-001"
    cmd = env.coord.request_command("g1-q-001", "open")
    env.feed(command_ack(cmd["id"], "g1-q-001", "accepted", 2))
    env.feed(switch_state("g1-q-001", "open", 3, command_id=cmd["id"]))
    statuses = [m["data"]["last_command_status"] for m in m4(env) if m["data"]["asset_id"] == "g1-casa-001"]
    assert statuses[-3:] == ["sent", "accepted", "state_observed"]
    last = [m for m in m4(env) if m["data"]["asset_id"] == "g1-casa-001"][-1]
    assert last["data"]["position"] == "open" and last["data"]["last_command_id"] == cmd["id"]
    sequences = [m["sequence"] for m in env.sent and [o for _r, o in env.sent]]
    assert sequences == sorted(sequences) and len(set(sequences)) == len(sequences)
    # Resumo periódico de 1 s para todos os ativos, mesmo sem mudança.
    before = len(m4(env))
    env.clock.advance(1.01)
    env.coord.tick()
    assert len(m4(env)) - before == 3
    env.clock.advance(1.5)                                             # silêncio do M6: qualidade passa a stale
    env.coord.tick()
    assert [m for m in m4(env) if m["data"]["asset_id"] == "g1-casa-001"][-1]["data"]["state_quality"] == "stale"


# -------------------------------------------------------------------- VI-08
def param_requests(env):
    return [(route, obj) for route, obj in env.sent if obj.get("URI") == "100/11"]


def test_vi08_parametrizacao_100_11_destino_campo_e_valor(env):
    """M3-RI-08: uma solicitação por par MU/parâmetro, sem reenvio; reconhecimento separado do envio."""
    view = env.coord.request_parameter("g1-mu-003", "pickup_F51", 15.0)
    sent = param_requests(env)
    assert sent == [("m2_local", {"URI": "100/11", "idMU": 3, "parametro": "pickup_F51", "valor": 15.0,
                                  "reconhecimento": False})]
    assert sent[0][1] == fixture_json("examples_peers/m3_100_11_solicitacao_proposta.json")
    assert view["status"] == "enviado"
    for mu, name, value, code in [("g1-mu-003", "pickup_F51", 16.0, "solicitacao_pendente"),
                                  ("g1-mu-001", "pickup_F50", float("inf"), "valor_invalido"),
                                  ("g1-mu-001", "pickup_F50", "12", "valor_invalido"),
                                  ("g1-mu-001", "pickup_F50", 5000.0, "faixa_invalida"),
                                  ("g1-mu-001", "tipo_curva", 4, "valor_invalido"),
                                  ("g1-mu-001", "tipo_curva", 1.5, "valor_invalido"),
                                  ("g1-mu-001", "inexistente", 1.0, "parametro_sem_mapeamento"),
                                  ("g2-mu-099", "pickup_F50", 10.0, "mu_sem_vinculo_m2")]:
        with pytest.raises(ParameterBlocked) as info:
            env.coord.request_parameter(mu, name, value)
        assert info.value.code == code
    assert len(param_requests(env)) == 1                                # nada mais foi transmitido
    # Reconhecimento compatível.
    env.clock.advance(0.2)
    env.feed({"URI": "100/11", "idMU": 3, "parametro": "pickup_F51", "valor": 15.0, "reconhecimento": True})
    req = env.coord.params.requests[view["id"]]
    assert req.status == "reconhecido" and req.latency_ms == 200.0
    assert any("Não comprova aplicação persistente" in n for n in req.notes)
    # Alteração de parâmetro não produz comando M6 nem altera posição de chave.
    assert not env.commands_sent()
    assert all(s.position == "unknown" for s in env.coord.switchboard.switches.values())


def test_vi08_resposta_divergente_ausencia_e_retorno_tardio(env):
    divergent = env.coord.request_parameter("g1-mu-001", "dial_F51", 0.5)
    env.feed({"URI": "100/11", "idMU": 1, "parametro": "dial_F51", "valor": 0.7, "reconhecimento": True})
    assert env.coord.params.requests[divergent["id"]].status == "divergente"
    silent = env.coord.request_parameter("g1-mu-002", "pickup_F50", 20.0)
    env.clock.advance(1.05)
    env.coord.tick()
    req = env.coord.params.requests[silent["id"]]
    assert req.status == "nao_confirmado" and any("não cancela o datagrama" in n for n in req.notes)
    env.feed({"URI": "100/11", "idMU": 2, "parametro": "pickup_F50", "valor": 20.0, "reconhecimento": True})
    assert req.status == "nao_confirmado" and req.late is True          # retorno tardio fica rotulado
    assert len(param_requests(env)) == 2                                # zero reenvios automáticos
    again = env.coord.request_parameter("g1-mu-002", "pickup_F50", 21.0)   # par liberado após expirar
    assert again["status"] == "enviado"
    env.feed({"URI": "100/11", "idMU": 9, "parametro": "pickup_F50", "valor": 1.0, "reconhecimento": True})
    assert env.coord.outcomes["retorno_sem_solicitacao"] == 1


# ------------------------------------------------- M1 v0.2 (URI 99/1, idMU, seq)
HEITOR_V02 = {"URI": "99/1", "idMU": 1, "seq": 1234, "timestamp": 18274635, "rms_fase_a": 12.04,
              "rms_fase_b": 12.04, "rms_fase_c": 12.04, "pickup_ativo": False}


def test_vi02_m1_v02_identifica_mu_pelo_idmu_nas_duas_portas(env):
    """Formato combinado entre M1 e M2 (04/12/2026): idMU com a mesma numeração do M2."""
    env.coord.on_main(wire(HEITOR_V02), M1_ADDR)                       # porta principal 53003
    env.coord.on_m1(wire(dict(HEITOR_V02, idMU=2, seq=10)), ("192.168.0.12", 4210))   # porta 53001
    env.coord.process()
    inv = env.coord.inventory.mus
    assert sorted(inv) == ["g1-mu-001", "g1-mu-002"]
    mu = inv["g1-mu-001"]
    assert mu.asset_id == "g1-casa-001" and mu.channels["A"].last_v == 12.04
    meta = mu.meta()
    assert meta["perfil"] == "m1-heitor-rms-0.2" and meta["tempo_produtor_tipo"] == "contador_bruto"
    assert meta["flags"]["pickup_ativo"] is False and "campos_extras" not in meta["flags"]
    assert env.coord.reject_codes == {}


def test_vi02_m1_v02_idmu_fora_do_mapa_e_campos_invalidos(env):
    env.coord.on_main(wire(dict(HEITOR_V02, idMU=7)), M1_ADDR)
    env.coord.on_main(wire(dict(HEITOR_V02, idMU="1")), M1_ADDR)
    env.coord.on_main(wire(dict(HEITOR_V02, seq=-1)), M1_ADDR)
    env.coord.on_main(wire(dict(HEITOR_V02, rms_fase_a=-2.0)), M1_ADDR)
    env.coord.process()
    assert list(env.coord.inventory.mus) == ["m1-idmu-7"]               # descoberta com vínculo pendente
    assert env.coord.inventory.mus["m1-idmu-7"].asset_id is None
    codes = env.coord.reject_codes
    assert codes["campo_invalido"] == 2 and codes["rms_negativo"] == 1


def test_vi02_m1_v02_seq_so_para_diagnostico(env):
    for seq in (100, 101, 104, 103, 105, 3):                            # lacuna, atraso e reinício
        env.clock.advance(0.06)
        env.coord.on_main(wire(dict(HEITOR_V02, seq=seq, rms_fase_a=float(seq))), M1_ADDR)
        env.coord.process()
    mu = env.coord.inventory.mus["g1-mu-001"]
    flags = mu.meta()["flags"]
    assert flags["seq_lacunas"] == 2 and flags["seq_fora_de_ordem"] == 1 and flags["seq_reinicios"] == 1
    assert mu.accepted == 6                                              # nenhuma medição descartada pelo seq
