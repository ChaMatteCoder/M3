"""Simulador determinístico do papel M1: MUs que enviam correntes RMS (SCTR-JSON 1.0).

Exemplo (3 MUs a 10 mensagens/s, 10/20/30 A como no caso VD-01):
    python -m simulators.m1_mu --mus 3 --rate 10

Os dados são sintéticos; evidência obtida com este simulador não é ensaio físico.
"""
from __future__ import annotations

import argparse
import json
import math
import socket
import time
from datetime import datetime, timezone


def build_message(mu_id: str, session: str, sequence: int, values: dict[str, float],
                  clock: bool = True) -> dict:
    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return {
        "protocol": "sctr-json", "version": "1.0", "type": "measurement",
        "message_id": f"{mu_id}-{session}-{sequence:06d}",
        "source": {"module": 1, "node_id": mu_id, "session_id": session},
        "sequence": sequence,
        "sent_at": now if clock else None,
        "data": {
            "mu_id": mu_id,
            "measured_at": now if clock else None,
            "samples": [{"channel": ch, "quantity": "current_rms", "value": round(v, 3), "unit": "A"}
                        for ch, v in values.items()],
        },
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=53003, help="porta UDP do M3")
    p.add_argument("--mus", type=int, default=3, help="quantidade de MUs simuladas")
    p.add_argument("--start-index", type=int, default=1)
    p.add_argument("--prefix", default="g1-mu-")
    p.add_argument("--rate", type=float, default=10.0, help="mensagens/s por MU")
    p.add_argument("--base", type=float, default=10.0, help="RMS de referência em A (MU k = k*base)")
    p.add_argument("--ripple", type=float, default=0.5, help="oscilação lenta em A (0 = constante)")
    p.add_argument("--channels", default="ABC")
    p.add_argument("--no-clock", action="store_true", help="envia sent_at/measured_at nulos")
    p.add_argument("--duration", type=float, default=0.0, help="segundos (0 = até Ctrl+C)")
    args = p.parse_args()

    session = f"boot{int(time.time()) % 0xFFFFFF:06x}"
    ids = [f"{args.prefix}{i:03d}" for i in range(args.start_index, args.start_index + args.mus)]
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    period, start, sequence = 1.0 / args.rate, time.monotonic(), 0
    print(f"{len(ids)} MU(s) -> {args.host}:{args.port} a {args.rate} msg/s (sessão {session})")
    try:
        while not args.duration or time.monotonic() - start < args.duration:
            sequence += 1
            elapsed = time.monotonic() - start
            for k, mu_id in enumerate(ids, start=args.start_index):
                values = {ch: k * args.base + args.ripple * math.sin(elapsed / 3 + n * 2.094)
                          for n, ch in enumerate(args.channels)}
                payload = json.dumps(build_message(mu_id, session, sequence, values, not args.no_clock))
                sock.sendto(payload.encode("utf-8"), (args.host, args.port))
            time.sleep(max(0.0, start + sequence * period - time.monotonic()))
    except KeyboardInterrupt:
        pass
    print(f"encerrado após {sequence} ciclos")


if __name__ == "__main__":
    main()
