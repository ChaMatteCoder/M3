"""VD-01 a VD-06 — os seis itens do escopo (nível de domínio, oráculo sintético)."""
from __future__ import annotations

from conftest import command_ack, envelope, measurement, switch_state

from backend.domain.catalog import CatalogError, load_catalog


def mu_of(env, mu_id):
    return env.coord.inventory.mus[mu_id]


def last(env, mu_id, channel):
    return mu_of(env, mu_id).channels[channel].last_v


# ------------------------------------------------------------------ VD-01
def test_vd01_tres_mus_com_graficos_proprios(env):
    """M3-RF-01/02: inventário e uma série por MU/canal, com valores do oráculo."""
    env.feed(measurement("g1-mu-001", 1, a=10.0))
    env.feed(measurement("g1-mu-002", 1, a=20.0, b=20.5))
    env.feed(measurement("g1-mu-003", 1, a=30.0, b=30.5, c=31.0))
    inv = env.coord.inventory
    assert sorted(inv.mus) == ["g1-mu-001", "g1-mu-002", "g1-mu-003"]
    assert (last(env, "g1-mu-001", "A"), last(env, "g1-mu-002", "A"), last(env, "g1-mu-003", "A")) == (10.0, 20.0, 30.0)
    # Fase ausente permanece ausente: nenhum zero sintético.
    assert sorted(mu_of(env, "g1-mu-001").channels) == ["A"]
    assert sorted(mu_of(env, "g1-mu-002").channels) == ["A", "B"]
    # Repetir mensagens da mesma MU atualiza o gráfico existente, sem duplicar identidade.
    env.clock.advance(0.1)
    env.feed(measurement("g1-mu-001", 2, a=12.5))
    assert len(inv.mus) == 3 and last(env, "g1-mu-001", "A") == 12.5
    delta = env.coord.flush()
    meta = {m["id"]: m for m in delta["mus"]}
    assert meta["g1-mu-001"]["unidade"] == "A" and meta["g1-mu-001"]["grandeza"] == "current_rms"
    assert meta["g1-mu-001"]["ref_tempo"] == "recepcao_m3"
    assert meta["g1-mu-001"]["ch"]["A"]["v"] == [10.0, 12.5]
    assert meta["g1-mu-003"]["ch"]["C"]["v"] == [31.0]


def test_vd01_zero_e_medicao_valida_e_falhas_nao_criam_ponto(env):
    env.feed(measurement("g1-mu-001", 1, a=0.0))
    assert last(env, "g1-mu-001", "A") == 0.0           # zero é medição válida, não ausência
    bad = measurement("g1-mu-001", 2, a=5.0)
    bad["data"]["samples"][0]["value"] = -1
    env.feed(bad)
    bad_unit = measurement("g1-mu-001", 3, a=5.0)
    bad_unit["data"]["samples"][0]["unit"] = "mA"
    env.feed(bad_unit)
    assert last(env, "g1-mu-001", "A") == 0.0           # último valor válido preservado
    assert env.coord.reject_codes["rms_negativo"] == 1 and env.coord.reject_codes["unidade_incompativel"] == 1


# ------------------------------------------------------------------ VD-02
def test_vd02_nova_mu_incorporada_automaticamente_uma_unica_vez(env):
    """M3-RF-03/04: descoberta pela primeira mensagem válida, sem cadastro e sem reinício."""
    env.feed(measurement("g1-mu-001", 1, a=10.0))
    env.feed(measurement("g1-mu-002", 1, a=20.0))
    env.coord.flush()
    invalid = measurement("g2-mu-099", 1, a=7.0)
    del invalid["data"]["mu_id"]
    env.feed(invalid)                                    # mensagem inválida não cria MU nem painel
    assert "g2-mu-099" not in env.coord.inventory.mus
    for seq in (1, 2, 3, 4):                             # rajada quase simultânea da nova MU
        env.feed(measurement("g2-mu-099", seq, a=7.0 + seq), process=False)
    env.coord.process()
    inv = env.coord.inventory
    assert sorted(inv.mus) == ["g1-mu-001", "g1-mu-002", "g2-mu-099"]
    new = inv.mus["g2-mu-099"]
    assert new.accepted == 4 and new.asset_id is None     # vínculo pendente: posição não é inventada
    delta = env.coord.flush()
    entry = next(m for m in delta["mus"] if m["id"] == "g2-mu-099")
    # Quatro amostras na mesma janela de 50 ms: projeção declarada mínimo/máximo/último, com contagem.
    assert entry["ativo"] is None and entry["ch"]["A"]["v"] == [8.0, 11.0]
    assert entry["amostras"]["A"] == 4 and entry["agregadas"]["A"] == 1 and entry["ultimo"]["A"][1] == 11.0
    assert any("MU descoberta: g2-mu-099" in d["texto"] and "vínculo pendente" in d["texto"] for d in delta["diario"])


def test_vd02_reinicio_do_emissor_nao_cria_outra_mu(env):
    env.feed(measurement("g1-mu-001", 10, a=10.0))
    env.clock.advance(0.1)
    env.feed(measurement("g1-mu-001", 1, session="boot02", a=11.0))   # nova sessão, sequência reiniciada
    mu = mu_of(env, "g1-mu-001")
    assert len(env.coord.inventory.mus) == 1 and mu.sessions == 2 and mu.session_id == "boot02"
    assert last(env, "g1-mu-001", "A") == 11.0
    env.feed(measurement("g1-mu-001", 11, session="boot01", a=99.0))  # atrasada da sessão anterior
    assert last(env, "g1-mu-001", "A") == 11.0 and mu.late == 1


def test_vd02_capacidade_de_mus_e_explicita(env):
    env.coord.inventory.max_mus = 2
    for i in (1, 2, 3):
        env.feed(measurement(f"g9-mu-{i:03d}", 1, a=1.0))
    assert len(env.coord.inventory.mus) == 2
    assert "capacidade_mus" in env.coord.degradations and env.coord.state == "DEGRADADO"


# ------------------------------------------------------------------ VD-03
def test_vd03_unifilar_recebe_ultimo_valor_do_ativo_vinculado(env):
    """M3-RF-05/06: valores posicionados pelo vínculo do catálogo, mesma fonte dos gráficos."""
    snap = env.coord.snapshot()
    assert {n["id"] for n in snap["catalogo"]["nodes"]} >= {"bus-001", "g1-q-001", "g1-casa-001"}
    env.feed(measurement("g1-mu-001", 1, a=10.0))
    env.feed(measurement("g1-mu-002", 1, a=20.0))
    env.feed(measurement("g1-mu-003", 1, a=30.0))
    env.feed(measurement("g2-mu-099", 1, a=44.0))        # MU sem vínculo
    by_asset = {m.asset_id: m for m in env.coord.inventory.mus.values()}
    assert by_asset["g1-casa-001"].channels["A"].last_v == 10.0
    assert by_asset["g1-casa-002"].channels["A"].last_v == 20.0
    assert by_asset["g1-casa-003"].channels["A"].last_v == 30.0
    assert None in by_asset and by_asset[None].mu_id == "g2-mu-099"
    # Mensagem fora de ordem não faz o valor regredir.
    env.feed(measurement("g1-mu-001", 3, a=13.0))
    env.feed(measurement("g1-mu-001", 2, a=12.0))
    assert last(env, "g1-mu-001", "A") == 13.0 and mu_of(env, "g1-mu-001").late == 1
    # Silêncio: mantém o último valor com qualidade desatualizada, sem zero fictício.
    env.clock.advance(2.5)
    env.coord.tick()
    assert mu_of(env, "g1-mu-001").quality == "desatualizada" and last(env, "g1-mu-001", "A") == 13.0
    env.feed(measurement("g1-mu-001", 4, a=14.0))
    assert mu_of(env, "g1-mu-001").quality == "atual"


def test_vi01_erros_de_catalogo_sao_erros_de_configuracao(env):
    """M3-RI-01: vínculo duplicado, ausente e inválido."""
    import copy
    import pytest
    raw = env.settings.catalog_raw
    routes = env.settings.routes
    assert load_catalog(raw, routes).mu_asset["g1-mu-002"] == "g1-casa-002"

    def broken(change):
        value = copy.deepcopy(raw)
        change(value)
        with pytest.raises(CatalogError) as info:
            load_catalog(value, routes)
        return " | ".join(info.value.problems)

    assert "ID duplicado" in broken(lambda c: c["mus"].append(dict(c["mus"][0])))
    assert "ativo inexistente" in broken(lambda c: c["mus"][0].update(asset_id="nao-existe"))
    assert "vínculo ambíguo" in broken(lambda c: c["mus"][1].update(asset_id="g1-casa-001"))
    assert "rota não configurada" in broken(lambda c: c["switches"][0].update(route="m9"))
    assert "nó inexistente" in broken(lambda c: c["edges"].append({"from": "bus-001", "to": "x"}))
    assert "posição inválida" in broken(lambda c: c["assets"][0]["position"].update(lat=120))


# ------------------------------------------------------------------ VD-04
def test_vd04_estado_das_chaves_distingue_desconhecido_atual_e_desatualizado(env):
    """M3-RF-07: posição informada pelo M6; silêncio não significa aberta nem fechada."""
    sb = env.coord.switchboard
    assert sb.switches["g1-q-001"].position == "unknown" and sb.switches["g1-q-001"].quality == "desconhecido"
    env.feed(switch_state("g1-q-001", "open", 1))
    env.feed(switch_state("g1-q-002", "closed", 2))
    env.feed(switch_state("g1-q-001", "closed", 3))
    env.feed(switch_state("g1-q-001", "open", 4))
    assert (sb.switches["g1-q-001"].position, sb.switches["g1-q-002"].position) == ("open", "closed")
    assert sb.switches["g1-q-001"].feedback == "simulated" and sb.switches["g1-q-003"].position == "unknown"
    env.clock.advance(2.5)
    env.coord.tick()
    assert sb.switches["g1-q-001"].quality == "desatualizado" and sb.switches["g1-q-001"].position == "open"
    # Alteração externa (ex.: M2) aparece ao receber o novo estado do M6, sem comando manual.
    env.feed(switch_state("g1-q-001", "closed", 5))
    assert sb.switches["g1-q-001"].position == "closed" and sb.switches["g1-q-001"].quality == "atual"
    assert not env.commands_sent()


def test_vd04_origem_sem_vinculo_e_estado_atrasado_nao_substituem(env):
    sb = env.coord.switchboard
    env.feed(switch_state("g1-q-001", "closed", 5))
    env.feed(switch_state("g1-q-001", "open", 4))                       # sequência antiga
    env.feed(switch_state("g1-q-001", "open", 6, node="outro-m6"))      # origem não vinculada
    env.feed(switch_state("g9-q-777", "open", 7))                       # chave fora do catálogo
    assert sb.switches["g1-q-001"].position == "closed"
    out = env.coord.outcomes
    assert out["estado_tardio"] == 1 and out["origem_sem_vinculo"] == 1 and out["chave_sem_vinculo"] == 1


def test_vd04_trip_nao_e_posicao(env):
    """M3-RI-03: aviso de trip é distinto do estado reportado pelo M6."""
    env.feed(envelope("protection", 2, "g1-m2", 1, {"mu_id": "g1-mu-001", "protection_id": "f50-g1-mu-001",
                                                     "function": 50, "state": "trip",
                                                     "observed_at": "2026-11-16T21:00:01Z"}))
    assert env.coord.protection.state_of_mu("g1-mu-001") == "trip"
    assert env.coord.switchboard.switches["g1-q-001"].position == "unknown"


# ------------------------------------------------------------------ VD-05
def test_vd05_pacote_de_comando_corresponde_a_chave_e_acao(env):
    """M3-RF-08: destino, ID e ação conferidos no consumidor; uma transmissão por solicitação."""
    env.feed(switch_state("g1-q-001", "closed", 1))
    env.feed(switch_state("g1-q-002", "open", 2))
    first = env.coord.request_command("g1-q-001", "open")
    second = env.coord.request_command("g1-q-002", "close")
    packets = [(route, obj) for route, obj in env.sent if obj.get("type") == "command"]
    assert [r for r, _ in packets] == ["m6_local", "m6_local"]
    assert packets[0][1]["data"] == {"command_id": first["id"], "switch_id": "g1-q-001", "action": "open"}
    assert packets[1][1]["data"] == {"command_id": second["id"], "switch_id": "g1-q-002", "action": "close"}
    assert packets[0][1]["source"] == {"module": 3, "node_id": "g1-m3", "session_id": "boot01"}
    assert first["status"] == "sent" and first["id"] != second["id"]
    # Enviado não é confirmado: a posição mostrada continua sendo a informada pelo M6.
    assert env.coord.switchboard.switches["g1-q-001"].position == "closed"


def test_vd05_clique_repetido_e_bloqueios_nao_transmitem(env):
    import pytest
    from backend.domain.switching import CommandBlocked
    env.coord.request_command("g1-q-001", "open")
    for switch, action, code in [("g1-q-001", "close", "comando_pendente"), ("g1-q-001", "toggle", "acao_desconhecida"),
                                 ("g9-q-777", "open", "chave_sem_vinculo")]:
        with pytest.raises(CommandBlocked) as info:
            env.coord.request_command(switch, action)
        assert info.value.code == code
    env.coord.switchboard.switches["g1-q-003"].route = None
    with pytest.raises(CommandBlocked) as info:
        env.coord.request_command("g1-q-003", "open")
    assert info.value.code == "destino_nao_configurado"
    assert len(env.commands_sent()) == 1 and len(env.coord.switchboard.blocked) == 4


def test_vd05_sucesso_exige_estado_correlacionado_compativel(env):
    cmd = env.coord.request_command("g1-q-001", "open")
    env.clock.advance(0.05)
    env.feed(command_ack(cmd["id"], "g1-q-001", "accepted", 1))
    record = env.coord.switchboard.commands[cmd["id"]]
    assert record.status == "accepted"                      # aceite sozinho não prova posição
    env.clock.advance(0.2)
    env.feed(switch_state("g1-q-001", "open", 2, command_id=cmd["id"]))
    assert record.status == "state_observed" and record.observed_position == "open"
    assert record.ack_latency_ms == 50.0 and record.state_latency_ms == 250.0
    assert any("simulated" in note for note in record.notes)  # feedback simulado permanece identificado
    assert env.coord.switchboard.switches["g1-q-001"].pending_command_id is None


def test_vd05_rejeicao_perda_de_retorno_e_estado_divergente(env):
    sb = env.coord.switchboard
    rejected = env.coord.request_command("g1-q-001", "open")
    env.feed(command_ack(rejected["id"], "g1-q-001", "rejected", 1, reason="intertravamento ativo"))
    assert sb.commands[rejected["id"]].status == "rejected" and sb.commands[rejected["id"]].reason == "intertravamento ativo"

    lost = env.coord.request_command("g1-q-002", "close")
    env.clock.advance(1.05)
    env.coord.tick()
    assert sb.commands[lost["id"]].status == "unconfirmed"   # 1 s sem aceite: incerteza, não sucesso
    assert sb.switches["g1-q-002"].pending_command_id == lost["id"]
    env.clock.advance(1.0)
    env.coord.tick()
    assert sb.switches["g1-q-002"].pending_command_id is None
    assert len(env.commands_sent()) == 2                     # zero retransmissões automáticas

    divergent = env.coord.request_command("g1-q-003", "open")
    env.feed(command_ack(divergent["id"], "g1-q-003", "accepted", 2))
    env.feed(switch_state("g1-q-003", "closed", 3, command_id=divergent["id"]))
    record = sb.commands[divergent["id"]]
    assert record.status == "unconfirmed" and "divergente" in record.reason
    assert sb.switches["g1-q-003"].position == "closed"      # mostra o estado informado, não o solicitado


def test_vi05_retornos_tardios_e_fora_de_ordem(env):
    """M3-RI-05: andamento do comando separado do último estado válido da chave."""
    sb = env.coord.switchboard
    cmd = env.coord.request_command("g1-q-001", "open")
    # Estado correlacionado chega ANTES do aceite.
    env.feed(switch_state("g1-q-001", "open", 1, command_id=cmd["id"]))
    record = sb.commands[cmd["id"]]
    assert record.status == "state_observed"
    env.feed(command_ack(cmd["id"], "g1-q-001", "accepted", 2))
    assert record.status == "state_observed" and record.ack_status == "accepted"

    late = env.coord.request_command("g1-q-002", "close")
    env.feed(command_ack(late["id"], "g1-q-002", "accepted", 3))
    env.clock.advance(2.1)
    env.coord.tick()
    rec2 = sb.commands[late["id"]]
    assert rec2.status == "unconfirmed" and "sem estado correlacionado" in rec2.reason
    # Estado não correlacionado é exibido, mas não confirma a causalidade.
    env.feed(switch_state("g1-q-002", "closed", 4))
    assert sb.switches["g1-q-002"].position == "closed" and rec2.status == "unconfirmed"
    # Retorno compatível tardio é conciliado e rotulado como tardio.
    env.feed(switch_state("g1-q-002", "closed", 5, command_id=late["id"]))
    assert rec2.status == "state_observed" and rec2.late is True
    # Aceite de comando desconhecido é diagnosticado e ignorado.
    env.feed(command_ack("g1-m3-boot01-cmd999", "g1-q-001", "accepted", 6))
    assert env.coord.outcomes["ack_sem_comando"] == 1


def test_vi05_posicao_compativel_sem_correlacao_declara_causalidade_nao_comprovada(env):
    sb = env.coord.switchboard
    cmd = env.coord.request_command("g1-q-001", "open")
    env.clock.advance(0.3)
    env.feed(switch_state("g1-q-001", "open", 1))            # M6 sem correlação no retorno
    env.clock.advance(2.0)
    env.coord.tick()
    record = sb.commands[cmd["id"]]
    assert record.status == "unconfirmed"
    assert any("causalidade com o comando não comprovada" in n for n in record.notes)
    assert any("não é cancelado" in n for n in record.notes)


# ------------------------------------------------------------------ VD-06
def geo_event(event_id, assets, seq, code=101):
    return envelope("geographic_event", 5, "g1-m5", seq,
                    {"event_id": event_id, "event_code": code, "occurred_at": "2026-11-16T21:00:02Z",
                     "affected_asset_ids": assets})


def test_vd06_evento_destaca_todos_os_ativos_localizaveis(env):
    """M3-RF-09/10 (contrato canônico): três casas do alarme, pendência para ID sem posição."""
    env.feed(geo_event("alarm-001", ["g1-casa-001", "g1-casa-002", "g1-casa-003"], 1))
    events = env.coord.geo.events
    first = events["g1-m5:alarm-001"]
    assert [a["id"] for a in first["localizados"]] == ["g1-casa-001", "g1-casa-002", "g1-casa-003"]
    assert first["tipo"] == "alarme_regional_demonstracao" and first["pendentes"] == []
    # Outro evento do mesmo tipo tem identidade própria; repetição é identificada.
    env.feed(geo_event("alarm-002", ["g1-casa-002"], 2))
    env.feed(geo_event("alarm-001", ["g1-casa-001", "g1-casa-002", "g1-casa-003"], 3))
    assert len(events) == 2 and first["repeticoes"] == 1
    # ID sem posição: localização pendente, sem coordenada fictícia e sem perder o ID.
    env.feed(geo_event("alarm-003", ["g1-casa-001", "casa-sem-posicao"], 4))
    third = events["g1-m5:alarm-003"]
    assert third["pendentes"] == ["casa-sem-posicao"] and len(third["localizados"]) == 1
    # Mesmo ID com conteúdo divergente é conflito, não atualização silenciosa.
    env.feed(geo_event("alarm-002", ["g1-casa-003"], 5))
    assert events["g1-m5:alarm-002"]["ativos"] == ["g1-casa-002"] and env.coord.geo.conflicts == 1
