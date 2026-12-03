"""VI-07 — ciclo de vida CEP independente (M3-RI-07; apoia M3-RF-09/10 e M3-RQ-01/03).

Perfil CEP 0.4: partes numeradas, sem ACK/retransmissão, prazo de montagem de
1 s desde a primeira parte válida, manifesto SESSAO_CEP como marca de sequência.
"""
from __future__ import annotations

import copy

from conftest import ADDR, fixture_json

from backend.adapters.strict_json import wire
from simulators.cep_codec import (alarm_message, end_message, houses_grid, manifest_message, split_parts,
                                  start_message)

S = "c1a7e3b2-6d0f-4a8e-9b51-2f6c0d9e7a14"
P = "g1-m5"


def houses(n, first=1021):
    return houses_grid(n, first, -18.9206, -48.2786)


def send_full(env, alarm, num, hs, tipo="ALARME_CEP", session=S, parts=None, addr=ADDR):
    msg = alarm_message(session, alarm, num, hs, tipo=tipo, timestamp="2026-10-29T18:30:00Z")
    for part in (split_parts(msg) if parts is None else parts(split_parts(msg))):
        env.cep(part, addr=addr)
    return msg


def alarms(env, producer=P):
    return env.coord.cep_producers[producer].alarms


def ids_of(env, alarm, producer=P):
    return {c[0] for c in alarms(env, producer)[alarm].casas}


def test_passo1_atualizacao_substitui_o_conjunto_sem_acumular(env):
    hs = houses(50)
    send_full(env, 7, 41, hs)
    assert ids_of(env, 7) == {h["id"] for h in hs}
    send_full(env, 7, 42, hs[:-1] , tipo="ATUALIZACAO_CEP")            # retirada de uma casa
    assert ids_of(env, 7) == {h["id"] for h in hs[:-1]} and alarms(env)[7].removed_last == 1
    send_full(env, 7, 43, hs[:10] + houses(3, 5000), tipo="ATUALIZACAO_CEP")   # retira e acrescenta
    assert ids_of(env, 7) == {h["id"] for h in hs[:10]} | {5000, 5001, 5002}
    # Atualização completa cria a ocorrência cuja abertura foi perdida.
    send_full(env, 9, 44, houses(2, 7000), tipo="ATUALIZACAO_CEP")
    assert ids_of(env, 9) == {7000, 7001}
    kinds = [(h["alarme"], h["kind"]) for h in env.coord.cep_history.items]
    assert (9, "aberto") in kinds
    summary = env.coord.cep_producers[P].alarm_summary(alarms(env)[7])
    assert summary["n_casas"] == 13 and summary["versao"] == 43 and summary["estado"] == "ativo"


def test_passo2_repeticao_ordem_e_conflito_sem_ack_cep(env):
    hs = houses(20)
    send_full(env, 7, 45, hs)
    send_full(env, 7, 45, hs)                                          # repetição integral: não reaplica
    assert alarms(env)[7].updates == 1
    send_full(env, 7, 44, hs[:5], tipo="ATUALIZACAO_CEP")              # versão mais antiga: não regride
    assert alarms(env)[7].version == 45 and len(alarms(env)[7].casas) == 20
    # Mesma identidade com conteúdo conflitante (parte 1 diferente) é descartada.
    conflict = split_parts(alarm_message(S, 8, 50, houses(40, 3000), timestamp="2026-10-29T18:30:00Z"))
    other = copy.deepcopy(conflict[0])
    other["casas"][0]["lat"] = -18.93
    env.cep(conflict[0])
    env.cep(other)
    for part in conflict[1:]:
        env.cep(part)
    assert 8 not in alarms(env) and env.coord.reject_codes["cep_parte_conflitante"] == 1
    # Nenhuma transição do perfil CEP emite resposta UDP ao M5 (somente projeções M4 saem do M3).
    assert all(obj.get("type") == "supervisor_state" for _route, obj in env.sent)
    assert env.coord.rx["cep"]["duplicado"] >= 2


def test_passo3_fim_por_retomada_e_por_parada_e_casa_em_dois_alarmes(env):
    shared = houses(4, 1021)
    send_full(env, 7, 41, shared)
    send_full(env, 8, 42, shared[:2] + houses(2, 9000))                # mesma casa em outra ocorrência
    state = env.coord.cep_producers[P]
    assert state.house_links[1021] == 2
    env.cep(end_message(S, 7, 43, regra=2, timestamp="2026-10-29T18:42:10Z"))
    assert 7 not in alarms(env) and state.house_links[1021] == 1 and 1023 not in state.house_links
    send_full(env, 7, 42, shared, tipo="ATUALIZACAO_CEP")              # atualização antiga após o fim
    assert 7 not in alarms(env)
    env.cep(end_message(S, 8, 44, regra=0, timestamp="2026-10-29T18:42:10Z"))
    history = {(h["alarme"], h["kind"]): h["detalhe"] for h in env.coord.cep_history.items}
    assert "retomadas" in history[(7, "fim_retomada")]
    assert "não comprovado" in history[(8, "fim_parada")]              # parada não indica retomada elétrica
    assert alarms(env) == {}


def test_passo4_mil_casas_ordem_invertida_duplicatas_e_parte_ausente(env):
    hs = houses(1000)
    msg = alarm_message(S, 7, 41, hs, timestamp="2026-10-29T18:30:00Z")
    parts = split_parts(msg)
    assert len(parts) == 63 and max(len(wire(p)) for p in parts) <= 1200
    for part in reversed(parts[1:]):                                   # todas menos a parte 1, invertidas
        env.cep(part)
        env.cep(part)                                                  # duplicata idêntica
    assert 7 not in alarms(env)                                        # sem todas as partes: nada muda
    env.clock.advance(0.9)
    env.cep(parts[0])
    assert ids_of(env, 7) == {h["id"] for h in hs}                     # aplicada uma única vez
    assert alarms(env)[7].updates == 1 and alarms(env)[7].n_partes == 63
    assert env.coord.cep_stats["cep_parte_duplicada"] == 62


def test_passo7_expiracao_preserva_estado_e_rejeita_versao_tardia(env):
    """Perfil 0.4 (sem aplicação parcial): prazo de 1 s desde a primeira parte."""
    env.coord.cep_limits.accept_partial = False
    hs = houses(40)
    send_full(env, 7, 41, hs)
    newer = split_parts(alarm_message(S, 7, 42, hs[:20], tipo="ATUALIZACAO_CEP", timestamp="2026-10-29T18:30:00Z"))
    env.cep(newer[0])
    env.clock.advance(0.6)
    env.cep(newer[0])                                                  # duplicata não renova o prazo
    env.clock.advance(0.5)                                             # 1,1 s desde a primeira parte
    env.coord.tick()
    assert env.coord.cep_stats["montagens_expiradas"] == 1
    assert len(alarms(env)[7].casas) == 40 and alarms(env)[7].version == 41   # último estado completo preservado
    env.cep(newer[1])                                                  # parte tardia não reabre a versão
    assert env.coord.reject_codes["cep_parte_tardia"] == 1 and alarms(env)[7].version == 41
    send_full(env, 7, 43, hs[:20], tipo="ATUALIZACAO_CEP")             # nova versão completa substitui
    assert len(alarms(env)[7].casas) == 20
    assert any("Montagem incompleta" in d["texto"] and "descartada" in d["texto"] for d in env.coord.journal.items)


def test_passo5_entradas_invalidas_preservam_ultimo_estado(env):
    hs = houses(10)
    send_full(env, 7, 41, hs)
    base = split_parts(alarm_message(S, 7, 50, houses(40, 2000), tipo="ATUALIZACAO_CEP",
                                     timestamp="2026-10-29T18:30:00Z"))

    def mutated(change, part=0):
        value = copy.deepcopy(base[part])
        change(value)
        return value

    env.cep(mutated(lambda p: p["casas"][0].update(lat=123.0)))                    # coordenada inválida
    env.cep(mutated(lambda p: p["idsCasas"].__setitem__(0, 999999)))               # listas diferentes
    env.cep(mutated(lambda p: p["casas"].append(dict(p["casas"][0]))))             # ID repetido / tamanhos
    env.cep(mutated(lambda p: p.update(parte=5, totalPartes=3)))                   # índice fora do total
    env.cep(mutated(lambda p: p.pop("totalPartes")))                               # campos de parte incompletos
    env.cep(b'{"tipo":"ALARME_CEP","idSessao":')                                    # JSON truncado
    env.cep({"tipo": "OUTRO_CEP", "idSessao": S, "numMsg": 1, "timestamp": "x"})   # tipo desconhecido
    # Total de partes divergente entre partes da mesma versão: descarta a montagem.
    env.cep(base[0])
    env.cep(mutated(lambda p: p.update(totalPartes=p["totalPartes"] + 1), part=1))
    for part in base[2:]:
        env.cep(part)
    codes = env.coord.reject_codes
    assert codes["cep_coordenada_invalida"] == 1 and codes["cep_listas_divergentes"] >= 2
    assert codes["cep_partes_invalidas"] == 1 and codes["json_invalido"] == 1 and codes["cep_tipo_desconhecido"] == 1
    assert codes["cep_metadados_divergentes"] == 1
    assert ids_of(env, 7) == {h["id"] for h in hs} and alarms(env)[7].version == 41
    # Excesso de capacidade: mais casas que o limite do perfil (20.000 no 0.5) é rejeitado.
    send_full(env, 9, 60, houses(20001, 30000))
    assert 9 not in alarms(env) and codes["cep_casas_excedidas"] == 1
    ep = env.coord.rx["cep"]
    assert ep["rx"] == ep["rejeitado"] + ep["duplicado"] + ep["admitido"] + ep["descartado_antes"]


def test_passo6_reinicio_de_sessao_e_origens_independentes(env):
    env.cep(start_message(S, 1, "2026-10-29T18:30:00Z"))
    send_full(env, 7, 2, houses(5))
    env.cep(start_message(S, 1, "2026-10-29T18:30:00Z"))                # INICIO repetido da sessão ativa
    assert 7 in alarms(env)
    other_session = "sessao-nova-0002"
    env.cep(start_message(other_session, 1, "2026-10-29T19:00:00Z"))
    state = env.coord.cep_producers[P]
    assert state.session == other_session and alarms(env) == {}
    history = [h for h in env.coord.cep_history.items if h["kind"] == "sessao_substituida"]
    assert history and "não indica retomada elétrica" in history[0]["detalhe"]
    send_full(env, 7, 99, houses(5), session=S)                         # sessão aposentada não retorna
    assert alarms(env) == {} and state.session == other_session
    assert state.counters["sessao_aposentada"] >= 1


def test_passo6_duas_origens_configuradas_nao_se_misturam():
    import json
    from backend.application.coordinator import Coordinator
    from backend.settings import load_settings
    from conftest import FakeClock
    settings = load_settings(session_id="boot01")
    settings.network = copy.deepcopy(settings.network)
    settings.network["m5_cep_producers"] = [{"id": "m5-a", "hosts": ["10.0.0.5"]}, {"id": "m5-b", "hosts": ["10.0.0.6"]}]
    coord = Coordinator(settings, clock=FakeClock(), wall=lambda: 1.8e9)
    coord.start()
    msg = alarm_message(S, 7, 41, houses(3), timestamp="2026-10-29T18:30:00Z")
    coord.on_cep(wire(split_parts(msg)[0]), ("10.0.0.5", 4000))
    coord.on_cep(wire(split_parts(alarm_message("sessao-b", 7, 5, houses(2, 8000)))[0]), ("10.0.0.6", 4000))
    coord.on_cep(wire(split_parts(msg)[0]), ("10.0.0.9", 4000))          # origem não configurada
    coord.process()
    assert len(coord.cep_producers["m5-a"].alarms[7].casas) == 3
    assert len(coord.cep_producers["m5-b"].alarms[7].casas) == 2
    assert coord.reject_codes["cep_origem_nao_configurada"] == 1
    assert json.dumps(coord.flush())                                    # delta serializável


def test_passos_8_10_11_oraculo_de_manifesto_e_sequencia(env):
    """Porta para o PRODUTO o oráculo offline de `tools/verificar_integracao_final.py` (E-06)."""
    state = env.coord.cep_producers[P]
    t = "2026-10-30T21:10:00Z"

    def full(session, n, alarm, ids):
        before = (alarms(env).get(alarm).version if alarm in alarms(env) else None, state.session)
        send_full(env, alarm, n, [{"id": i, "lat": -18.92, "lon": -48.27} for i in ids], tipo="ATUALIZACAO_CEP",
                  session=session)
        cur = alarms(env).get(alarm)
        return state.session == session and cur is not None and cur.version == n and cur.casas is not None \
            and (before[0] != n or before[1] != session)

    def manifest(session, n, ids):
        env.cep(manifest_message(session, n, ids, t))
        return state.session == session and state.manifest_n == n

    def geometry(alarm):
        return None if alarms(env)[alarm].casas is None else [c[0] for c in alarms(env)[alarm].casas]

    assert full("A", 41, 7, [1021]) and state.session == "A"            # INICIO perdido recuperado por estado completo
    assert full("A", 42, 8, [1022]) and 8 in alarms(env)                # atualização periódica cria alarme perdido
    full("A", 121, 9, [1023])
    manifest("A", 120, [7, 8])
    assert geometry(9) == [1023]                                        # manifesto antigo não remove alarme mais novo
    manifest("A", 130, [8])
    assert 7 not in alarms(env) and 9 not in alarms(env)                # ausência recupera FIM perdido
    assert not full("A", 129, 7, [1021]) and 7 not in alarms(env)       # dado antigo não reabre ausente
    assert not manifest("A", 125, []) and 8 in alarms(env)              # manifesto antigo é ignorado
    manifest("A", 140, [8, 10])
    assert 10 in alarms(env) and geometry(10) is None                   # ID só no manifesto: sem geometria inventada
    assert env.coord.cep_houses(f"{P}:10")["pendente"] is True
    assert full("A", 141, 10, [1050]) and geometry(10) == [1050]        # estado posterior resolve a pendência
    env.cep(end_message("A", 8, 142, regra=2, timestamp=t))
    assert not full("A", 141, 8, [1022]) and 8 not in alarms(env)       # dado tardio não reverte o FIM
    snapshot_before = {k: v.casas for k, v in alarms(env).items()}
    env.clock.advance(26.0)
    env.coord.tick()
    assert state.sync_quality(env.clock()) == "degradada"               # silêncio degrada a qualidade...
    assert {k: v.casas for k, v in alarms(env).items()} == snapshot_before   # ...sem apagar alarmes
    assert any("Sincronização CEP degradada" in d["texto"] for d in env.coord.journal.items)
    manifest("A", 150, [])
    assert alarms(env) == {}                                            # lista vazia coerente encerra elegíveis
    assert state.sync_quality(env.clock()) == "sincronizada"
    causes = [h["kind"] for h in env.coord.cep_history.items if h["alarme"] == 10]
    assert causes[-1] == "fim_sincronizacao"
    assert full("B", 1, 11, [2000]) and state.session == "B" and "A" in state.retired
    assert not full("A", 999, 7, [1]) and state.session == "B"          # sessão aposentada conhecida não retorna


def test_passo8_alarme_adicional_sobreposto_e_fixtures_do_memorial(env):
    """Usa os exemplos serializados do memorial (examples_cep) como entrada real."""
    env.cep(fixture_json("examples_cep/inicio_sessao.json"))
    part = fixture_json("examples_cep/parte_exemplo.json")              # parte 1 de 4: sozinha não aplica
    env.cep(part)
    assert alarms(env) == {}
    for piece in split_parts(fixture_json("examples_cep/alarme_50_casas.json")):
        env.cep(piece)                                                  # a parte isolada era a parte 1 desta versão
    assert env.coord.cep_stats["cep_parte_duplicada"] == 1 and env.coord.rx["cep"]["rejeitado"] == 0
    assert len(alarms(env)[7].casas) == 50
    env.cep(fixture_json("examples_cep/alarme_adicional_2_casas.json"))  # sem campos de parte: parte única
    assert ids_of(env, 8) == {1021, 1022} and env.coord.cep_stats["sem_campos_de_parte"] == 1
    state = env.coord.cep_producers[P]
    assert state.house_links[1021] == 2                                  # casa vinculada a duas ocorrências
    env.cep(fixture_json("examples_cep/sessao_ativa.json"))             # manifesto 120 com [7, 8]
    assert set(alarms(env)) == {7, 8}
    env.cep(end_message(S, 8, 121, regra=2))
    assert set(alarms(env)) == {7} and state.house_links[1021] == 1      # vínculo remanescente preservado
    env.cep(fixture_json("examples_cep/sessao_100_ids.json"))           # 100 IDs de 10 dígitos em um datagrama
    assert env.coord.rx["cep"]["rejeitado"] == 0 and state.manifest_n == 2147483647
    page = env.coord.cep_houses(f"{P}:2147483647")
    assert page["pendente"] is True and 7 not in alarms(env)


def test_manifesto_admitido_depois_do_alarme_e_aplicado_depois(env):
    """Ordem de aplicação = ordem de admissão, mesmo com filas separadas para controle e versões."""
    msg = alarm_message(S, 7, 41, houses(40), timestamp="2026-10-29T18:30:00Z")
    for part in split_parts(msg):
        env.cep(part, process=False)
    env.clock.advance(0.001)
    env.cep(manifest_message(S, 42, [7]), process=False)
    env.coord.process()
    alarm = alarms(env)[7]
    assert alarm.casas is not None and len(alarm.casas) == 40 and alarm.version == 41
    assert env.coord.outcomes["cep_versao_antiga"] == 0


def test_detalhe_paginado_versionado_e_limites_de_bytes(env):
    hs = houses(1000)
    send_full(env, 7, 41, hs)
    send_full(env, 8, 42, hs[:3])
    page = env.coord.cep_houses(f"{P}:7", offset=990, limit=500)
    assert page["total"] == 1000 and len(page["casas"]) == 10 and page["versao"] == 41
    first = env.coord.cep_houses(f"{P}:7", 0, 100)
    assert first["multiplos"] == [[1021, 2], [1022, 2], [1023, 2]]       # casas também presentes no alarme 8
    assert env.coord.cep_houses("g1-m5:999") is None and env.coord.cep_houses("x:1") is None
    big = alarm_message(S, 9, 43, houses(40, 3000))
    big["parte"], big["totalPartes"] = 1, 1                             # 40 casas em um único datagrama > 1200 bytes
    env.cep(big)
    assert env.coord.reject_codes["tamanho_excedido"] == 1 and 9 not in alarms(env)
    assert len(wire(fixture_json("examples_cep/sessao_100_ids.json"))) <= 1400


def test_capacidade_de_alarmes_ativos_e_explicita(env):
    env.coord.cep_limits.active_alarms = 3
    for alarm in range(1, 6):
        send_full(env, alarm, 10 + alarm, houses(2, 100 * alarm))
    assert len(alarms(env)) == 3 and env.coord.outcomes["cep_capacidade_alarmes"] == 2
    assert "cep_capacidade" in env.coord.degradations
