"""Gerador CEP no papel do M5 (perfil 0.4): alarmes em partes, sem ACK, com sincronização.

  python -m simulators.m5_cep                              cenário de demonstração (3 alarmes)
  python -m simulators.m5_cep --cenario carga --alarmes 50 --casas 1000 --duracao 60
  python -m simulators.m5_cep --broadcast --destino 192.168.0.255:5003      (LAN: porta do M3)

Cenário 'demo' (determinístico, tempos em segundos desde o início):
   0  INICIO_SESSAO_CEP
   1  ALARME 1 com 50 casas
   4  ALARME 2 com 1000 casas (63 partes)
   7  ALARME 3 adicional com 2 casas em área sobreposta ao alarme 1
  12–16,5 ALARME 4 cresce 5.000 → 10.000 → 15.000 → 18.533 casas (perfil 0.5; até ~1.136 partes)
  35+ a cada 15 s o alarme 1 perde 5 casas (retomadas parciais -> ATUALIZACAO_CEP), até 15 casas
  10, 20, ... ATUALIZACAO completa dos alarmes sem mudança + SESSAO_CEP (manifesto)
  180 FIM do alarme 2 por retomadas (regra 2)
  fim FIM dos demais por parada do M5 (regra 0) — não indica retomada elétrica
  (sem --duracao, o cenário continua até Ctrl+C, mantendo a sincronização periódica)

Cenário 'carga': N alarmes de K casas, cada um com uma ATUALIZACAO completa por segundo
(50 x 1000 casas = ~3150 partes/s no referencial de 63 partes).
"""
from __future__ import annotations

import argparse
import json
import random
import socket
import time
import uuid
from typing import Any

from .cep_codec import alarm_message, end_message, houses_grid, manifest_message, split_parts, start_message
from .common import ROOT, load_network, log, wire


class Producer:
    def __init__(self, target: tuple[str, int], broadcast: bool, max_bytes: int, quiet: bool, loss: float,
                 seed: int, max_parts_per_second: float = 2000.0) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if broadcast:
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.target = target
        self.max_bytes = max_bytes
        self.quiet = quiet
        self.loss = loss
        self.rng = random.Random(seed)
        self.session = str(uuid.UUID(int=self.rng.getrandbits(128), version=4))
        self.num = 0
        self.active: dict[int, list[dict]] = {}
        self.changed: set[int] = set()
        self._parts_cache: dict[int, tuple] = {}
        self.stats = {"mensagens": 0, "partes": 0, "bytes": 0, "partes_omitidas": 0, "maior_parte": 0}
        # Teto de envio do M5 (perfil 0.5: 2.000 partes/s), com as partes de uma mensagem em sequência.
        self.interval = 1.0 / max_parts_per_second if max_parts_per_second > 0 else 0.0
        self._next_send = time.perf_counter()

    def say(self, text: str) -> None:
        if not self.quiet:
            log("M5-sim", text)

    def _next(self) -> int:
        self.num += 1               # numMsg crescente para TODAS as mensagens da sessão
        return self.num

    def _send(self, obj: dict[str, Any]) -> None:
        payload = wire(obj)
        self.stats["maior_parte"] = max(self.stats["maior_parte"], len(payload))
        if self.interval:
            now = time.perf_counter()
            if self._next_send > now:
                delay = self._next_send - now
                if delay > 0.002:
                    time.sleep(delay)
                else:
                    while time.perf_counter() < self._next_send:
                        pass
            self._next_send = max(self._next_send, now - 0.05) + self.interval
        if self.loss and self.rng.random() < self.loss:
            self.stats["partes_omitidas"] += 1      # perda injetada: o M3 deve diagnosticar, sem reenvio
            return
        try:
            self.sock.sendto(payload, self.target)
        except OSError:
            return
        self.stats["partes"] += 1
        self.stats["bytes"] += len(payload)

    def start(self) -> None:
        self._send(start_message(self.session, self._next()))
        self.say(f"sessão {self.session} -> {self.target[0]}:{self.target[1]}")

    def publish(self, alarm_id: int, houses: list[dict], tipo: str | None = None) -> int:
        tipo = tipo or ("ATUALIZACAO_CEP" if alarm_id in self.active else "ALARME_CEP")
        self.active[alarm_id] = houses
        self.changed.add(alarm_id)
        num = self._next()
        # Partição reaproveitada enquanto o conjunto de casas e o nº de dígitos de numMsg não mudam
        # (só numMsg e timestamp variam, com o mesmo tamanho): o gerador alcança a taxa do cenário.
        key = (alarm_id, id(houses), len(houses), tipo, len(str(num)))
        cached = self._parts_cache.get(alarm_id)
        if cached is None or cached[0] != key:
            msg = alarm_message(self.session, alarm_id, num, houses, tipo=tipo)
            cached = (key, split_parts(msg, self.max_bytes))
            self._parts_cache[alarm_id] = cached
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        parts = cached[1]
        for part in parts:
            part["numMsg"] = num
            part["timestamp"] = stamp
            self._send(part)
        self.stats["mensagens"] += 1
        return len(parts)

    def end(self, alarm_id: int, regra: int) -> None:
        self.active.pop(alarm_id, None)
        self._send(end_message(self.session, alarm_id, self._next(), regra))
        self.say(f"FIM alarme {alarm_id} (regra {regra})")

    def sync(self) -> None:
        """Estado completo dos alarmes sem mudança no intervalo + manifesto (inclusive vazio)."""
        for alarm_id in [a for a in self.active if a not in self.changed]:
            self.publish(alarm_id, self.active[alarm_id], "ATUALIZACAO_CEP")
        self.changed.clear()
        ids = sorted(self.active)          # lista capturada de forma coerente com o numMsg do manifesto
        self._send(manifest_message(self.session, self._next(), ids))
        self.say(f"SESSAO_CEP numMsg {self.num}: ativos {ids}")


def run_demo(p: Producer, area: dict[str, Any], duration: float, sync_period: float) -> None:
    c = area["centroInicial"]
    a1 = houses_grid(50, 1021, c["lat"] - 0.0016, c["lon"] - 0.0016, cols=10)
    a2 = houses_grid(1000, 5001, c["lat"] + 0.0125, c["lon"] + 0.004, cols=40)
    a3 = a1[3:5]                                           # duas casas também presentes no alarme 1
    big = houses_grid(18533, 200001, c["lat"] - 0.004, c["lon"] - 0.022, cols=150, step=0.00009)
    sizes = (5000, 10000, 15000, 18533)                    # crescimento medido pelo M5 (~4,5 s)
    events: list[tuple[float, Any]] = [
        (1.0, lambda: (p.publish(1, list(a1)), p.say("ALARME 1: 50 casas"))),
        (4.0, lambda: p.say(f"ALARME 2: 1000 casas em {p.publish(2, list(a2))} partes")),
        (7.0, lambda: (p.publish(3, list(a3)), p.say("ALARME 3 adicional: 2 casas sobrepostas ao alarme 1"))),
        (180.0, lambda: p.end(2, 2)),
    ]
    for i, n in enumerate(sizes):                          # evento grande (perfil 0.5): um alarme só
        events.append((12.0 + 1.5 * i, lambda n=n, i=i: p.say(
            f"{'ALARME' if i == 0 else 'ATUALIZACAO'} 4: {n} casas em {p.publish(4, big[:n])} partes")))
    for k in range(1, 8):                                  # retomadas parciais do alarme 1
        events.append((20.0 + 15.0 * k, lambda k=k: (p.publish(1, a1[: 50 - 5 * k]),
                                                      p.say(f"ATUALIZACAO alarme 1: {50 - 5 * k} casas"))))
    events.sort(key=lambda e: e[0])
    p.start()
    start = time.monotonic()
    next_sync = sync_period
    while True:
        t = time.monotonic() - start
        if duration and t >= duration:
            break
        while events and events[0][0] <= t:
            events.pop(0)[1]()
        if t >= next_sync:
            next_sync += sync_period
            p.sync()
        time.sleep(0.05)


def run_load(p: Producer, area: dict[str, Any], alarms: int, houses: int, rate: float, duration: float,
             sync_period: float) -> None:
    b = area["limitesGeracaoCasas"]
    sets = []
    for i in range(alarms):
        lat0 = b["latMax"] - 0.001 - (i // 10) * 0.0038
        lon0 = b["lonMin"] + 0.001 + (i % 10) * 0.0048
        sets.append(houses_grid(houses, 100_000 + i * max(2000, houses), lat0, lon0,
                                cols=40 if houses <= 1000 else 150, step=0.00009))
    p.start()
    for i, hs in enumerate(sets, 1):
        p.publish(i, hs)
    p.say(f"{alarms} alarmes x {houses} casas abertos; {rate} atualização/s por alarme")
    start = time.monotonic()
    period = 1.0 / rate if rate > 0 else None
    next_update = [start + (i / max(1, alarms)) * (period or 1.0) for i in range(alarms)]
    next_sync = start + sync_period
    next_report = start + 5.0
    while not duration or time.monotonic() - start < duration:
        now = time.monotonic()
        if period:
            for i in range(alarms):
                if now >= next_update[i]:
                    next_update[i] += period
                    p.publish(i + 1, sets[i], "ATUALIZACAO_CEP")
        if now >= next_sync:
            next_sync += sync_period
            p.sync()
        if now >= next_report:
            next_report += 5.0
            elapsed = now - start
            p.say(f"{p.stats['partes'] / elapsed:.0f} partes/s, {p.stats['bytes'] * 8 / elapsed / 1e6:.2f} Mbit/s de JSON")
        due = min(next_update) if period else next_sync
        if due - time.monotonic() > 0.002:
            time.sleep(0.001)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=None)
    parser.add_argument("--cenario", choices=("demo", "carga"), default="demo")
    parser.add_argument("--destino", default="", help="host:porta (padrão: rota m3_cep_local)")
    parser.add_argument("--broadcast", action="store_true")
    parser.add_argument("--alarmes", type=int, default=50)
    parser.add_argument("--casas", type=int, default=1000)
    parser.add_argument("--taxa", type=float, default=1.0, help="atualizações completas por segundo por alarme (carga)")
    parser.add_argument("--sync", type=float, default=10.0, help="período de sincronização (s)")
    parser.add_argument("--perda", type=float, default=0.0, help="fração de partes omitidas de propósito")
    parser.add_argument("--max-partes-s", type=float, default=2000.0, help="teto de envio do M5 (0 = sem teto)")
    parser.add_argument("--semente", type=int, default=3)
    parser.add_argument("--duracao", type=float, default=0.0, help="0 = até Ctrl+C")
    parser.add_argument("--sem-fim", action="store_true", help="não envia FIM por parada ao encerrar")
    parser.add_argument("--silencioso", action="store_true")
    args = parser.parse_args()
    network = load_network(args.config)
    area = json.loads((ROOT / "config" / network.get("area", "area.demo.m3_m5.json")).read_text(encoding="utf-8"))
    if args.destino:
        host, _, port = args.destino.rpartition(":")
        target = (host, int(port))
    else:
        route = network["routes"]["m3_cep_local"]
        target = (route["host"], int(route["port"]))
    producer = Producer(target, args.broadcast, network["m5_cep_limits"]["udp_json_bytes"], args.silencioso,
                        args.perda, args.semente, args.max_partes_s)
    try:
        if args.cenario == "demo":
            run_demo(producer, area, args.duracao, args.sync)
        else:
            run_load(producer, area, args.alarmes, args.casas, args.taxa, args.duracao, args.sync)
    except KeyboardInterrupt:
        pass
    if not args.sem_fim:
        for alarm_id in sorted(producer.active):
            producer.end(alarm_id, 0)                      # parada do M5: fornecimento permanece incerto
        producer.sync()
    log("M5-sim", f"estatísticas: {producer.stats}")


if __name__ == "__main__":
    main()
