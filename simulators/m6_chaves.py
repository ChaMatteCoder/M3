"""Simulador do M6 em processo separado (bancada de simulação do memorial).

  python -m simulators.m6_chaves [--inicial closed] [--falha nenhuma] [--atraso-estado 0.3]
  python -m simulators.m6_chaves --config config/network.rede.json --escutar 0.0.0.0   (rede do grupo)

* Escuta a porta do M6 (5006), confere destino, ação absoluta e identidade do comando. Com
  --escutar 0.0.0.0, recebe também da rede (ex.: 200/1 do M2 real).
* Aceite e mudança de posição são eventos SEPARADOS, com atraso determinístico.
* Publica `switch_state` (heartbeat de 1 s) sempre com `feedback: simulated`.
* Cache de comandos (origem + ID, 60 s): repetição devolve a resposta sem reaplicar;
  mesmo ID com conteúdo divergente é conflito.
* Aviso de trip do M2 abre a chave vinculada à MU (atuação automática M2->M6) e, enquanto
  o trip estiver ativo, um FECHAR manual é rejeitado (arbitragem explícita do simulador).
* 200/1 e 200/2 do M2 (combinado em 05/12/2026): `comando` 1 abre o disjuntor `idAtivo`
  (DJ-01..DJ-03 -> Q1..Q3; DJ-MONTANTE abre todas as chaves do barramento), sem resposta.
  O M6 não recebe o FIM_EVENTO, então não guarda bloqueio: quem recusa o FECHAR é o M3.
  As falhas rejeitar, sem_estado e mudo também impedem essa abertura (para provocar o 50BF).
* Falhas injetáveis: rejeitar, sem_ack, sem_estado, tardio, divergente, mudo.
  Podem ser trocadas em execução pela porta de controle (padrão 53016), em JSON:
    {"controle":"falha","modo":"rejeitar","chave":"g1-q-001"}   {"controle":"posicao","chave":"g1-q-002","posicao":"open"}
    {"controle":"reiniciar"}   {"controle":"estado"}

Nada aqui representa contato físico: é software, e o retorno diz isso explicitamente.
"""
from __future__ import annotations

import argparse
import heapq
import json
import time
from typing import Any

from backend.adapters import canonical
from backend.adapters.strict_json import Reject, loads_strict

from .common import Sender, bind, load_catalog, load_network, log, recv, session_id

FAULTS = ("nenhuma", "rejeitar", "sem_ack", "sem_estado", "tardio", "divergente", "mudo")
TARGET = {"open": "open", "close": "closed"}


class M6Simulator:
    def __init__(self, network: dict[str, Any], catalog: dict[str, Any], initial: str = "closed",
                 fault: str = "nenhuma", ack_delay: float = 0.02, state_delay: float = 0.3,
                 late_delay: float = 3.0, heartbeat: float = 1.0, node_id: str = "g1-m6", quiet: bool = False) -> None:
        self.network = network
        self.node_id = node_id
        self.quiet = quiet
        self.initial = initial
        self.ack_delay, self.state_delay, self.late_delay, self.heartbeat = ack_delay, state_delay, late_delay, heartbeat
        self.switch_ids = [s["id"] for s in catalog["switches"] if s.get("producer_id", node_id) == node_id]
        asset_switch = {s["asset_id"]: s["id"] for s in catalog["switches"]}
        self.mu_switch = {m["id"]: asset_switch[m["asset_id"]] for m in catalog["mus"] if m["asset_id"] in asset_switch}
        self.default_fault = fault
        self.faults: dict[str, str] = {}
        self.sender = Sender(network)
        self.state_routes = network["fanout"].get("M6_switch_state", ["m3_local"])
        self.return_routes = network.get("command_return_routes", {})
        breakers = network.get("m6_disjuntores_m2", {})
        self.breakers: dict[str, list[str]] = {name: [sid] for name, sid in breakers.get("disjuntores", {}).items()}
        upstream = breakers.get("montante", {})
        if upstream.get("id"):
            self.breakers[upstream["id"]] = list(upstream.get("chaves", []))
        self.received: list[dict[str, Any]] = []
        self._timers: list[tuple[float, int, Any]] = []
        self._n = 0
        self.restart()

    # ------------------------------------------------------------------ base
    def say(self, text: str) -> None:
        if not self.quiet:
            log("M6-sim", text)

    def restart(self) -> None:
        """Reinício: nova sessão, posições iniciais, cache de comandos vazio."""
        self.session = session_id("m6") + f"{self._n % 100:02d}"
        self.env = canonical.EnvelopeFactory(6, self.node_id, self.session)
        self.position = {sid: self.initial for sid in self.switch_ids}
        self.cause: dict[str, str | None] = {sid: None for sid in self.switch_ids}
        self.trip: dict[str, bool] = {sid: False for sid in self.switch_ids}
        self.cache: dict[tuple[str, str], tuple[float, dict[str, Any], dict[str, Any]]] = {}
        self._timers.clear()
        self._next_heartbeat = 0.0
        self.say(f"sessão {self.session}; chaves {self.position}")

    def later(self, delay: float, fn) -> None:
        self._n += 1
        heapq.heappush(self._timers, (time.monotonic() + delay, self._n, fn))

    def fault_of(self, switch_id: str) -> str:
        return self.faults.get(switch_id, self.default_fault)

    def publish_state(self, switch_id: str, position: str | None = None, command_id: str | None = "cause") -> None:
        data = {"switch_id": switch_id, "position": position or self.position[switch_id],
                "observed_at": canonical.utc_now_text(), "feedback": "simulated",
                "command_id": self.cause[switch_id] if command_id == "cause" else command_id}
        self.sender.send(self.env.build("switch_state", data), self.state_routes)

    # -------------------------------------------------------------- comandos
    def on_command(self, env: dict[str, Any]) -> None:
        data = env["data"]
        switch_id, command_id, action = data["switch_id"], data["command_id"], data["action"]
        origin = env["node_id"]
        route = self.return_routes.get(origin)
        self.received.append({"t": time.time(), "origem": origin, **data})
        fault = self.fault_of(switch_id) if switch_id in self.position else "nenhuma"
        self.say(f"comando {command_id}: {action} {switch_id} de {origin} (falha={fault})")
        if fault == "mudo" or route is None:
            return

        def ack(status: str, reason: str | None, delay: float) -> dict[str, Any]:
            body = {"command_id": command_id, "switch_id": switch_id, "status": status, "reason": reason}
            self.later(delay, lambda: self.sender.send(self.env.build("command_ack", body), [route]))
            return body

        key = (origin, command_id)
        cached = self.cache.get(key)
        now = time.monotonic()
        if cached is not None and now - cached[0] <= 60.0:
            if cached[1] != data:
                ack("rejected", "conflito: mesmo command_id com conteúdo divergente", self.ack_delay)
            else:
                ack("duplicate", None, self.ack_delay)       # repete a resposta sem reaplicar a ação
            return
        if switch_id not in self.position:
            self.cache[key] = (now, data, ack("rejected", "chave desconhecida neste M6", self.ack_delay))
            return
        if fault == "rejeitar":
            self.cache[key] = (now, data, ack("rejected", "rejeição injetada pelo simulador", self.ack_delay))
            return
        if action == "close" and self.trip[switch_id]:
            self.cache[key] = (now, data, ack("rejected", "proteção atuada (trip ativo no M2)", self.ack_delay))
            return
        late = self.late_delay if fault == "tardio" else 0.0
        if fault != "sem_ack":
            self.cache[key] = (now, data, ack("accepted", None, self.ack_delay + late))
        else:
            self.cache[key] = (now, data, {})
        if fault == "sem_estado":
            return                                           # aceito, mas sem atuação nem estado correlacionado
        if fault == "divergente":
            opposite = "closed" if TARGET[action] == "open" else "open"
            self.later(self.state_delay, lambda: self.publish_state(switch_id, opposite, command_id))
        else:
            self.later(self.state_delay + late, lambda: self._apply(switch_id, TARGET[action], command_id))

    def _apply(self, switch_id: str, position: str, command_id: str | None, publish: bool = True) -> None:
        self.position[switch_id] = position
        self.cause[switch_id] = command_id
        self.say(f"{switch_id} -> {position} (causa: {command_id or 'externa/sem correlação'})")
        if publish:
            self.publish_state(switch_id)

    def on_protection(self, env: dict[str, Any]) -> None:
        data = env["data"]
        switch_id = self.mu_switch.get(data["mu_id"])
        if switch_id is None or switch_id not in self.position:
            return
        self.trip[switch_id] = data["state"] == "trip"
        if data["state"] == "trip" and self.position[switch_id] != "open":
            self.say(f"trip do M2 em {data['mu_id']}: abrindo {switch_id}")
            self.later(0.05, lambda: self._apply(switch_id, "open", None))

    def on_m2_trip(self, obj: dict[str, Any]) -> None:
        """200/1 (disjuntor da MU) e 200/2 (retaguarda): abrir em menos de 10 ms, sem confirmação ao M2."""
        asset, uri = obj.get("idAtivo"), obj.get("URI")
        if obj.get("comando") != 1:
            self.say(f"{uri} ignorado: comando {obj.get('comando')!r} (só 1 = abrir)")
            return
        switches = self.breakers.get(asset)
        if not switches:
            self.say(f"{uri} ignorado: disjuntor {asset!r} sem vínculo")
            return
        for switch_id in switches:
            if switch_id not in self.position:
                continue
            if self.fault_of(switch_id) in ("rejeitar", "sem_estado", "mudo"):
                self.say(f"{uri} {asset}: {switch_id} não abriu (falha injetada {self.fault_of(switch_id)})")
                continue
            if self.position[switch_id] != "open":
                self.say(f"{uri} {asset}: abrindo {switch_id}")
                self.later(0.005, lambda sid=switch_id: self._apply(sid, "open", None))

    def on_control(self, obj: dict[str, Any]) -> dict[str, Any]:
        kind = obj.get("controle")
        if kind == "falha" and obj.get("modo") in FAULTS:
            if obj.get("chave"):
                self.faults[obj["chave"]] = obj["modo"]
            else:
                self.default_fault, self.faults = obj["modo"], {}
            self.say(f"falha injetada: {obj.get('chave') or 'todas'} = {obj['modo']}")
        elif kind == "posicao" and obj.get("chave") in self.position and obj.get("posicao") in ("open", "closed"):
            self._apply(obj["chave"], obj["posicao"], None)      # mudança externa, sem comando do M3
        elif kind == "reiniciar":
            self.restart()
        return {"sessao": self.session, "posicoes": self.position, "falha": self.default_fault,
                "falhas": self.faults, "comandos_recebidos": self.received[-50:]}

    # ------------------------------------------------------------------ laço
    def handle(self, data: bytes) -> None:
        try:
            obj = loads_strict(data)
            if obj.get("URI") in ("200/1", "200/2"):
                self.on_m2_trip(obj)
                return
            env = canonical.validate(obj)
        except Reject as exc:
            self.say(f"entrada rejeitada: {exc}")
            return
        if env["type"] == "command":
            self.on_command(env)
        elif env["type"] == "protection":
            self.on_protection(env)

    def step(self) -> None:
        now = time.monotonic()
        while self._timers and self._timers[0][0] <= now:
            heapq.heappop(self._timers)[2]()
        if now >= self._next_heartbeat:
            self._next_heartbeat = now + self.heartbeat
            for switch_id in self.switch_ids:
                if self.fault_of(switch_id) != "mudo":
                    self.publish_state(switch_id)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=None)
    parser.add_argument("--inicial", choices=("open", "closed"), default="closed")
    parser.add_argument("--falha", choices=FAULTS, default="nenhuma")
    parser.add_argument("--atraso-ack", type=float, default=0.02)
    parser.add_argument("--atraso-estado", type=float, default=0.3)
    parser.add_argument("--atraso-tardio", type=float, default=3.0)
    parser.add_argument("--heartbeat", type=float, default=1.0)
    parser.add_argument("--porta-controle", type=int, default=53016)
    parser.add_argument("--duracao", type=float, default=0.0, help="encerra após N segundos (0 = até Ctrl+C)")
    parser.add_argument("--silencioso", action="store_true")
    parser.add_argument("--excluir", default="", help="chaves que este simulador não controla (ex.: g1-q-001)")
    parser.add_argument("--escutar", default="", metavar="HOST",
                        help="endereço local de escuta (padrão: o da rota m6_local); 0.0.0.0 recebe da rede")
    args = parser.parse_args()
    network = load_network(args.config)
    route = dict(network["routes"]["m6_local"])
    if args.escutar:
        route["host"] = args.escutar
    sim = M6Simulator(network, load_catalog(network, args.config), args.inicial, args.falha, args.atraso_ack,
                      args.atraso_estado, args.atraso_tardio, args.heartbeat, quiet=args.silencioso)
    for excluded in filter(None, args.excluir.split(",")):                # chave atendida por outro atuador
        if excluded in sim.position:
            sim.switch_ids.remove(excluded)
            for table in (sim.position, sim.cause, sim.trip):
                table.pop(excluded, None)
    sock = bind(route["host"], int(route["port"]), timeout=0.01)
    control = bind("127.0.0.1", args.porta_controle, timeout=0.0)
    sim.say(f"escutando {route['host']}:{route['port']} (controle 127.0.0.1:{args.porta_controle}); feedback SIMULADO")
    end = time.monotonic() + args.duracao if args.duracao else None
    try:
        while end is None or time.monotonic() < end:
            packet = recv(sock)
            if packet:
                sim.handle(packet[0])
            ctl = recv(control)
            if ctl:
                try:
                    reply = sim.on_control(json.loads(ctl[0].decode("utf-8")))
                    control.sendto(json.dumps(reply).encode("utf-8"), ctl[1])
                except (ValueError, OSError):
                    pass
            sim.step()
    except KeyboardInterrupt:
        pass
    sim.say("encerrado")


if __name__ == "__main__":
    main()
