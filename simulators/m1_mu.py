"""Fontes sintéticas M1: MUs enviando correntes RMS.

  python -m simulators.m1_mu --mus 3 --hz 20                      (contrato canônico SCTR-JSON)
  python -m simulators.m1_mu --perfil heitor --mus 1              (JSON achatado do M1, porta 53001)
  python -m simulators.m1_mu --perfil ma --mus 1                  (perfil externo declarativo em mA)
  python -m simulators.m1_mu --ids g2-mu-099 --invalida-primeiro  (MU nova durante a execução)

Valores de referência por MU: 10 A, 20 A, 30 A, ... no canal A; B = A + 0,5; C = A + 1,0,
com ondulação lenta opcional. São valores RMS declarados, não forma de onda instantânea.
"""
from __future__ import annotations

import argparse
import json
import math
import socket
import time
from typing import Any

from backend.adapters import canonical

from .common import load_network, log, session_id, wire


def build_sources(args, network: dict[str, Any]) -> list[dict[str, Any]]:
    ids = args.ids.split(",") if args.ids else [f"{args.prefixo}-mu-{i:03d}" for i in range(1, args.mus + 1)]
    bases = [float(x) for x in args.valores.split(",")] if args.valores else []
    sources = []
    for index, mu_id in enumerate(ids):
        base = bases[index] if index < len(bases) else 10.0 * (index + 1)
        sources.append({"id": mu_id, "idmu": index + 1, "base": base, "env": canonical.EnvelopeFactory(1, mu_id, args.sessao),
                        "sock": socket.socket(socket.AF_INET, socket.SOCK_DGRAM), "counter": 18_000_000 + index,
                        "sent": 0})
    return sources


def values(source: dict[str, Any], phases: str, t: float, ripple: float) -> dict[str, float]:
    wave = 1.0 + ripple * math.sin(2 * math.pi * t / 20.0 + source["base"])
    offsets = {"A": 0.0, "B": 0.5, "C": 1.0}
    return {ch: round((source["base"] + offsets[ch]) * wave, 3) for ch in phases}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=None)
    parser.add_argument("--mus", type=int, default=3)
    parser.add_argument("--ids", default="", help="lista de IDs separada por vírgula (substitui --mus)")
    parser.add_argument("--prefixo", default="g1")
    parser.add_argument("--valores", default="", help="corrente base por MU, em ampere (ex.: 10,20,30)")
    parser.add_argument("--fases", default="ABC")
    parser.add_argument("--hz", type=float, default=20.0, help="mensagens por segundo por MU")
    parser.add_argument("--ondulacao", type=float, default=0.05, help="variação relativa lenta (0 = valor fixo)")
    parser.add_argument("--perfil", choices=("canonico", "heitor", "ma"), default="canonico")
    parser.add_argument("--destinos", default="", help="rotas separadas por vírgula (padrão: fan-out M1 da configuração)")
    parser.add_argument("--sessao", default=session_id("mu"))
    parser.add_argument("--invalida-primeiro", action="store_true", help="envia uma mensagem inválida antes da primeira válida")
    parser.add_argument("--atraso", type=float, default=0.0, help="espera inicial em segundos")
    parser.add_argument("--duracao", type=float, default=0.0, help="0 = até Ctrl+C")
    parser.add_argument("--seguir-chaves", type=int, default=0, metavar="PORTA",
                        help="consulta o M6 simulado nessa porta de controle (ex.: 53016): chave aberta => corrente 0 A")
    parser.add_argument("--seguir-tr06", default="", metavar="PORTA:CHAVE",
                        help="também consulta um atuador TR-06 simulado (ex.: 53026:g1-q-001)")
    parser.add_argument("--silencioso", action="store_true")
    args = parser.parse_args()

    network = load_network(args.config)
    sources = build_sources(args, network)
    # Modelo da bancada simulada: MU -> chave do mesmo ativo (catálogo). Só vale para o simulador.
    mu_switch: dict[str, str] = {}
    open_switches: set[str] = set()
    control = None
    if args.seguir_chaves or args.seguir_tr06:
        from .common import load_catalog
        catalog = load_catalog(network, args.config)
        by_asset = {s["asset_id"]: s["id"] for s in catalog["switches"]}
        mu_switch = {m["id"]: by_asset[m["asset_id"]] for m in catalog["mus"] if m["asset_id"] in by_asset}
        control = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        control.settimeout(0.05)
    next_poll = 0.0

    def ask(port: int) -> dict | None:
        try:
            control.sendto(b'{"controle":"estado"}', ("127.0.0.1", port))
            return json.loads(control.recvfrom(65535)[0].decode("utf-8"))
        except (OSError, ValueError):
            return None                            # simulador ausente: mantém o último estado conhecido

    def poll_switches() -> None:
        if args.seguir_chaves:
            reply = ask(args.seguir_chaves)
            if reply is not None:
                for k, v in reply.get("posicoes", {}).items():
                    (open_switches.add if v == "open" else open_switches.discard)(k)
        if args.seguir_tr06:
            port, _, switch = args.seguir_tr06.partition(":")
            reply = ask(int(port))
            if reply is not None:
                (open_switches.add if reply.get("estado") != "FECHADA" else open_switches.discard)(switch)
    if args.perfil == "heitor":
        bind_cfg = network["m1_heitor"]["bind"]
        targets = [(bind_cfg["host"], int(bind_cfg["port"]))]
    elif args.perfil == "ma":
        bind_cfg = network["external_endpoints"][0]["bind"]
        targets = [(bind_cfg["host"], int(bind_cfg["port"]))]
    else:
        names = args.destinos.split(",") if args.destinos else network["fanout"]["M1"]
        targets = [(network["routes"][n]["host"], int(network["routes"][n]["port"])) for n in names]
    if args.atraso:
        time.sleep(args.atraso)
    if not args.silencioso:
        log("M1-sim", f"{len(sources)} MU(s) {[s['id'] for s in sources]} a {args.hz} msg/s, perfil {args.perfil}, "
                      f"destinos {targets}")

    def send(source: dict[str, Any], payload: bytes) -> None:
        for target in targets:
            try:
                source["sock"].sendto(payload, target)
            except OSError:
                pass
        source["sent"] += 1

    if args.invalida_primeiro:
        for source in sources:
            bad = source["env"].build("measurement", {"measured_at": None, "samples": []})   # sem mu_id e sem amostras
            send(source, wire(bad))
    period = 1.0 / args.hz
    start = time.monotonic()
    next_t = start
    try:
        while not args.duracao or time.monotonic() - start < args.duracao:
            t = time.monotonic() - start
            if control is not None and t >= next_poll:
                next_poll = t + 0.25
                poll_switches()
            for source in sources:
                vals = values(source, args.fases, t, args.ondulacao)
                if mu_switch.get(source["id"]) in open_switches:
                    vals = {ch: 0.0 for ch in vals}  # carga desligada: zero é medição válida
                if args.perfil == "canonico":
                    now = canonical.utc_now_text()
                    msg = source["env"].build("measurement", {
                        "mu_id": source["id"], "measured_at": now,
                        "samples": [{"channel": ch, "quantity": "current_rms", "value": v, "unit": "A"}
                                    for ch, v in vals.items()]}, sent_at=now)
                elif args.perfil == "heitor":
                    source["counter"] += int(period * 1000)
                    source["seq"] = source.get("seq", 0) + 1
                    msg = {"URI": "99/1", "idMU": source["idmu"], "seq": source["seq"], "timestamp": source["counter"]}
                    msg.update({f"rms_fase_{ch.lower()}": v for ch, v in vals.items()})
                    msg["pickup_ativo"] = False
                else:
                    msg = {"relay": "rele-01", "timestamp": canonical.utc_now_text(),
                           "currents_rms_ma": {ch.lower(): round(v * 1000) for ch, v in vals.items()}}
                send(source, wire(msg))
            next_t += period
            delay = next_t - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                next_t = time.monotonic()       # atraso do emissor: não acumular rajada de recuperação
    except KeyboardInterrupt:
        pass
    if not args.silencioso:
        log("M1-sim", "enviadas: " + ", ".join(f"{s['id']}={s['sent']}" for s in sources))


if __name__ == "__main__":
    main()
