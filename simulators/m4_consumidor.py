"""Consumidor/validador M4 de teste: recebe e valida o que M1/M2/M3 publicam na porta do M4.

  python -m simulators.m4_consumidor [--log evidencias/m4.jsonl]

Confere cada `supervisor_state` do M3 contra o contrato (campos, IDs, tipos) e
mostra as mudanças por ativo. É um validador de interface (VI-04): o motor de
avaliação de condições pertence ao M4 real.
"""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter

from backend.adapters import canonical
from backend.adapters.strict_json import Reject, loads_strict

from .common import bind, load_network, log, recv


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=None)
    parser.add_argument("--log", default="", help="grava cada mensagem válida em JSON Lines")
    parser.add_argument("--duracao", type=float, default=0.0)
    parser.add_argument("--silencioso", action="store_true")
    args = parser.parse_args()
    network = load_network(args.config)
    route = network["routes"]["m4_local"]
    sock = bind(route["host"], int(route["port"]), timeout=0.1)
    counts: Counter = Counter()
    last: dict[str, tuple] = {}
    out = open(args.log, "a", encoding="utf-8") if args.log else None
    if not args.silencioso:
        log("M4-sim", f"escutando {route['host']}:{route['port']}")
    start = time.monotonic()
    try:
        while not args.duracao or time.monotonic() - start < args.duracao:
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
