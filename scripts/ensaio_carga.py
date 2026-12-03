"""Ensaio de carga (prova antecipada R-02 / VQ-02 / VQ-03), em portas alternativas (+200).

  .venv\\Scripts\\python.exe scripts\\ensaio_carga.py --duracao 60 --mus 8 --alarmes 50 --casas 1000

Sobe o backend e os geradores como processos separados e conecta um CLIENTE SINTÉTICO de
WebSocket que confirma cada revisão logo após aplicá-la em memória (sem renderização de
navegador). Portanto a latência medida cobre recepção -> estado -> lote -> WebSocket -> ACK,
e NÃO o desenho no navegador. Resultado gravado em evidencias/ensaio_carga-<data>.json.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[1]
OFFSET = 200
HTTP = 8200
PY = sys.executable


def make_config(tmp: Path) -> Path:
    for item in (ROOT / "config").iterdir():
        (shutil.copytree if item.is_dir() else shutil.copy)(item, tmp / item.name)
    net = json.loads((tmp / "network.local.json").read_text(encoding="utf-8"))
    for key in ("m3_udp_bind", "m5_cep_bind"):
        net[key]["port"] += OFFSET
    net["m1_heitor"]["bind"]["port"] += OFFSET
    net.setdefault("m6_tr06", {}).setdefault("bind", {"host": "0.0.0.0", "port": 5002})["port"] += OFFSET
    for ep in net["external_endpoints"]:
        ep["bind"]["port"] += OFFSET
    for route in net["routes"].values():
        route["port"] += OFFSET
    net["m3_http_bind"]["port"] = HTTP
    net["http_allowed_origins"] = [f"http://127.0.0.1:{HTTP}"]
    net["fanout"]["M1"] = ["m3_local"]          # só o M3 recebe: o ensaio mede o M3
    path = tmp / "network.local.json"
    path.write_text(json.dumps(net), encoding="utf-8")
    return path


def get(path: str) -> dict:
    with urllib.request.urlopen(f"http://127.0.0.1:{HTTP}{path}", timeout=5) as r:
        return json.loads(r.read())


async def ws_client(stop: float, samples: list) -> dict:
    stats = {"snapshots": 0, "deltas": 0, "lacunas": 0, "bytes": 0, "maior_lote": 0}
    async with websockets.connect(f"ws://127.0.0.1:{HTTP}/ws", max_size=16 * 2 ** 20,
                                  additional_headers={"Origin": f"http://127.0.0.1:{HTTP}"}) as ws:
        rev = None
        while time.monotonic() < stop:
            try:
                text = await asyncio.wait_for(ws.recv(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            msg = json.loads(text)
            stats["bytes"] += len(text)
            stats["maior_lote"] = max(stats["maior_lote"], len(text))
            if msg["type"] == "snapshot":
                stats["snapshots"] += 1
                rev = msg["rev"]
            elif msg["type"] == "delta":
                if msg["rev_from"] != rev:
                    stats["lacunas"] += 1
                    await ws.send(json.dumps({"type": "resync", "motivo": "lacuna"}))
                    continue
                stats["deltas"] += 1
                rev = msg["rev"]
            await ws.send(json.dumps({"type": "ack", "rev": rev}))
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--duracao", type=float, default=60)
    ap.add_argument("--mus", type=int, default=8)
    ap.add_argument("--hz", type=float, default=20)
    ap.add_argument("--alarmes", type=int, default=50)
    ap.add_argument("--casas", type=int, default=1000)
    ap.add_argument("--aquecimento", type=float, default=10)
    ap.add_argument("--taxa", type=float, default=1.0, help="atualizações completas por segundo por alarme")
    ap.add_argument("--perda", type=float, default=0.0, help="fração de partes omitidas pelo gerador M5")
    ap.add_argument("--max-partes-s", type=float, default=0.0, help="teto de envio do gerador (0 = sem teto)")
    args = ap.parse_args()
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    tmp = Path(tempfile.mkdtemp(prefix="m3carga"))
    config = str(make_config(tmp))
    procs = []
    try:
        procs.append(subprocess.Popen([PY, "-m", "backend", "--config", config], cwd=ROOT, env=env,
                                      stdout=subprocess.DEVNULL, stderr=open(tmp / "backend.err", "w")))
        for _ in range(80):
            try:
                get("/api/health")
                break
            except OSError:
                time.sleep(0.1)
        procs.append(subprocess.Popen([PY, "-m", "simulators.m6_chaves", "--config", config, "--silencioso",
                                       "--porta-controle", str(53016 + OFFSET)], cwd=ROOT, env=env))
        total = args.aquecimento + args.duracao + 5
        procs.append(subprocess.Popen([PY, "-m", "simulators.m1_mu", "--config", config, "--mus", str(args.mus),
                                       "--hz", str(args.hz), "--duracao", str(total), "--silencioso"], cwd=ROOT, env=env))
        if args.alarmes:
            procs.append(subprocess.Popen([PY, "-m", "simulators.m5_cep", "--config", config, "--cenario", "carga",
                                           "--alarmes", str(args.alarmes), "--casas", str(args.casas),
                                           "--taxa", str(args.taxa), "--perda", str(args.perda),
                                           "--max-partes-s", str(args.max_partes_s),
                                           "--duracao", str(total), "--sem-fim", "--silencioso",
                                           "--destino", f"127.0.0.1:{53005 + OFFSET}"], cwd=ROOT, env=env,
                                          stdout=open(tmp / "m5.log", "w"), stderr=subprocess.STDOUT))
        print(f"aquecimento {args.aquecimento:.0f} s ...", flush=True)
        time.sleep(args.aquecimento)
        before = get("/api/diagnostics")
        mem = []
        samples: list = []
        stop = time.monotonic() + args.duracao

        holder = {}

        async def run():
            task = asyncio.create_task(ws_client(stop + 3, samples))   # cliente segue conectado na coleta final
            while time.monotonic() < stop:
                await asyncio.sleep(2)
                mem.append((await asyncio.to_thread(get, "/api/diagnostics"))["memoria_mib"])
            holder["after"] = await asyncio.to_thread(get, "/api/diagnostics")
            return await task

        print(f"medindo {args.duracao:.0f} s ...", flush=True)
        ws_stats = asyncio.run(run())
        after = holder["after"]
    finally:
        for p in reversed(procs):
            p.terminate()
        for p in procs:
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
    st, st0 = after["estatisticas"], before["estatisticas"]
    client = next(iter(st["clientes"].values()), {})
    rx = {k: {f: v[f] - st0["rx"].get(k, {}).get(f, 0) for f in v} for k, v in st["rx"].items()}
    queues = {k: {f: q[f] for f in ("cap", "max", "admitido", "processado", "descartado_fila", "descartado_idade", "recusado")}
              for k, q in st["filas"].items()}
    m5_log = (tmp / "m5.log").read_text(encoding="utf-8", errors="replace") if (tmp / "m5.log").exists() else ""
    report = {
        "ensaio": "prova antecipada de carga RMS + CEP (portas +200)", "data": datetime.now().isoformat(timespec="seconds"),
        "parametros": vars(args), "ambiente": {"sistema": platform.platform(), "cpu": platform.processor(),
                                                "python": platform.python_version(), "nucleos_logicos": os.cpu_count()},
        "alcance": "Cliente WebSocket sintético confirma após aplicar em memória; não inclui renderização do navegador. "
                   "Loopback, não LAN. Gerador M5 é simulador.",
        "rx_na_janela": rx, "filas_acumulado": queues,
        "latencia_cliente": client.get("latencia"), "cliente_ws": ws_stats,
        "revisoes": {"enviadas": client.get("revisoes_enviadas"), "confirmadas": client.get("revisoes_confirmadas"),
                     "ressincronizacoes": client.get("ressincronizacoes")},
        "memoria_mib": {"inicio": before["memoria_mib"], "fim": after["memoria_mib"], "max": max(mem) if mem else None,
                        "serie": mem},
        "cep": after["cep"], "degradacoes": after["servico"]["degradacoes"],
        "cep_na_janela": {k: v - before["cep"]["estatisticas"].get(k, 0) for k, v in after["cep"]["estatisticas"].items()
                          if isinstance(v, int) and not k.startswith("latencia")},
        "balanco_rx_fecha": after["balanco_rx_fecha"], "balanco_filas_fecha": after["balanco_filas_fecha"],
        "socket_cep": after["sockets"].get("cep"), "mus": st["mus"], "pontos": st["pontos"],
        "gerador_m5": m5_log.strip().splitlines()[-1:] if m5_log else [],
    }
    out = ROOT / "evidencias" / f"ensaio_carga-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lat = report["latencia_cliente"] or {}
    print(json.dumps({"latencia": lat, "rx": rx, "memoria": report["memoria_mib"]["max"],
                      "cep": after["cep"]["estatisticas"], "degradacoes": [d["causa"] for d in report["degradacoes"]],
                      "revisoes": report["revisoes"], "cliente": ws_stats}, ensure_ascii=False, indent=1))
    print(f"relatório: {out}")


if __name__ == "__main__":
    main()
