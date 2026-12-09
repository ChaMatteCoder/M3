"""Gera os números e as séries do relatório a partir dos arquivos de evidência (nada é digitado à mão).

Uso (na raiz do repositório):  python3 relatorio/tools/dados.py
Entradas: evidencias/apresentacao-20261208.json (+ -snapshot.json), evidencias/ensaio-switch-20261207*.json,
          evidencias/ensaio_carga-*.json, evidencias/relatorio-testes-20261208-193638.md
Saídas:   relatorio/dados/valores.tex (macros \\V...), relatorio/dados/*.csv (séries dos gráficos)
"""
from __future__ import annotations

import datetime as dt
import glob
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / "evidencias"
OUT = ROOT / "relatorio" / "dados"
BRT = dt.timezone(dt.timedelta(hours=-3))

macros: dict[str, str] = {}


def n(x: float | int, casas: int = 0) -> str:
    """Número no formato brasileiro (milhar com ponto, decimal com vírgula)."""
    s = f"{x:,.{casas}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def put(name: str, value: str) -> None:
    macros[name] = value


def hora(ms: float) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, BRT).strftime("%H:%M:%S")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def apresentacao() -> None:
    ev = json.loads((EV / "apresentacao-20261208.json").read_text(encoding="utf-8"))
    snap = json.loads((EV / "apresentacao-20261208-snapshot.json").read_text(encoding="utf-8"))
    st = ev["estatisticas"]
    rx = st["rx"]
    put("ApSessao", ev["servico"]["sessao"])
    put("ApInicio", hora(ev["servico"]["desde_ms"]))
    put("ApUptimeMin", n(st["uptime_s"] / 60))
    for key, macro in (("tolerante:5001", "MUm"), ("tolerante:5004", "MQuatro"), ("tolerante:5002", "MDois"),
                       ("cep", "Cep"), ("principal", "Principal")):
        ep = rx[key]
        put(f"ApRx{macro}", n(ep["rx"]))
        put(f"ApAdm{macro}", n(ep["admitido"]))
        put(f"ApRej{macro}", n(ep["rejeitado"]))
    total = sum(ep["rx"] for ep in rx.values())
    put("ApRxTotal", n(total))
    put("ApRejTotal", n(sum(ep["rejeitado"] for ep in rx.values())))
    res = st["resultados"]
    for key, macro in (("m2_trip", "Trips"), ("m2_normal", "Normais"), ("m2_alarme", "AlarmesMDois"),
                       ("cep_aplicado", "CepVersoes"), ("cep_manifesto", "CepManifestos"), ("cep_fim_retomada", "CepFins"),
                       ("cep_inicio", "CepSessoes"), ("m4_aplicado", "MQuatroAplicados"), ("medicao_atualizada", "MedAtualizadas")):
        put(f"Ap{macro}", n(res.get(key, 0)))
    put("ApTxMQuatro", n(st["tx"]["m4_local"]["enviados"]))
    put("ApTxMQuatroFalhas", n(st["tx"]["m4_local"]["falhas"]))
    lat = next(iter(st["clientes"].values()))
    put("ApLatN", n(lat["latencia"]["n"]))
    for k, nome in (("p50_ms", "PCinquenta"), ("p95_ms", "PNoventaCinco"), ("p99_ms", "PNoventaNove")):
        put("ApLat" + nome, n(lat["latencia"][k]))
    put("ApLatMax", n(lat["latencia"]["max_ms"], 1))
    put("ApLatMedia", n(lat["latencia"]["media_ms"], 1))
    put("ApRevEnviadas", n(lat["revisoes_enviadas"]))
    put("ApRevConfirmadas", n(lat["revisoes_confirmadas"]))
    put("ApMemoria", n(ev["memoria_mib"], 1))
    put("ApEco", n(ev["sockets"]["tolerante:5004"]["eco_proprio"]))
    cep = ev["cep"]["estatisticas"]
    put("ApCepPartes", n(cep["partes_admitidas"]))
    put("ApCepExpiradas", n(cep["montagens_expiradas"]))
    put("ApCepParciais", n(cep["versoes_parciais"]))
    prod = ev["cep"]["produtores"][0]
    put("ApCepAlarmesAtivos", n(prod["alarmes_ativos"]))
    put("ApCepCasas", n(prod["casas_distintas"]))
    filas = st["filas"]
    put("ApFilaTelMax", n(filas["telemetria"]["max"]))
    put("ApDescartes", n(sum(q["descartado_fila"] + q["descartado_idade"] + q["recusado"] for q in filas.values())))
    inc = [d["incorporacao_ms"] for d in ev["descobertas"]]
    put("ApIncorpMin", n(min(inc), 1))
    put("ApIncorpMax", n(max(inc), 1))
    fonte = snap["m4_relatorio"]["fontes"][0]
    put("ApMQuatroSeq", n(fonte["seq"]))
    put("ApMQuatroRecebidos", n(fonte["recebidos"]))
    put("ApMQuatroLacunas", n(fonte["lacunas"]))
    put("ApMQuatroTotal", n(fonte["total"]))
    put("ApMQuatroPrimeiro", hora(fonte["primeiro_ms"]))
    put("ApMQuatroUltimo", hora(fonte["rx_ms"]))
    put("ApMQuatroPerc", n(100 * fonte["recebidos"] / (fonte["seq"] + 1), 1))
    put("ApMQuatroHistorico", n(len(snap["m4_relatorio"]["historico"])))
    mus = {m["id"]: m for m in snap["mus"]}
    put("ApMUs", n(len(mus)))
    put("ApMUtresAceitas", n(mus["g1-mu-003"]["aceitas"]))

    # Série do acumulado do M4 (degraus), em minutos desde 13:20 (horário de Brasília).
    base = dt.datetime(2026, 12, 8, 13, 20, tzinfo=BRT).timestamp() * 1000
    rows = ["min,total,c1,c2,c3"]
    last = {"total": 0, 1: 0, 2: 0, 3: 0}
    for p in snap["m4_relatorio"]["serie"]:
        conds = {c["id"]: c["total"] for c in p["condicoes"]}
        rows.append(f"{(p['t'] - base) / 60000:.3f},{p['total']},{conds.get(1, 'nan')},{conds.get(2, 'nan')},{conds.get(3, 'nan')}")
        last = {"total": p["total"], **conds}
    rows.append(f"{(fonte['rx_ms'] - base) / 60000:.3f},{fonte['total']},nan,{last.get(2, 'nan')},{last.get(3, 'nan')}")
    (OUT / "m4_serie.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    # Recepção por endpoint (barras).
    rows = ["endpoint,rx,rejeitado"]
    for key, label in (("tolerante:5001", "M1 (5001)"), ("principal", "M6 sim. (5003)"), ("cep", "M5 CEP (5003)"),
                       ("tolerante:5004", "M4 (5004)"), ("tolerante:5002", "M2 (5002)")):
        rows.append(f"{label},{rx[key]['rx']},{rx[key]['rejeitado']}")
    (OUT / "recepcao.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    # Linha do tempo (diário), para conferência no texto.
    marcos = [f"{hora(e['t'])} {e['origem']}: {e['texto']}" for e in ev["diario"]
              if e["origem"] in ("M2", "M4", "inventário", "rede", "serviço", "CEP")]
    (OUT / "linha_do_tempo.txt").write_text("\n".join(marcos) + "\n", encoding="utf-8")


def ensaio_0712() -> None:
    a = json.loads((EV / "ensaio-switch-20261207.json").read_text(encoding="utf-8"))
    b = json.loads((EV / "ensaio-switch-20261207-m4.json").read_text(encoding="utf-8"))
    st = a["estatisticas"]
    put("EnUptimeMin", n(st["uptime_s"] / 60))
    put("EnRxMUm", n(st["rx"]["tolerante:5001"]["rx"]))
    put("EnRxCep", n(st["rx"]["cep"]["rx"]))
    put("EnRejCep", n(st["rx"]["cep"]["rejeitado"]))
    put("EnRejMQuatro", n(st["rx"]["tolerante:5004"]["rejeitado"]))
    put("EnRejMDois", n(st["rx"]["tolerante:5002"]["rejeitado"]))
    put("EnTrips", n(st["resultados"]["m2_trip"]))
    put("EnAlarmesMDois", n(st["resultados"]["m2_alarme"]))
    prod = a["cep"]["produtores"][0]
    put("EnCepAlarmes", n(prod["alarmes_ativos"]))
    put("EnCepCasas", n(prod["casas_distintas"]))
    put("EnCepPartes", n(a["cep"]["estatisticas"]["partes_admitidas"]))
    put("EnCepVersoes", n(a["cep"]["estatisticas"]["versoes_completas"]))
    put("EnCepParciais", n(a["cep"]["estatisticas"]["versoes_parciais"]))
    put("EnTxMQuatro", n(st["tx"]["m4_local"]["enviados"]))
    put("EnMemoria", n(a["memoria_mib"], 1))
    par = [p for p in a["parametros"]]
    put("EnParEnviados", n(len(par)))
    put("EnParReconhecidos", n(sum(1 for p in par if p["status"] == "reconhecido")))
    lats = [p["lat_ms"] for p in par if p["lat_ms"] is not None]
    put("EnParLatMin", n(min(lats), 1))
    put("EnParLatMax", n(max(lats), 1))
    sb = b["estatisticas"]
    put("EnBRelatorios", n(sb["rx"]["tolerante:5004"]["rx"]))
    put("EnBAdmitidos", n(sb["rx"]["tolerante:5004"]["admitido"]))
    put("EnBUptime", n(sb["uptime_s"]))
    put("EnBTx", n(sb["tx"]["m4_local"]["enviados"]))
    lat = next(iter(sb["clientes"].values()))["latencia"]
    put("EnBLatPCinquenta", n(lat["p50_ms"]))
    put("EnBLatPNoventaCinco", n(lat["p95_ms"]))
    put("EnBLatMax", n(lat["max_ms"], 0))


def carga() -> None:
    rows = ["id;cenario;p50;p95;max;partes;mem"]
    labels = {
        "20261117-155136": "50 alarmes × 1.000 casas",
        "20261117-155308": "100 alarmes × 1.000 casas",
        "20261202-210831": "2 alarmes × 20.000 casas",
        "20261202-211154": "idem, 0,1% de perda",
        "20261206-204012": "50 alarmes (Linux, porta 5003)",
    }
    for i, (stamp, label) in enumerate(labels.items(), start=1):
        d = json.loads((EV / f"ensaio_carga-{stamp}.json").read_text(encoding="utf-8"))
        lat = d["latencia_cliente"]
        rx = d["rx_na_janela"]["cep"]["rx"] / d["parametros"]["duracao"]
        rows.append(f"{i};{label};{lat['p50_ms']};{lat['p95_ms']};{lat['max_ms']:.0f};{rx:.0f};{d['memoria_mib']['max']}")
    (OUT / "carga.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")


def testes() -> None:
    md = (EV / "relatorio-testes-20261208-193638.md").read_text(encoding="utf-8")
    m = re.search(r"Resultado: (\d+) passaram, (\d+) falharam", md)
    put("TsPassaram", m.group(1))
    put("TsFalharam", m.group(2))
    rows = ["caso,n"]
    for caso, qtd in re.findall(r"^\| (V[DIQ]-\d\d|outros) \|[^|]*\| (\d+) \|", md, flags=re.M):
        rows.append(f"{caso},{qtd}")
    (OUT / "testes.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")


def hashes() -> None:
    lines = []
    for rel in ("evidencias/apresentacao-20261208.json", "evidencias/apresentacao-20261208-snapshot.json",
                "evidencias/ensaio-switch-20261207.json", "evidencias/ensaio-switch-20261207-m4.json",
                "evidencias/relatorio-testes-20261208-193638.md", "evidencias/testes-20261208-193638.xml"):
        lines.append(f"\\texttt{{{rel.replace('_', chr(92) + '_')}}} & \\texttt{{\\footnotesize {sha(ROOT / rel)[:16]}}} \\\\")
    for path in sorted(glob.glob(str(EV / "ensaio_carga-*.json"))) + sorted(glob.glob(str(EV / "historico_antes_adr09" / "*.json"))):
        rel = Path(path).relative_to(ROOT).as_posix()
        lines.append(f"\\texttt{{{rel.replace('_', chr(92) + '_')}}} & \\texttt{{\\footnotesize {sha(Path(path))[:16]}}} \\\\")
    (OUT / "hashes.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    apresentacao()
    ensaio_0712()
    carga()
    testes()
    hashes()
    bad = [k for k in macros if re.search(r"[^A-Za-z]", k)]
    assert not bad, f"nomes de macro inválidos: {bad}"
    text = "\n".join(f"\\newcommand{{\\V{k}}}{{{v}}}" for k, v in sorted(macros.items()))
    (OUT / "valores.tex").write_text(text + "\n", encoding="utf-8")
    print(f"{len(macros)} valores; CSV em {OUT}")


if __name__ == "__main__":
    main()
