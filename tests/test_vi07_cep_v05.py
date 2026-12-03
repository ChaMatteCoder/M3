"""VI-07 no perfil CEP 0.5 — alarmes de até 20.000 casas, montagem por inatividade e versões parciais.

Mudança de interface acordada com o M5 em 02/12/2026 (docs/INTEGRACAO_M5_CEP_v0_5.md):
- até 20.000 casas por alarme (~1.180 partes de 1.200 bytes);
- montagem encerra após 1 s sem parte nova ou 5 s no total;
- versão incompleta é aplicada PARCIALMENTE: casas recebidas entram; as da versão anterior que
  não vieram ficam "não confirmadas" e só saem com versão completa ou após 25 s sem confirmação.
"""
from __future__ import annotations

from conftest import ADDR

from simulators.cep_codec import alarm_message, houses_grid, manifest_message, split_parts

S = "sessao-v05"
P = "g1-m5"


def big(n, first=1):
    return houses_grid(n, first, -18.905, -48.30, cols=150, step=0.00009)


def parts_of(num, hs, alarm=1, tipo="ALARME_CEP"):
    return split_parts(alarm_message(S, alarm, num, hs, tipo=tipo, timestamp="2026-12-02T12:00:00Z"))


def state(env):
    return env.coord.cep_producers[P]


def alarm(env, alarm_id=1):
    return state(env).alarms.get(alarm_id)


def send(env, parts, skip=()):
    for i, part in enumerate(parts):
        if i not in skip:
            env.cep(part, process=False)
    env.coord.process(100000)


def test_perfil_05_carregado_com_limites_do_m5(env):
    lim = env.coord.cep_limits
    assert lim.houses_per_alarm == 20000 and lim.parts_per_message >= 1300
    assert lim.logical_message_bytes >= 1_600_000 and lim.accept_partial is True
    assert lim.assembly_timeout_seconds == 1 and lim.assembly_max_seconds == 5
    assert env.settings.network["m5_cep_bind"]["host"] == "0.0.0.0"     # recebe broadcast


def test_alarme_de_20000_casas_completo(env):
    hs = big(20000)
    parts = parts_of(10, hs)
    assert 1100 <= len(parts) <= 1300
    send(env, parts)
    a = alarm(env)
    assert a is not None and len(a.casas) == 20000 and not a.partial and a.parts_received == len(parts)
    page = env.coord.cep_houses(f"{P}:1", 19500, 5000)
    assert page["total"] == 20000 and len(page["casas"]) == 500 and page["parcial"] is False
    assert all(c[3] == 0 for c in page["casas"])


def test_primeira_versao_incompleta_aparece_parcial_apos_1s_de_inatividade(env):
    hs = big(18533)
    parts = parts_of(10, hs)
    lost = {5, 400, 900}
    send(env, parts, skip=lost)
    assert alarm(env) is None                                          # ainda dentro do prazo
    env.clock.advance(1.05)
    env.coord.tick()
    env.coord.process()
    a = alarm(env)
    assert a is not None and a.partial and a.parts_received == len(parts) - 3
    missing = sum(len(parts[i]["casas"]) for i in lost)
    assert len(a.casas) == 18533 - missing and len(a.unconfirmed) == 0
    summary = state(env).alarm_summary(a)
    assert summary["estado"] == "incompleto" and summary["partes_recebidas"] == len(parts) - 3
    assert "cep_partes_perdidas" in env.coord.degradations
    assert any("Montagem incompleta" in d["texto"] and "parcialmente" in d["texto"] for d in env.coord.journal.items)
    # A próxima versão completa (estado periódico) corrige o conjunto.
    send(env, parts_of(11, hs, tipo="ATUALIZACAO_CEP"))
    a = alarm(env)
    assert len(a.casas) == 18533 and not a.partial and not a.unconfirmed


def test_parcial_nao_remove_casas_da_versao_anterior(env):
    hs = big(10000)
    send(env, parts_of(10, hs))                                        # versão completa: 10.000 casas
    grown = big(15000)                                                 # área cresce para 15.000
    parts = parts_of(11, grown, tipo="ATUALIZACAO_CEP")
    lost = {0, 1, 2}
    send(env, parts, skip=lost)
    env.clock.advance(1.05)
    env.coord.tick()
    env.coord.process()
    a = alarm(env)
    lost_ids = {c["id"] for i in lost for c in parts[i]["casas"]}
    # As casas das partes perdidas existiam na versão 10: continuam, marcadas como não confirmadas.
    assert set(a.unconfirmed) == lost_ids and len(a.casas) == 15000 and a.version == 11
    flagged = set()
    for offset in range(0, 15000, 5000):
        page = env.coord.cep_houses(f"{P}:1", offset, 5000)
        flagged |= {c[0] for c in page["casas"] if c[3] == 1}
    assert flagged == lost_ids and page["parcial"] is True


def test_retomada_parcial_so_remove_com_versao_completa_ou_retencao(env):
    hs = big(5000)
    send(env, parts_of(10, hs))
    shrunk = hs[:3000]                                                 # 2.000 casas retomaram
    parts = parts_of(11, shrunk, tipo="ATUALIZACAO_CEP")
    send(env, parts, skip={0})                                         # uma parte se perde
    env.clock.advance(1.05)
    env.coord.tick()
    env.coord.process()
    a = alarm(env)
    assert len(a.casas) == 5000 and len(a.unconfirmed) == 2000 + len(parts[0]["casas"])
    # Outra versão parcial 30 s depois: quem está sem confirmação há mais de 25 s sai.
    env.clock.advance(30)
    parts = parts_of(12, shrunk, tipo="ATUALIZACAO_CEP")
    send(env, parts, skip={1})
    env.clock.advance(1.05)
    env.coord.tick()
    env.coord.process()
    a = alarm(env)
    assert len(a.unconfirmed) == len(parts[1]["casas"])                 # só as da parte perdida agora
    assert len(a.casas) == 3000
    send(env, parts_of(13, shrunk, tipo="ATUALIZACAO_CEP"))
    assert len(alarm(env).casas) == 3000 and not alarm(env).unconfirmed


def test_parte_lenta_mantem_montagem_viva_ate_5s(env):
    hs = big(1000)
    parts = parts_of(10, hs)                                           # 63 partes
    for i, part in enumerate(parts[:-1]):
        env.cep(part, process=False)
        if i % 10 == 9:
            env.clock.advance(0.8)                                     # nunca 1 s sem parte nova
            env.coord.tick()
    env.coord.process()
    assert alarm(env) is None                                          # 4,8 s: ainda montando
    env.clock.advance(0.3)                                             # passa de 5 s desde a 1ª parte
    env.coord.tick()
    env.coord.process()
    assert alarm(env).partial and alarm(env).parts_received == 62


def test_versao_mais_nova_encerra_montagem_antiga(env):
    hs = big(3000)
    old = parts_of(10, hs)
    send(env, old[: len(old) // 2])
    send(env, parts_of(11, hs, tipo="ATUALIZACAO_CEP"))
    env.coord.tick()
    a = alarm(env)
    assert a.version == 11 and not a.partial and len(a.casas) == 3000
    assert env.coord.cep_stats["montagens_superadas"] == 1
    assert state(env).counters["parciais_aplicadas"] == 1                # a versão 10 entrou parcial antes da 11
    send(env, old[len(old) // 2:])                                     # resto da versão antiga: tardio
    assert alarm(env).version == 11 and env.coord.reject_codes["cep_parte_tardia"] >= 1


def test_teto_global_de_vinculos_casa_alarme(env):
    env.coord.cep_limits.max_house_links = 25000
    send(env, parts_of(10, big(20000), alarm=1))
    send(env, parts_of(11, big(10000, first=50000), alarm=2))
    assert alarm(env, 1) is not None and alarm(env, 2) is None
    assert state(env).counters["capacidade_casas"] == 1


def test_teto_de_bytes_em_montagem(env):
    env.coord.cep_limits.assembly_budget_bytes = 50_000
    first = parts_of(10, big(2000), alarm=1)
    second = parts_of(11, big(2000, first=9000), alarm=2)
    for part in first[:30]:
        env.cep(part, process=False)                                   # ~33 KB em montagem
    for part in second[:30]:
        env.cep(part, process=False)
    env.coord.process()
    assert env.coord.reject_codes["cep_capacidade_montagens"] >= 1
    assert env.coord.assembler.open_bytes <= 50_000


def test_regra_2_cod_2_atualizacao_por_retomada(env):
    hs = big(100)
    send(env, parts_of(10, hs))
    msg = alarm_message(S, 1, 11, hs[:60], tipo="ATUALIZACAO_CEP", regra=2, cod_evento=2, timestamp="2026-12-02T12:00:05Z")
    send(env, split_parts(msg))
    a = alarm(env)
    assert a is not None and len(a.casas) == 60 and a.regra == 2 and a.cod_evento == 2
    env.cep(manifest_message(S, 12, [1]))
    assert alarm(env) is not None                                      # ATUALIZACAO com regra 2 não encerra
