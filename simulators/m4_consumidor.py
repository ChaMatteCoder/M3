"""Consumidor/validador M4 de teste: recebe e valida o que M1/M2/M3 publicam na porta do M4.

  python -m simulators.m4_consumidor [--log evidencias/m4.jsonl] [--sem-relatorio]

Confere cada `supervisor_state` do M3 contra o contrato (campos, IDs, tipos) e
mostra as mudanças por ativo. É um validador de interface (VI-04): o motor de
avaliação de condições pertence ao M4 real.

Também devolve ao M3 (rota m3_local, porta 5003), a cada 500 ms, um relatório no
formato do M4 do Anderson, com uma única condição ("protecao = trip"): cada
passagem de uma MU para TRIP conta um evento, e a MU fica ativa enquanto o TRIP durar.
"""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter

from backend.adapters import canonical
from backend.adapters.strict_json import Reject, loads_strict

from .common import bind, load_network, log, recv, wire

CONDITION = "protecao = trip"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=None)
    parser.add_argument("--log", default="", help="grava cada mensagem válida em JSON Lines")
    parser.add_argument("--duracao", type=float, default=0.0)
    parser.add_argument("--silencioso", action="store_true")
    parser.add_argument("--sem-relatorio", action="store_true", help="não envia o relatório de eventos ao M3")
    parser.add_argument("--relatorio-ms", type=float, default=500.0)
    args = parser.parse_args()
    network = load_network(args.config)
    route = network["routes"]["m4_local"]
    sock = bind(route["host"], int(route["port"]), timeout=0.1)
    counts: Counter = Counter()
    last: dict[str, tuple] = {}
    out = open(args.log, "a", encoding="utf-8") if args.log else None
    # Relatório de eventos (formato do M4 real): IED = idMU do mapa do M2.
    ied_of = {mu: int(n) for n, mu in network.get("m2", {}).get("mu_ids", {}).items()}
    m3 = network["routes"]["m3_local"]
    m3_addr = (m3["host"], int(m3["port"]))
    events: Counter = Counter()
    in_trip: set[int] = set()
    report_seq = 0
    next_report = time.monotonic()
    if not args.silencioso:
        log("M4-sim", f"escutando {route['host']}:{route['port']}")
    start = time.monotonic()
    try:
        while not args.duracao or time.monotonic() - start < args.duracao:
            now = time.monotonic()
            if not args.sem_relatorio and now >= next_report:
                next_report = now + args.relatorio_ms / 1000.0
                report_seq += 1
                por_ied = {str(k): v for k, v in sorted(events.items())}
                sock.sendto(wire({"origem": "M4", "seq": report_seq, "timestamp_ms": int(time.time() * 1000),
                                  "total_eventos": sum(events.values()), "por_ied": por_ied,
                                  "condicoes": [{"id": 1, "expressao": CONDITION, "total": sum(events.values()),
                                                 "por_ied": por_ied, "ieds_ativos": sorted(in_trip)}]}), m3_addr)
            packet = recv(sock)
            if not packet:
                continue
            try:
                msg = canonical.validate(loads_strict(packet[0]))
            except Reject as exc:
                counts["invalidas"] += 1
                log("M4-sim", f"mensagem INVÁLIDA: {exc}")
                continue
            counts[msg["type"]] += 1
            if out:
                out.write(json.dumps(msg, ensure_ascii=False) + "\n")
                out.flush()
            if msg["type"] == "supervisor_state":
                d = msg["data"]
                ied = ied_of.get(d.get("mu_id"))
                if ied is not None:
                    if d["protection_state"] == "trip" and ied not in in_trip:
                        in_trip.add(ied)
                        events[ied] += 1
                    elif d["protection_state"] != "trip":
                        in_trip.discard(ied)
                value = (d["position"], d["state_quality"], d["protection_state"], d["last_command_status"])
                if last.get(d["asset_id"]) != value and not args.silencioso:
                    log("M4-sim", f"{d['asset_id']}: posição={d['position']} qualidade={d['state_quality']} "
                                  f"proteção={d['protection_state']} comando={d['last_command_status']} "
                                  f"({d['last_command_id']})")
                last[d["asset_id"]] = value
    except KeyboardInterrupt:
        pass
    if out:
        out.close()
    log("M4-sim", f"contagens: {dict(counts)}")


if __name__ == "__main__":
    main()
