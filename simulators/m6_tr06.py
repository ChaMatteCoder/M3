"""Simulador de um atuador M6 no formato TR-06 (referência de outro grupo da disciplina).

  python -m simulators.m6_tr06 [--id-chave CH-01] [--id-mu MU-01] [--broadcast]

Máquina de estados do TR-06: INICIALIZACAO -> ABERTA (fail-safe) <-> FECHADA; TRIP (INICIO) do M2
leva a BLOQUEADA_TRIP (relé aberto, FECHAR recusado); TRIP (FIM) ou reset local volta a ABERTA,
sem religar sozinho.

Rede: recebe CMD_CHAVE (103/2) e TRIP (101/1) na porta do M6 (rota m6_tr06, 127.0.0.2:5006);
publica EST_CHAVE (103/1) a cada 1 s e logo após cada comando, na porta do M3 (rota m3_local,
5003, pela tabela do grupo), por unicast em 127.0.0.1 ou por --broadcast.

Porta de controle (JSON), padrão 53026:
  {"controle":"trip","estado":"INICIO"|"FIM"}   {"controle":"reset"}   {"controle":"estado"}
  {"controle":"falha","modo":"nenhuma"|"mudo"|"sem_eco"}   (sem_eco: perde a resposta imediata)
O estado é uma variável de software, como no TR-06: não há contato auxiliar físico.
"""
from __future__ import annotations

import argparse
import json
import socket
import time
from typing import Any

from .common import bind, load_network, log, recv


class Tr06Actuator:
    def __init__(self, id_chave: str, id_mu: str, target: tuple[str, int], broadcast: bool, quiet: bool) -> None:
        self.id_chave, self.id_mu = id_chave, id_mu
        self.state = "ABERTA"                      # fail-safe na inicialização
        self.last_req = 0
        self.event = None
        self.fault = "nenhuma"
        self.quiet = quiet
        self.t0 = time.monotonic()
        self.out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if broadcast:
            self.out.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            target = ("255.255.255.255", target[1])
        self.target = target
        self.counters = {"comandos": 0, "recusados": 0, "trips": 0, "descartes": 0}

    def say(self, text: str) -> None:
        if not self.quiet:
            log("M6-TR06", text)

    def publish(self) -> None:
        if self.fault == "mudo":
            return
        msg = {"tipo": "EST_CHAVE", "idChave": self.id_chave,
               "estado": "FECHADA" if self.state == "FECHADA" else "ABERTA",
               "bloqueadaTrip": self.state == "BLOQUEADA_TRIP", "idRequisicao": self.last_req,
               "timestampMs": int((time.monotonic() - self.t0) * 1000)}
        try:
            self.out.sendto(json.dumps(msg).encode("utf-8"), self.target)
        except OSError:
            pass

    def ack(self) -> None:
        if self.fault != "sem_eco":
            self.publish()

    def on_packet(self, data: bytes) -> None:
        try:
            obj = json.loads(data.decode("utf-8"))
            tipo = obj["tipo"]
        except (ValueError, KeyError, TypeError, UnicodeDecodeError):
            self.counters["descartes"] += 1        # JSON malformado ou sem "tipo": descarta sem travar
            return
        if tipo in ("TRIP", "100/20") and obj.get("idMU") == self.id_mu:
            self.on_trip(obj.get("estado"), obj.get("idEvento"))
        elif tipo == "CMD_CHAVE" and obj.get("idChave") == self.id_chave:
            req = obj.get("idRequisicao")
            if not isinstance(req, int) or obj.get("acao") not in ("ABRIR", "FECHAR"):
                self.counters["descartes"] += 1
                return
            self.on_command(obj["acao"], req)
        else:
            self.counters["descartes"] += 1        # outro dispositivo ou tipo desconhecido

    def on_command(self, acao: str, req: int) -> None:
        self.counters["comandos"] += 1
        self.last_req = req
        if acao == "FECHAR":
            if self.state == "BLOQUEADA_TRIP":
                self.counters["recusados"] += 1
                self.say(f"FECHAR (req {req}) recusado: bloqueada por TRIP")
            elif self.state == "ABERTA":
                self.state = "FECHADA"
                self.say(f"FECHAR (req {req}): relé ligado")
        elif self.state == "FECHADA":
            self.state = "ABERTA"
            self.say(f"ABRIR (req {req}): relé desligado")
        self.ack()                                  # EST_CHAVE com idRequisicao (ACK do TR-06)

    def on_trip(self, estado: Any, evento: Any) -> None:
        if estado == "INICIO":
            if self.state != "BLOQUEADA_TRIP":
                self.counters["trips"] += 1
                self.state, self.event = "BLOQUEADA_TRIP", evento
                self.say(f"TRIP INICIO (evento {evento}): relé aberto e bloqueado")
                self.publish()
        elif estado == "FIM" and self.state == "BLOQUEADA_TRIP":
            self.state = "ABERTA"
            self.say("TRIP FIM: bloqueio liberado, chave continua aberta")
            self.publish()

    def on_control(self, obj: dict[str, Any]) -> dict[str, Any]:
        kind = obj.get("controle")
        if kind == "trip":
            self.on_trip(obj.get("estado"), obj.get("idEvento", 1))
        elif kind == "reset" and self.state == "BLOQUEADA_TRIP":
            self.state = "ABERTA"
            self.say("reset local: bloqueio liberado")
            self.publish()
        elif kind == "falha" and obj.get("modo") in ("nenhuma", "mudo", "sem_eco"):
            self.fault = obj["modo"]
        return {"estado": self.state, "idRequisicao": self.last_req, "falha": self.fault, **self.counters}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    ap.add_argument("--id-chave", default="CH-01")
    ap.add_argument("--id-mu", default="MU-01")
    ap.add_argument("--broadcast", action="store_true", help="publica EST_CHAVE em 255.255.255.255")
    ap.add_argument("--porta-controle", type=int, default=53026)
    ap.add_argument("--duracao", type=float, default=0.0)
    ap.add_argument("--silencioso", action="store_true")
    args = ap.parse_args()
    net = load_network(args.config)
    route = net["routes"]["m6_tr06"]
    state_port = int(net["routes"]["m3_local"]["port"])          # EST_CHAVE vai à porta do M3
    act = Tr06Actuator(args.id_chave, args.id_mu, ("127.0.0.1", state_port), args.broadcast, args.silencioso)
    sock = bind(route["host"], int(route["port"]), timeout=0.01)
    control = bind("127.0.0.1", args.porta_controle, timeout=0.0)
    act.say(f"{args.id_chave}/{args.id_mu}: comandos em {route['host']}:{route['port']}, estados para "
            f"{act.target[0]}:{state_port}; estado inicial ABERTA (fail-safe)")
    next_beat = time.monotonic()
    end = time.monotonic() + args.duracao if args.duracao else None
    try:
        while end is None or time.monotonic() < end:
            packet = recv(sock)
            if packet:
                act.on_packet(packet[0])
            ctl = recv(control)
            if ctl:
                try:
                    reply = act.on_control(json.loads(ctl[0].decode("utf-8")))
                    control.sendto(json.dumps(reply).encode("utf-8"), ctl[1])
                except (ValueError, OSError):
                    pass
            if time.monotonic() >= next_beat:       # batimento de 1 s
                next_beat += 1.0
                act.publish()
    except KeyboardInterrupt:
        pass
    act.say(f"encerrado: {act.counters}")


if __name__ == "__main__":
    main()
