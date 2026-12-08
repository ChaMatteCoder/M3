"""Relatório de eventos do M4 (Anderson), recebido na porta do M3 (5003).

Formato capturado na rede do grupo em 06/12/2026, publicado a cada ~500 ms:
{"origem":"M4","seq":N,"timestamp_ms":T,"total_eventos":2,"por_ied":{"4":1,"3":1},
 "condicoes":[{"id":1,"expressao":"Ia > 15","total":2,"por_ied":{"4":1,"3":1},"ieds_ativos":[]}]}
"""
from __future__ import annotations

import pytest

from backend.adapters.cep_ingress import is_cep_datagram
from backend.adapters.strict_json import wire

M4 = ("10.132.160.142", 57509)


def report(seq: int, por_ied: dict | None = None, ativos: list | None = None, conds: list | None = None) -> dict:
    por_ied = {"4": 1, "3": 1} if por_ied is None else por_ied
    if conds is None:
        conds = [{"id": 1, "expressao": "Ia > 15", "total": sum(por_ied.values()), "por_ied": por_ied,
                  "ieds_ativos": ativos or []}]
    return {"origem": "M4", "seq": seq, "timestamp_ms": 1796597839830 + seq * 500,
            "total_eventos": sum(sum(c["por_ied"].values()) for c in conds), "por_ied": por_ied, "condicoes": conds}


def test_relatorio_capturado_e_aceito_e_mapeado_para_as_mus(env):
    env.feed(report(2301), M4)
    coord = env.coord
    assert coord.reject_codes == {} and coord.outcomes["m4_aplicado"] == 1
    [f] = coord.m4report.view()
    assert f["host"] == "10.132.160.142" and f["total"] == 2 and f["seq"] == 2301
    assert f["por_ied"] == [{"ied": 3, "mu": "g1-mu-003", "eventos": 1}, {"ied": 4, "mu": None, "eventos": 1}]
    assert f["condicoes"][0]["expressao"] == "Ia > 15" and f["condicoes"][0]["ativos"] == []
    assert any("Relatório do M4 recebido de 10.132.160.142" in e["texto"] for e in coord.journal.tail(20))


def test_relatorio_vazio_tambem_e_aceito(env):
    env.feed({"origem": "M4", "seq": 1257, "timestamp_ms": 1796597317830, "total_eventos": 0, "por_ied": {},
              "condicoes": []}, M4)
    assert env.coord.reject_codes == {} and env.coord.m4report.view()[0]["total"] == 0


def test_relatorio_sem_timestamp_ms_e_aceito(env):
    """Formato do M4 no ensaio de 07/12/2026 no switch: sem timestamp_ms, a cada 500 ms na 5004."""
    msg = {"origem": "M4", "seq": 362, "total_eventos": 0, "por_ied": {}, "condicoes": []}
    env.feed(msg, ("192.168.0.4", 52981))
    [f] = env.coord.m4report.view()
    assert env.coord.reject_codes == {} and f["seq"] == 362 and f["timestamp_ms"] is None


def test_eventos_novos_e_ativacoes_vao_para_o_historico(env):
    board = env.coord.m4report
    env.feed(report(10, {"3": 1}), M4)
    assert board.take_new() == []                                         # 1º relatório: só linha de base
    env.feed(report(11, {"3": 2, "4": 1}, ativos=[3]), M4)
    hist = board.take_new()
    assert [(h["tipo"], h["ied"], h.get("novos")) for h in hist] == [("eventos", 3, 1), ("eventos", 4, 1), ("ativou", 3, None)]
    assert hist[0]["mu"] == "g1-mu-003" and hist[1]["mu"] is None and hist[0]["total"] == 2
    env.feed(report(12, {"3": 2, "4": 1}, ativos=[]), M4)
    assert [h["tipo"] for h in board.take_new()] == ["desativou"]
    texts = [e["texto"] for e in env.coord.journal.tail(50)]
    assert any("+1 evento(s) no IED 3 (g1-mu-003)" in t for t in texts)
    assert any("ativa no IED 3" in t for t in texts)


def test_repetido_fora_de_ordem_lacuna_e_reinicio(env):
    board = env.coord.m4report
    env.feed(report(100), M4)
    env.feed(report(100), M4)
    env.feed(report(99), M4)
    assert env.coord.outcomes["m4_duplicado"] == 1 and env.coord.outcomes["m4_fora_de_ordem"] == 1
    env.feed(report(103), M4)
    assert board.view()[0]["lacunas"] == 2 and board.view()[0]["recebidos"] == 2
    env.feed(report(1, {}), M4)                                            # M4 reiniciado: contagem do zero
    f = board.view()[0]
    assert f["reinicios"] == 1 and f["seq"] == 1 and f["total"] == 0
    assert [h["tipo"] for h in board.take_new()] == ["contadores_reduzidos"]


def test_condicoes_que_entram_e_saem(env):
    board = env.coord.m4report
    c1 = {"id": 1, "expressao": "Ia > 15", "total": 0, "por_ied": {}, "ieds_ativos": []}
    c2 = {"id": 2, "expressao": "Ib > 40", "total": 0, "por_ied": {}, "ieds_ativos": ["2"]}
    env.feed(report(1, {}, conds=[c1]), M4)
    env.feed(report(2, {}, conds=[c2]), M4)
    hist = board.take_new()
    assert [(h["tipo"], h["condicao"]) for h in hist] == [("condicao_nova", 2), ("condicao_removida", 1)]
    assert board.view()[0]["condicoes"][0]["ativos"] == [{"ied": 2, "mu": "g1-mu-002"}]


@pytest.mark.parametrize("bad, code", [
    ({"total_eventos": -1}, "campo_invalido"),
    ({"seq": True}, "campo_invalido"),
    ({"por_ied": {"x": 1}}, "campo_invalido"),
    ({"por_ied": {"3": 1.5}}, "campo_invalido"),
    ({"condicoes": [{"id": 1, "expressao": 7, "total": 0, "por_ied": {}, "ieds_ativos": []}]}, "campo_invalido"),
    ({"condicoes": {"id": 1}}, "campo_invalido"),
    ({"timestamp_ms": "ontem"}, "campo_invalido"),
])
def test_relatorio_malformado_e_rejeitado_sem_mudar_o_estado(env, bad, code):
    env.feed(dict(report(5), **bad), M4)
    assert env.coord.reject_codes == {code: 1} and env.coord.m4report.view() == []


def test_campo_ausente_e_rejeitado(env):
    msg = report(5)
    del msg["condicoes"]
    env.feed(msg, M4)
    assert env.coord.reject_codes == {"campo_ausente": 1}


def test_relatorio_vai_para_a_interface_no_snapshot_e_no_delta(env):
    coord = env.coord
    coord.flush()
    env.feed(report(1, {"3": 1}), M4)
    delta = coord.flush()
    assert delta["m4_relatorio"]["fontes"][0]["total"] == 1 and delta["m4_relatorio"]["historico"] == []
    env.feed(report(2, {"3": 2}), M4)
    delta = coord.flush()
    assert [h["tipo"] for h in delta["m4_relatorio"]["historico"]] == ["eventos"]
    assert coord.flush() is None or "m4_relatorio" not in coord.flush()
    snap = coord.snapshot()
    assert snap["m4_relatorio"]["fontes"][0]["total"] == 2 and len(snap["m4_relatorio"]["historico"]) == 1


def test_relatorio_do_m4_nao_e_confundido_com_cep():
    assert not is_cep_datagram(wire(report(1)))


# ------------------------------------------- gráficos do enunciado: acumulado no tempo e por dispositivo
def test_serie_do_acumulado_so_ganha_ponto_quando_algum_contador_muda(env):
    coord = env.coord
    coord.flush()
    env.feed(report(1, {"3": 1}), M4)                                      # linha de base
    env.feed(report(2, {"3": 1}), M4)                                      # mesmos contadores: sem ponto
    env.feed(report(3, {"3": 2, "4": 1}), M4)
    serie = list(coord.m4report.series)
    assert [(p["seq"], p["total"], p["reinicio"]) for p in serie] == [(1, 1, False), (3, 3, False)]
    assert serie[1]["condicoes"] == [{"id": 1, "expressao": "Ia > 15", "total": 3}]
    delta = coord.flush()
    assert [p["seq"] for p in delta["m4_relatorio"]["serie"]] == [1, 3]   # o delta leva só os pontos novos
    assert [p["seq"] for p in coord.snapshot()["m4_relatorio"]["serie"]] == [1, 3]


def test_seq_voltando_a_zero_e_reinicio_mesmo_logo_apos_a_partida(env):
    """Antes, seq 0 depois de seq 50 era tratado como fora de ordem e descartado até o seq passar de 50."""
    board = env.coord.m4report
    env.feed(report(50, {"3": 2}), M4)
    env.feed(report(0, {}), M4)
    f = board.view()[0]
    assert f["seq"] == 0 and f["reinicios"] == 1 and f["total"] == 0
    assert [(p["seq"], p["reinicio"]) for p in board.series] == [(50, False), (0, True)]
    assert any("recomeçou a contagem" in e["texto"] for e in env.coord.journal.tail(20))
