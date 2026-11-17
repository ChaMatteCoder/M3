"""Simulador do M2: avisos de proteção, recursos por URI e parametrização 100/11.

  python -m simulators.m2_protecao [--pickup 100] [--param-modo ok]

* Escuta a porta do M2 (53002): recebe medições canônicas do M1 e solicitações 100/11 do M3.
* Proteção didática: se a corrente RMS de qualquer fase passar do pickup_F50 da MU, emite
  `protection` trip (canônico) para M3/M4/M6 e o recurso 200/3; ao voltar, emite normal.
  A lógica real ANSI 50/51 pertence ao M2 de verdade — isto é só um gerador de estímulos.
* 100/11: aplica o parâmetro e responde ao M3 com o mesmo objeto e reconhecimento=true
  (convenção candidata, IC-06). Modos: ok | divergente | silencio | tardio.
* MU muda por mais de 2 s: emite diagnóstico 200/4 TIMEOUT_REDE_WDT (uma vez por silêncio).
"""
from __future__ import annotations

import argparse
import json
import time
from typing import Any

from backend.adapters import canonical
from backend.adapters.strict_json import Reject, loads_strict

from .common import Sender, bind, load_network, log, recv, session_id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=None)
    parser.add_argument("--pickup", type=float, default=100.0, help="pickup_F50 inicial de todas as MUs (A)")
    parser.add_argument("--param-modo", choices=("ok", "divergente", "silencio", "tardio"), default="ok")
    parser.add_argument("--atraso-tardio", type=float, default=2.5)
    parser.add_argument("--duracao", type=float, default=0.0)
    parser.add_argument("--silencioso", action="store_true")
    args = parser.parse_args()

    network = load_network(args.config)
    route = network["routes"]["m2_local"]
    sock = bind(route["host"], int(route["port"]), timeout=0.02)
    sender = Sender(network)
    env = canonical.EnvelopeFactory(2, "g1-m2", session_id("m2"))
    fanout = network["fanout"]["M2"]
    m2_ids = {mu: int(k) for k, mu in network.get("m2", {}).get("mu_ids", {}).items()}
    mu_of = {v: k for k, v in m2_ids.items()}
    params: dict[str, dict[str, float]] = {}
    tripped: dict[str, bool] = {}
    last_seen: dict[str, float] = {}
    wdt_reported: set[str] = set()
    pending: list[tuple[float, dict[str, Any]]] = []

    def say(text: str) -> None:
        if not args.silencioso:
            log("M2-sim", text)

    def publish(mu_id: str, state: str) -> None:
        now = canonical.utc_now_text()
        sender.send(env.build("protection", {"mu_id": mu_id, "protection_id": f"f50-{mu_id}", "function": 50,
                                              "state": state, "observed_at": now}), fanout)
        if mu_id in m2_ids:
            sender.send({"URI": "200/3", "idMU": m2_ids[mu_id], "timeStamping": now,
                         "tipoEvento": "INICIO_EVENTO" if state == "trip" else "FIM_EVENTO",
                         "descricao": f"ANSI 50 {'atuada' if state == 'trip' else 'normalizada'} (simulador M2)"},
                        ["m3_local"])
        say(f"proteção {mu_id}: {state}")

    say(f"escutando {route['host']}:{route['port']}; pickup inicial {args.pickup} A; 100/11 modo {args.param_modo}")
    start = time.monotonic()
    try:
        while not args.duracao or time.monotonic() - start < args.duracao:
            packet = recv(sock)
            now = time.monotonic()
            if packet:
                try:
                    obj = loads_strict(packet[0])
                except Reject:
                    obj = None
                if obj and obj.get("URI") == "100/11":
                    mu_id = mu_of.get(obj.get("idMU"))
                    say(f"100/11 recebido: idMU {obj.get('idMU')} {obj.get('parametro')} = {obj.get('valor')}")
                    if mu_id and isinstance(obj.get("valor"), (int, float)) and args.param_modo != "silencio":
                        params.setdefault(mu_id, {})[obj["parametro"]] = float(obj["valor"])
                        answer = dict(obj, reconhecimento=True)
                        if args.param_modo == "divergente":
                            answer["valor"] = float(obj["valor"]) + 1.0
                        pending.append((now + (args.atraso_tardio if args.param_modo == "tardio" else 0.05), answer))
                elif obj and "protocol" in obj:
                    try:
                        msg = canonical.validate(obj)
                    except Reject:
                        msg = None
                    if msg and msg["type"] == "measurement":
                        mu_id = msg["data"]["mu_id"]
                        last_seen[mu_id] = now
                        wdt_reported.discard(mu_id)
                        pickup = params.get(mu_id, {}).get("pickup_F50", args.pickup)
                        over = any(value > pickup for _ch, value in msg["data"]["samples"])
                        if over != tripped.get(mu_id, False):
                            tripped[mu_id] = over
                            publish(mu_id, "trip" if over else "normal")
            while pending and pending[0][0] <= now:
                sender.send(pending.pop(0)[1], ["m3_local"])
            for mu_id, seen in list(last_seen.items()):
                if now - seen > 2.0 and mu_id not in wdt_reported and mu_id in m2_ids:
                    wdt_reported.add(mu_id)
                    sender.send({"URI": "200/4", "idMU": m2_ids[mu_id], "timeStamping": canonical.utc_now_text(),
                                 "codigoErro": "TIMEOUT_REDE_WDT",
                                 "descricao": "Perda de visibilidade da MU (simulador M2).", "estadoSistema": "E5"},
                                ["m3_local"])
                    say(f"diagnóstico 200/4: {mu_id} sem medições")
    except KeyboardInterrupt:
        pass
    say("encerrado; parâmetros aplicados: " + json.dumps(params))


if __name__ == "__main__":
    main()
