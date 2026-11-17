"""Custo de CPU por parte CEP no caminho do produto (sem rede): recepção -> parse -> montagem -> aplicação.

  .venv\\Scripts\\python.exe scripts\\perfil_cep.py [--perfil]
"""
from __future__ import annotations

import argparse
import cProfile
import json
import pstats
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.application.coordinator import Coordinator  # noqa: E402
from backend.settings import load_settings  # noqa: E402
from simulators.cep_codec import alarm_message, houses_grid, split_parts  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--perfil", action="store_true")
    ap.add_argument("--versoes", type=int, default=300)
    args = ap.parse_args()
    coord = Coordinator(load_settings(session_id="perf"))
    coord.start()
    houses = houses_grid(1000, 1, -18.92, -48.28)
    datagrams = []
    for n in range(args.versoes):
        msg = alarm_message("sessao-perf", 1 + n % 50, 10 + n, houses, tipo="ATUALIZACAO_CEP",
                            timestamp="2026-11-17T18:00:00Z")
        datagrams += [json.dumps(p, separators=(",", ":")).encode() for p in split_parts(msg)]
    addr = ("127.0.0.1", 5000)

    def run():
        for i, d in enumerate(datagrams):
            coord.on_cep(d, addr)
            if i % 64 == 0:
                coord.process(10000)
        coord.process(10000)

    t0 = time.perf_counter()
    if args.perfil:
        prof = cProfile.Profile()
        prof.runcall(run)
        pstats.Stats(prof).sort_stats("cumulative").print_stats(18)
    else:
        run()
    dt = time.perf_counter() - t0
    per = dt / len(datagrams) * 1e6
    print(f"{len(datagrams)} partes em {dt:.2f} s -> {per:.1f} us/parte -> capacidade de um núcleo ~{1e6 / per:.0f} partes/s")
    print("versões completas:", coord.cep_stats["versoes_completas"], "rejeições:", dict(coord.reject_codes))


if __name__ == "__main__":
    main()
