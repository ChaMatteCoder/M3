"""Simulador do M2: proteção ANSI 50/51 didática, recursos por URI e parametrização 100/11.

  python -m simulators.m2_protecao [--pickup 100] [--pickup-51 80] [--param-modo ok]

Segue o que foi combinado com o M2 em 05/12/2026 (docs/INTEGRACAO_M2.md):

* Escuta a porta do M2 (53002): recebe medições canônicas do M1 simulado e pedidos 100/11 do M3.
* 50: corrente acima do pickup_F50 -> 200/3 INICIO_CURTO_50. 51: acima do pickup_F51 pelo tempo da
  curva IEC (dial_F51, tipo_curva) -> 200/3 INICIO_CURTO_51. Nos dois casos, 200/1 ao M6 (DJ-xx).
* Corrente abaixo do pickup_F51 depois do trip (e da retenção) -> 200/3 FIM_EVENTO.
* Corrente que não cai depois do trip -> 200/4 FALHA_MECANICA_50BF e 200/2 ao DJ-MONTANTE.
* MU sem pacotes -> 200/4 TIMEOUT_REDE_WDT; se voltar, 200/3 MU_RESTABELECIDA; se ficar 10 s
  calada, 200/3 MU_REMOVIDA.
* 100/11: aplica e responde com o mesmo objeto e reconhecimento=true. Valor recusado (regra
  pickup_F50 > pickup_F51, tipo_curva fora de 0..3, MU desconhecida) fica sem resposta.
  Modos: ok | divergente | silencio | tardio.

É um gerador de estímulos para testar o M3: a lógica de proteção de verdade pertence ao M2.
Os tempos de 50BF e de watchdog são mais longos que os do M2 real (100 ms e 300 ms) porque o M1
simulado só percebe a chave aberta a cada 250 ms.
"""
from __future__ import annotations

import argparse
import json
import time
from typing import Any

from backend.adapters import canonical
from backend.adapters.strict_json import Reject, loads_strict

from .common import Sender, bind, load_network, log, recv, session_id

# IEC 60255: t = dial * k / ((I/Is)^a - 1)
CURVES = {0: (0.14, 0.02), 1: (13.5, 1.0), 2: (80.0, 2.0), 3: (120.0, 1.0)}


def curve_time(current: float, pickup: float, dial: float, curve: int) -> float:
    k, a = CURVES.get(curve, CURVES[0])
    ratio = current / pickup
    return float("inf") if ratio <= 1.0 else dial * k / (ratio ** a - 1.0)


def accept_parameter(name: str, value: Any, current: dict[str, float]) -> float | None:
    """Regras do M2 para o 100/11. None = recusado (o M2 não responde)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if name == "pickup_F50":
        return value if value > 0 and value > current["pickup_F51"] else None
    if name == "pickup_F51":
        return value if 0 < value < current["pickup_F50"] else None
    if name == "dial_F51":
        return value if value > 0 else None
    if name == "tipo_curva":
        return value if value == int(value) and int(value) in CURVES else None
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=None)
    parser.add_argument("--pickup", type=float, default=100.0, help="pickup_F50 inicial de todas as MUs (A)")
    parser.add_argument("--pickup-51", type=float, default=80.0, help="pickup_F51 inicial de todas as MUs (A)")
    parser.add_argument("--dial", type=float, default=0.05, help="dial_F51 inicial")
    parser.add_argument("--curva", type=int, choices=sorted(CURVES), default=0, help="tipo_curva inicial (0 NI, 1 MI, 2 EI, 3 LI)")
    parser.add_argument("--param-modo", choices=("ok", "divergente", "silencio", "tardio"), default="ok")
    parser.add_argument("--atraso-tardio", type=float, default=2.5)
    parser.add_argument("--retencao-trip", type=float, default=3.0,
                        help="tempo mínimo (s) entre o trip e o FIM_EVENTO (modelo de bancada)")
    parser.add_argument("--tempo-50bf", type=float, default=1.0,
                        help="tempo (s) sem queda de corrente depois do trip até o 50BF (M2 real: 0,1 s)")
    parser.add_argument("--wdt", type=float, default=2.0, help="tempo (s) sem pacotes até o TIMEOUT_REDE_WDT (M2 real: 0,3 s)")
    parser.add_argument("--remocao", type=float, default=10.0, help="tempo (s) sem pacotes até o MU_REMOVIDA")
    parser.add_argument("--canonico", action="store_true",
                        help="também envia a mensagem canônica `protection` (o M2 real não envia)")
    parser.add_argument("--tr06-mu", default="", metavar="MU=ID",
                        help="também envia TRIP 101/1 ao atuador TR-06 (ex.: g1-mu-001=MU-01)")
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
    upstream = network.get("m6_disjuntores_m2", {}).get("montante", {}).get("id", "DJ-MONTANTE")
    tr06_mu = dict(item.split("=", 1) for item in args.tr06_mu.split(",") if "=" in item)
    defaults = {"pickup_F50": args.pickup, "pickup_F51": args.pickup_51, "dial_F51": args.dial,
                "tipo_curva": float(args.curva)}
    params: dict[str, dict[str, float]] = {}
    trip: dict[str, dict[str, Any]] = {}            # MU em trip: função, instante, 50BF já enviado
    over51: dict[str, float] = {}                   # início da sobrecorrente entre os pickups
    last_seen: dict[str, float] = {}
    wdt_reported: set[str] = set()
    removed: set[str] = set()
    tr06_events: dict[str, int] = {}
    pending: list[tuple[float, dict[str, Any]]] = []

    def say(text: str) -> None:
        if not args.silencioso:
            log("M2-sim", text)

    def of(mu_id: str) -> dict[str, float]:
        return params.setdefault(mu_id, dict(defaults))

    def to_m3(obj: dict[str, Any]) -> None:
        sender.send(obj, ["m3_local"])

    def event(mu_id: str, kind: str, text: str) -> None:
        to_m3({"URI": "200/3", "idMU": m2_ids[mu_id], "timeStamping": canonical.utc_now_text(),
               "tipoEvento": kind, "descricao": text})

    def failure(mu_id: str, code: str, text: str, state: str) -> None:
        to_m3({"URI": "200/4", "idMU": m2_ids[mu_id], "timeStamping": canonical.utc_now_text(),
               "codigoErro": code, "descricao": text, "estadoSistema": state})

    def legacy(mu_id: str, function: int, state: str) -> None:
        if args.canonico:
            sender.send(env.build("protection", {"mu_id": mu_id, "protection_id": f"f{function}-{mu_id}",
                                                  "function": function, "state": state,
                                                  "observed_at": canonical.utc_now_text()}), fanout)
        if mu_id in tr06_mu and "m6_tr06" in sender.routes:
            tr06_events[mu_id] = tr06_events.get(mu_id, 0) + (1 if state == "trip" else 0)
            message = {"tipo": "TRIP", "idEvento": tr06_events[mu_id], "idMU": tr06_mu[mu_id], "funcao": function,
                       "fases": ["A"], "estado": "INICIO" if state == "trip" else "FIM",
                       "timestampMs": int(time.monotonic() * 1000)}
            for _ in range(3):                         # rajada de redundância, como no TR-06
                sender.send(message, ["m6_tr06"])

    def start_trip(mu_id: str, function: int, current: float, now: float) -> None:
        trip[mu_id] = {"funcao": function, "desde": now, "bf": False}
        over51.pop(mu_id, None)
        event(mu_id, f"INICIO_CURTO_{function}", f"ANSI {function} atuada, {current:.2f} A (simulador M2)".replace(".", ","))
        id_mu = m2_ids[mu_id]
        sender.send({"URI": "200/1", "idMU": id_mu, "idAtivo": f"DJ-{id_mu:02d}", "timeStamping": canonical.utc_now_text(),
                     "funcaoAtuada": f"F{function}", "correnteTrip": round(current, 2), "comando": 1}, ["m6_local"])
        legacy(mu_id, function, "trip")
        say(f"{mu_id}: trip ANSI {function} com {current:.2f} A -> 200/3 e 200/1 DJ-{id_mu:02d}")

    def end_trip(mu_id: str) -> None:
        state = trip.pop(mu_id)
        event(mu_id, "FIM_EVENTO", "Corrente extinta depois do trip (simulador M2)")
        legacy(mu_id, state["funcao"], "normal")
        say(f"{mu_id}: FIM_EVENTO")

    def on_measurement(mu_id: str, current: float, now: float) -> None:
        if mu_id in wdt_reported and mu_id not in removed:
            event(mu_id, "MU_RESTABELECIDA", "MU voltou a mandar pacotes (simulador M2)")
            say(f"{mu_id}: MU_RESTABELECIDA")
        wdt_reported.discard(mu_id)
        removed.discard(mu_id)
        last_seen[mu_id] = now
        p = of(mu_id)
        state = trip.get(mu_id)
        if state is not None:
            if current <= p["pickup_F51"]:
                if now - state["desde"] >= args.retencao_trip:
                    end_trip(mu_id)
            elif not state["bf"] and now - state["desde"] >= args.tempo_50bf:
                state["bf"] = True
                failure(mu_id, "FALHA_MECANICA_50BF", f"Disjuntor DJ-{m2_ids[mu_id]:02d} não abriu (simulador M2)",
                        "E6 - Falha de disjuntor")
                sender.send({"URI": "200/2", "idMU": m2_ids[mu_id], "idAtivo": upstream,
                             "timeStamping": canonical.utc_now_text(),
                             "motivoFalha": f"Disjuntor DJ-{m2_ids[mu_id]:02d} não abriu", "comando": 1}, ["m6_local"])
                say(f"{mu_id}: 50BF -> 200/4 e 200/2 {upstream}")
            return
        if current > p["pickup_F50"]:
            start_trip(mu_id, 50, current, now)
        elif current > p["pickup_F51"]:
            since = over51.setdefault(mu_id, now)
            if now - since >= curve_time(current, p["pickup_F51"], p["dial_F51"], int(p["tipo_curva"])):
                start_trip(mu_id, 51, current, now)
        else:
            over51.pop(mu_id, None)

    def on_parameter(obj: dict[str, Any], now: float) -> None:
        if obj.get("reconhecimento") is True:
            return                                     # o M2 ignora 100/11 já reconhecido
        mu_id = mu_of.get(obj.get("idMU"))
        name, value = obj.get("parametro"), obj.get("valor")
        say(f"100/11 recebido: idMU {obj.get('idMU')} {name} = {value}")
        if mu_id is None:
            say("  descartado: MU ainda desconhecida")
            return
        applied = accept_parameter(name, value, of(mu_id))
        if applied is None:
            say("  recusado pelas regras do M2: sem resposta")
            return
        if args.param_modo == "silencio":
            return
        of(mu_id)[name] = applied
        answer = dict(obj, reconhecimento=True)
        if args.param_modo == "divergente":
            answer["valor"] = float(value) + 1.0
        pending.append((now + (args.atraso_tardio if args.param_modo == "tardio" else 0.05), answer))

    say(f"escutando {route['host']}:{route['port']}; pickups 50/51 {args.pickup}/{args.pickup_51} A, dial {args.dial}, "
        f"curva {args.curva}; 100/11 modo {args.param_modo}")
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
                    on_parameter(obj, now)
                elif obj and "protocol" in obj:
                    try:
                        msg = canonical.validate(obj)
                    except Reject:
                        msg = None
                    if msg and msg["type"] == "measurement" and msg["data"]["mu_id"] in m2_ids:
                        values = [s["value"] if isinstance(s, dict) else s[1] for s in msg["data"]["samples"]]
                        on_measurement(msg["data"]["mu_id"], max(values, default=0.0), now)
            while pending and pending[0][0] <= now:
                to_m3(pending.pop(0)[1])
            for mu_id, seen in list(last_seen.items()):
                if now - seen > args.wdt and mu_id not in wdt_reported:
                    wdt_reported.add(mu_id)
                    failure(mu_id, "TIMEOUT_REDE_WDT", f"MU {m2_ids[mu_id]} sem pacotes (simulador M2)", "E5 - Erro de rede")
                    say(f"{mu_id}: TIMEOUT_REDE_WDT")
                if now - seen > args.remocao and mu_id not in removed:
                    removed.add(mu_id)
                    trip.pop(mu_id, None)
                    event(mu_id, "MU_REMOVIDA", f"MU {m2_ids[mu_id]} encerrada depois de {args.remocao:g} s sem pacotes")
                    say(f"{mu_id}: MU_REMOVIDA")
    except KeyboardInterrupt:
        pass
    say("encerrado; parâmetros aplicados: " + json.dumps(params))


if __name__ == "__main__":
    main()
