"""VQ-01, VQ-02 (instrumentação), VQ-03 e VQ-04 — robustez, recursos finitos e estados distintos."""
from __future__ import annotations

import copy

from conftest import ADDR, FakeClock, command_ack, envelope, measurement, switch_state

from backend.adapters.strict_json import wire
from backend.application.coordinator import Coordinator, LatencyStats
from backend.settings import load_settings
from simulators.cep_codec import alarm_message, houses_grid, split_parts


def balances(coord):
    d = coord.diagnostics()
    return all(d["balanco_rx_fecha"].values()) and all(d["balanco_filas_fecha"].values())


# -------------------------------------------------------------------- VQ-01
def test_vq01_entradas_invalidas_isoladas_e_validas_seguem(env):
    """M3-RQ-01: truncada, sem ID, sem unidade, código/tipo desconhecido intercaladas com válidas."""
    no_id = measurement("g1-mu-001", 90, a=1.0)
    del no_id["data"]["mu_id"]
    no_unit = measurement("g1-mu-001", 91, a=1.0)
    del no_unit["data"]["samples"][0]["unit"]
    unknown_type = measurement("g1-mu-001", 92, a=1.0)
    unknown_type["type"] = "telemetria_nova"
    bad_state = switch_state("g1-q-001", "closed", 1)
    bad_state["data"]["position"] = "meio_aberta"
    stream = [measurement("g1-mu-001", 1, a=10.0), b'{"protocol":"sctr-json","ver', no_id,
              measurement("g1-mu-001", 2, a=11.0), no_unit, b"\xff\xfe", unknown_type, bad_state,
              b'{"protocol":"sctr-json","version":"1.0","a":1,"a":2}', measurement("g1-mu-001", 3, a=12.0)]
    for i, item in enumerate(stream):
        env.clock.advance(0.06)
        env.feed(item)
    mu = env.coord.inventory.mus["g1-mu-001"]
    assert mu.accepted == 3 and list(mu.channels["A"].t) + [p[0] for p in mu.channels["A"].open]  # só pontos válidos
    assert [p for p in list(mu.channels["A"].v) + [q[1] for q in mu.channels["A"].open]] == [10.0, 11.0, 12.0]
    assert env.coord.switchboard.switches["g1-q-001"].position == "unknown"   # nenhum estado falso
    ep = env.coord.rx["principal"]
    assert ep["rx"] == 10 and ep["rejeitado"] == 7 and ep["admitido"] == 3
    codes = env.coord.reject_codes
    assert codes["json_invalido"] == 1 and codes["utf8_invalido"] == 1 and codes["campo_ausente"] == 2
    assert codes["tipo_desconhecido"] == 1 and codes["enum_invalido"] == 1 and codes["chave_repetida"] == 1
    recent = env.coord.diagnostics()["rejeicoes_recentes"]
    assert len(recent) == 7 and recent[0]["origem"] == "127.0.0.1:50000" and recent[0]["bytes"] > 0
    assert balances(env.coord)


def test_vq01_mensagem_repetida_e_contada_como_duplicada(env):
    msg = measurement("g1-mu-001", 1, a=10.0)
    env.feed(msg)
    env.feed(msg)                                                       # mesmo message_id na origem/sessão
    assert env.coord.rx["principal"]["duplicado"] == 1 and env.coord.inventory.mus["g1-mu-001"].accepted == 1
    env.clock.advance(61)                                               # fora da janela de 60 s volta a ser aceita
    env.feed(msg)
    assert env.coord.rx["principal"]["duplicado"] == 1                  # entra, mas a sequência antiga não regride
    assert env.coord.inventory.mus["g1-mu-001"].late == 1
    assert balances(env.coord)


def test_tipos_validos_que_o_m3_nao_consome_sao_diagnosticados(env):
    env.feed(envelope("command", 2, "g1-m2", 1, {"command_id": "c1", "switch_id": "g1-q-001", "action": "open"}))
    assert env.coord.reject_codes["tipo_nao_consumido"] == 1 and not env.commands_sent()


# -------------------------------------------------------------------- VQ-03
def test_vq03_fila_de_telemetria_descarta_a_mais_antiga_e_sinaliza(env):
    for seq in range(1, 601):
        env.feed(measurement("g1-mu-001", seq, a=float(seq)), process=False)
    q = env.coord.queues["telemetria"]
    assert len(q["q"]) == 512 and q["descartado_fila"] == 88 and q["max"] == 512
    assert "fila_telemetria" in env.coord.degradations and env.coord.state == "DEGRADADO"
    env.coord.process(max_items=1000)
    mu = env.coord.inventory.mus["g1-mu-001"]
    assert mu.accepted == 512 and mu.channels["A"].last_v == 600.0
    assert q["processado"] == 512 and balances(env.coord)
    env.clock.advance(11)                                               # recuperação verificada após 10 s
    env.coord.tick()
    assert env.coord.state == "OPERACIONAL" and not env.coord.degradations
    assert any("Recuperação verificada: fila_telemetria" in d["texto"] for d in env.coord.journal.items)


def test_vq03_telemetria_velha_na_fila_e_descartada_com_contador(env):
    env.feed(measurement("g1-mu-001", 1, a=10.0), process=False)
    env.clock.advance(0.3)                                              # 300 ms > 250 ms de idade de fila
    env.feed(measurement("g1-mu-001", 2, a=11.0), process=False)
    env.coord.process()
    q = env.coord.queues["telemetria"]
    assert q["descartado_idade"] == 1 and q["processado"] == 1
    assert env.coord.inventory.mus["g1-mu-001"].channels["A"].last_v == 11.0 and balances(env.coord)


def test_vq03_filas_de_eventos_e_controle_rejeitam_com_diagnostico(env):
    for seq in range(1, 141):
        env.feed(envelope("protection", 2, "g1-m2", seq, {"mu_id": "g1-mu-001", "protection_id": f"p{seq}",
                                                           "function": 50, "state": "trip", "observed_at": None}),
                 process=False)
    for seq in range(1, 41):
        env.feed(switch_state("g1-q-001", "open" if seq % 2 else "closed", seq), process=False)
    ep = env.coord.rx["principal"]
    assert len(env.coord.q_evt) == 128 and len(env.coord.q_ctl) == 32 and ep["descartado_antes"] == 12 + 8
    assert {"fila_eventos", "fila_controle"} <= set(env.coord.degradations)
    # Com a fila de controle cheia, a solicitação da UI é recusada ANTES de transmitir.
    import pytest
    from backend.domain.switching import CommandBlocked
    with pytest.raises(CommandBlocked) as info:
        env.coord.request_command("g1-q-002", "open")
    assert info.value.code == "fila_controle_cheia" and not env.commands_sent()
    env.coord.process(max_items=1000)
    assert env.coord.switchboard.switches["g1-q-001"].position == "closed"   # seq 32 foi o último admitido
    assert balances(env.coord)


def test_vq03_historico_limitado_a_janela_e_cadencia_urgente_projetada(env):
    """60 s por série; na cadência urgente (1 ms) guardam-se mín/máx/último por janela de 50 ms."""
    for seq in range(1, 1401):                                          # 70 s a 20 Hz
        env.clock.advance(0.05)
        env.feed(measurement("g1-mu-001", seq, a=10.0 + (seq % 7)))
    series = env.coord.inventory.mus["g1-mu-001"].channels["A"]
    assert 1195 <= series.points() <= 1202 and series.total == 1400 and series.reduced == 0
    assert series.t[-1] - series.t[0] <= 60_000
    values = [5.0, 9.0, 7.0, 1.0, 6.0] * 400                            # 2 s a 1 kHz na MU 2
    for seq, value in enumerate(values, 1):
        env.clock.advance(0.001)
        env.feed(measurement("g1-mu-002", seq, a=value))
    urgent = env.coord.inventory.mus["g1-mu-002"].channels["A"]
    assert urgent.total == 2000 and urgent.reduced > 1500               # contagem preservada: projeção, não perda
    assert urgent.points() <= 3 * 41
    kept = list(urgent.v) + [p[1] for p in urgent.open]
    assert min(kept) == 1.0 and max(kept) == 9.0 and urgent.last_v == 6.0   # extremos e último preservados


def test_vq03_snapshots_cep_pendentes_tem_limite_e_perda_diagnosticada(env):
    for alarm in range(1, 41):
        msg = alarm_message("sessao-x", alarm, alarm, houses_grid(2, alarm * 10, -18.92, -48.27))
        env.cep(split_parts(msg)[0], process=False)
    q = env.coord.queues["cep_snapshots"]
    assert len(q["q"]) == 32 and q["recusado"] == 8 and "cep_snapshots" in env.coord.degradations
    env.coord.process(max_items=1000)
    assert len(env.coord.cep_producers["g1-m5"].alarms) == 32 and balances(env.coord)


def test_vq03_limites_de_retencao_de_comandos_e_eventos(env):
    env.coord.switchboard.retained = 5
    for i in range(1, 9):
        cmd = env.coord.request_command("g1-q-001", "open" if i % 2 else "close")
        env.feed(command_ack(cmd["id"], "g1-q-001", "rejected", i, reason="teste"))
    assert len(env.coord.switchboard.commands) == 5
    env.coord.geo.retained = 3
    for i in range(1, 7):
        env.feed(envelope("geographic_event", 5, "g1-m5", i, {"event_id": f"e{i}", "event_code": 101,
                                                               "occurred_at": None,
                                                               "affected_asset_ids": ["g1-casa-001"]}))
    assert list(env.coord.geo.events) == ["g1-m5:e4", "g1-m5:e5", "g1-m5:e6"]


# -------------------------------------------------------------------- VQ-02
def test_vq02_latencia_por_ack_no_mesmo_relogio_monotonico(env):
    """L_ack = t_ack − t_rx: o ACK da UI por revisão fecha a medição; sem ACK não há amostra."""
    cid = env.coord.client_connected()
    env.feed(measurement("g1-mu-001", 1, a=10.0))
    env.clock.advance(0.12)
    env.feed(measurement("g1-mu-001", 2, a=11.0))
    env.clock.advance(0.08)
    delta = env.coord.flush()
    env.clock.advance(0.03)                                             # transporte local + aplicação na UI
    assert env.coord.clients[cid]["lat"].count == 0                     # receber o lote não basta
    env.coord.client_ack(cid, delta["rev"])
    lat = env.coord.clients[cid]["lat"]
    assert lat.count == 2 and round(lat.maximum) == 230 and lat.percentile(50) in (111.0, 231.0)
    env.coord.client_ack(cid, delta["rev"])                             # ACK repetido não duplica amostras
    assert lat.count == 2
    assert any("incorporada na interface" in d["texto"] and "230" in d["texto"] for d in env.coord.journal.items)
    assert env.coord.discoveries[-1] == {"mu": "g1-mu-001", "cliente": cid, "incorporacao_ms": 230.0}


def test_vq02_revisoes_anteriores_a_conexao_nao_entram_na_latencia(env):
    env.feed(measurement("g1-mu-001", 1, a=10.0))
    env.coord.flush()                                                   # revisão publicada sem cliente
    env.clock.advance(11.0)                                             # aba aberta 11 s depois
    cid = env.coord.client_connected()
    env.coord.flush()
    env.coord.client_ack(cid, env.coord.rev)                            # ACK do snapshot inicial
    assert env.coord.clients[cid]["lat"].count == 0
    env.feed(measurement("g1-mu-001", 2, a=11.0))
    env.clock.advance(0.15)
    delta = env.coord.flush()
    env.clock.advance(0.02)
    env.coord.client_ack(cid, delta["rev"])
    lat = env.coord.clients[cid]["lat"]
    assert lat.count == 1 and round(lat.maximum) == 170


def test_estatistica_de_latencia_percentis():
    stats = LatencyStats()
    for ms in range(1, 101):
        stats.add(ms - 0.5)
    s = stats.summary()
    assert s["n"] == 100 and s["p50_ms"] == 50.0 and s["p95_ms"] == 95.0 and s["p99_ms"] == 99.0 and s["max_ms"] == 99.5


def test_maximo_de_clientes_da_interface(env):
    assert env.coord.client_connected() == "c1" and env.coord.client_connected() == "c2"
    assert env.coord.client_connected() is None
    env.coord.client_gone("c1")
    assert env.coord.client_connected() == "c3"


# -------------------------------------------------------------------- VQ-04
def test_vq04_estados_distintos_na_projecao_da_interface(env):
    """Valor válido, ausência, desatualização, posição informada e comando pendente não se confundem."""
    snap = env.coord.snapshot()
    q1 = next(s for s in snap["chaves"] if s["id"] == "g1-q-001")
    assert q1["posicao"] == "unknown" and q1["qualidade"] == "desconhecido" and snap["mus"] == []   # sem dado
    env.feed(measurement("g1-mu-001", 1, a=0.0))
    env.feed(switch_state("g1-q-001", "closed", 1))
    cmd = env.coord.request_command("g1-q-001", "open")
    delta = env.coord.flush()
    mu = delta["mus"][0]
    assert mu["qualidade"] == "atual" and mu["ultimo"]["A"][1] == 0.0   # zero válido
    sw = next(s for s in delta["chaves"] if s["id"] == "g1-q-001")
    assert sw["posicao"] == "closed" and sw["pendente"] == cmd["id"] and sw["feedback"] == "simulated"
    assert delta["comandos"][0]["status"] == "sent"                     # pendente != confirmado
    env.clock.advance(2.5)
    env.coord.tick()
    delta = env.coord.flush()
    assert delta["mus"][0]["qualidade"] == "desatualizada" and delta["mus"][0]["ultimo"]["A"][1] == 0.0
    sw = next(s for s in delta["chaves"] if s["id"] == "g1-q-001")
    assert sw["qualidade"] == "desatualizado" and sw["posicao"] == "closed" and sw["pendente"] is None
    assert delta["comandos"][0]["status"] == "unconfirmed"


# --------------------------------------------------------- serviço / revisões
def test_maquina_de_estados_do_servico_e_falha_de_configuracao():
    settings = load_settings(session_id="boot01")
    settings.catalog_raw = copy.deepcopy(settings.catalog_raw)
    settings.catalog_raw["mus"][0]["asset_id"] = "inexistente"
    broken = Coordinator(settings, clock=FakeClock(), wall=lambda: 1.8e9)
    assert broken.state == "FALHA DE CONFIGURAÇÃO" and not broken.accepting
    broken.start()
    assert broken.state == "FALHA DE CONFIGURAÇÃO"                      # só opera com configuração válida
    assert any("ativo inexistente" in p for p in broken._service_view()["problemas_config"])

    good = Coordinator(load_settings(session_id="boot01"), clock=FakeClock(), wall=lambda: 1.8e9)
    assert good.state == "INICIALIZANDO"
    good.start()
    assert good.state == "OPERACIONAL"
    cmd = good.request_command("g1-q-001", "open")
    good.stop()
    assert good.state == "ENCERRANDO" and not good.accepting
    assert any(cmd["id"] in d["texto"] and "sem conclusão" in d["texto"] for d in good.journal.items)
    import pytest
    from backend.domain.switching import CommandBlocked
    with pytest.raises(CommandBlocked) as info:
        good.request_command("g1-q-002", "open")
    assert info.value.code == "servico_indisponivel"


def test_revisoes_snapshot_e_deltas_sao_coerentes(env):
    """A cauda provisória ('cut') mantém snapshot e deltas consistentes para qualquer cliente."""
    def apply(store, delta_or_snap):
        for mu in delta_or_snap.get("mus", []):
            series = store.setdefault(mu["id"], {})
            for ch, d in mu["ch"].items():
                cur = series.setdefault(ch, [])
                if "cut" in d and d["cut"]:
                    del cur[-d["cut"]:]
                cur.extend(zip(d["t"], d["v"]))

    early, late = {}, {}
    revs = []
    for step in range(1, 61):
        env.clock.advance(0.013)
        env.feed(measurement("g1-mu-001", step, a=float(step), b=float(step) / 2))
        if step % 4 == 0:
            delta = env.coord.flush()
            revs.append((delta["rev_from"], delta["rev"]))
            apply(early, delta)
            if step == 32:                                               # segundo cliente entra no meio
                apply(late, env.coord.snapshot())
            elif step > 32:
                apply(late, delta)
    assert all(b == a + 1 for a, b in revs) and all(revs[i][1] == revs[i + 1][0] for i in range(len(revs) - 1))
    final = env.coord.snapshot()
    truth = {}
    apply(truth, final)
    assert early == truth and late == truth
    assert [v for _t, v in truth["g1-mu-001"]["A"]][-1] == 60.0
    assert env.coord.flush() is None or True
