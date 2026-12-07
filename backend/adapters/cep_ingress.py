"""Adaptador CEP: recepção (porta própria ou a 5003 do M3), limites de bytes, parsing, validação e montagem (sem ACK).

ADR-09 (memorial, 'Isolamento e prova antecipada de carga CEP'): a prova de carga do
primeiro build mostrou que, num único processo, a margem de 100 alarmes (~6300 partes/s)
satura a CPU do laço do coordenador e o sistema operacional descarta datagramas. Por isso
o adaptador roda, por padrão, em PROCESSO DEDICADO (`run_worker`) e entrega ao coordenador
somente versões completas e controles de parte única, em lotes, por um pipe anônimo
privado entre os dois processos. Threads de I/O não resolveriam (disputa do GIL).

`CepIngress` é a mesma lógica nos dois modos: no processo do coordenador (testes de
domínio e modo `local`) e no processo dedicado.
"""
from __future__ import annotations

import time
from collections import Counter, deque
from dataclasses import asdict
from typing import Any

from .cep_wire import CepAssembler, CepLimits, CepPart, parse_cep
from .strict_json import Reject, loads_strict


def new_endpoint() -> dict[str, int]:
    return {"rx": 0, "rejeitado": 0, "duplicado": 0, "admitido": 0, "descartado_antes": 0}


class CepIngress:
    def __init__(self, limits: CepLimits, producers: list[dict[str, Any]], max_depth: int,
                 endpoint: dict[str, int] | None = None, reject_codes: Counter | None = None,
                 recent: deque | None = None, stats: Counter | None = None, wall_ms=None) -> None:
        self.limits = limits
        self.max_depth = max_depth
        self.assembler = CepAssembler(limits)
        self.ep = endpoint if endpoint is not None else new_endpoint()
        self.reject_codes = reject_codes if reject_codes is not None else Counter()
        self.recent = recent if recent is not None else deque(maxlen=200)
        self.stats = stats if stats is not None else Counter()
        self.wall_ms = wall_ms or (lambda mono: time.time() * 1000.0)
        self.hosts: dict[str, str] = {}
        self.default: str | None = None
        for prod in producers:
            for host in prod.get("hosts", []):
                if host == "*":
                    self.default = prod["id"]
                else:
                    self.hosts[host] = prod["id"]

    def _reject(self, addr: tuple, exc: Reject, nbytes: int, mono: float) -> None:
        self.ep["rejeitado"] += 1
        self.reject_codes[exc.code] += 1
        self.recent.append({"t": round(self.wall_ms(mono)), "endpoint": "cep", "origem": f"{addr[0]}:{addr[1]}",
                            "codigo": exc.code, "detalhe": exc.detail[:160], "bytes": nbytes})

    def handle(self, data: bytes, addr: tuple, mono: float) -> list[tuple]:
        """Classifica um datagrama uma única vez. Saídas: ('snap', CepSnapshot) | ('ctl', msg) |
        ('degrade', causa, detalhe). Nenhuma saída é resposta UDP ao M5."""
        out = self._handle(data, addr, mono)
        ready = self.assembler.take_ready()          # versões parciais encerradas nesta chegada
        if ready:
            self.stats["versoes_parciais"] += len(ready)
            out = [("snap", s) for s in ready] + out
        if self.assembler.expired_log and any(d.get("motivo") == "versao_mais_nova" for d in self.assembler.expired_log):
            out.append(("expired", self.assembler.expired_log))   # diagnóstico imediato da versão encerrada
            self.stats["montagens_superadas"] += sum(1 for d in self.assembler.expired_log if d.get("motivo") == "versao_mais_nova")
            self.assembler.expired_log = []
        return out

    def _handle(self, data: bytes, addr: tuple, mono: float) -> list[tuple]:
        ep = self.ep
        ep["rx"] += 1
        limits = self.limits
        try:
            producer = self.hosts.get(addr[0], self.default)
            if producer is None:
                raise Reject("cep_origem_nao_configurada", addr[0])
            obj = loads_strict(data, limits.session_manifest_max_bytes, self.max_depth)
            msg = parse_cep(obj, len(data), producer, mono, limits)
            if isinstance(msg, CepPart):
                if not msg.timestamp_ok:
                    self.stats["timestamp_fora_do_perfil"] += 1
                if msg.sem_campos_de_parte:
                    self.stats["sem_campos_de_parte"] += 1
                try:
                    snap = self.assembler.add(producer, msg, mono)
                except Reject as exc:
                    if exc.code in ("cep_parte_duplicada", "cep_versao_repetida"):
                        ep["duplicado"] += 1           # repetição não cria alarme nem renova o prazo
                        self.stats[exc.code] += 1
                        return []
                    if exc.code == "cep_capacidade_montagens":
                        ep["descartado_antes"] += 1
                        self.reject_codes[exc.code] += 1
                        return [("degrade", "cep_montagens", "limite de montagens CEP simultâneas atingido")]
                    raise
                ep["admitido"] += 1
                self.stats["partes_admitidas"] += 1
                if snap is None:
                    return []
                self.stats["versoes_completas"] += 1
                return [("snap", snap)]
            ep["admitido"] += 1
            return [("ctl", msg)]
        except Reject as exc:
            self._reject(addr, exc, len(data), mono)
            return []

    def expire(self, mono: float) -> tuple[list[dict[str, Any]], list[tuple]]:
        """Diagnósticos das montagens encerradas por prazo e as versões parciais a aplicar."""
        diag = self.assembler.expire(mono)
        ready = self.assembler.take_ready()
        self.stats["montagens_expiradas"] += sum(1 for d in diag if d["situacao"] == "expirada")
        self.stats["montagens_superadas"] += sum(1 for d in diag if d.get("motivo") == "versao_mais_nova")
        self.stats["versoes_parciais"] += len(ready)
        return diag, [("snap", s) for s in ready]

    def remote_stats(self) -> dict[str, Any]:
        return {"ep": dict(self.ep), "rejeicoes": dict(self.reject_codes), "recentes": list(self.recent)[-50:],
                "estatisticas": dict(self.stats), "montagens_abertas": self.assembler.open_count,
                "bytes_em_montagem": self.assembler.open_bytes,
                "identidades_retidas": self.assembler.retained_count}


def is_cep_datagram(data: bytes) -> bool:
    """Separação barata na porta compartilhada com o M3 (tabela do grupo: tudo para o M3 na 5003).

    Todo tipo CEP 0.5 termina em `_CEP` (ALARME_CEP, ATUALIZACAO_CEP, FIM_ALARME_CEP, INICIO_SESSAO_CEP,
    SESSAO_CEP); nenhuma outra mensagem aceita pelo M3 tem esse sufixo. Não interpreta o JSON, para que as
    rajadas CEP não custem parsing no laço do coordenador (ADR-09). Um falso positivo é recusado pelo
    adaptador CEP e aparece no diagnóstico."""
    return b'_CEP"' in data


def run_worker(conn, cfg: dict[str, Any], feed=None) -> None:
    """Processo dedicado do adaptador CEP. Termina quando o pipe com o coordenador se fecha.

    Sem `feed`, abre a própria porta CEP. Com `feed` (porta CEP igual à principal), não abre socket:
    recebe do coordenador, por um pipe só de ida, lotes [(datagrama, origem, instante)] já separados
    por `is_cep_datagram`; parsing e montagem continuam aqui, fora do laço do coordenador."""
    import socket
    import sys

    from .udp import bind_udp

    limits = CepLimits(**cfg["limits"])
    clock = time.monotonic          # QueryPerformanceCounter no Windows: comparável entre processos
    ingress = CepIngress(limits, cfg["producers"], cfg["max_depth"])
    sock = None
    if feed is None:
        try:
            sock, info = bind_udp(cfg["host"], cfg["port"], cfg["rcvbuf"], cfg.get("shared", False))
        except OSError as exc:
            conn.send([("socket", {"bind": f"{cfg['host']}:{cfg['port']}", "ok": False, "erro": str(exc)})])
            return
        sock.setblocking(True)
        sock.settimeout(0.01)
    else:
        info = dict(cfg.get("socket_info") or {"bind": f"{cfg['host']}:{cfg['port']}", "ok": True})
        info.update(entrada="porta principal, separada pelo tipo *_CEP")
    info.update(isolamento="processo dedicado")
    conn.send([("socket", info)])
    out: list = []
    last_flush = last_expire = last_stats = clock()
    try:
        while True:
            if feed is not None:
                if feed.poll(0.01):
                    for _ in range(64):                   # drena os lotes já enviados antes dos temporizadores
                        for data, addr, mono in feed.recv():
                            out.extend(ingress.handle(data, addr, mono))
                        if not feed.poll():
                            break
            else:
                try:
                    data, addr = sock.recvfrom(65535)
                    out.extend(ingress.handle(data, addr, clock()))
                    # drena o que já está no buffer antes de olhar temporizadores
                    sock.setblocking(False)
                    for _ in range(256):
                        try:
                            data, addr = sock.recvfrom(65535)
                        except (BlockingIOError, socket.timeout):
                            break
                        except ConnectionResetError:
                            continue
                        out.extend(ingress.handle(data, addr, clock()))
                    sock.settimeout(0.01)
                except (socket.timeout, BlockingIOError, ConnectionResetError):
                    pass
            now = clock()
            if now - last_expire >= 0.05:
                last_expire = now
                expired, partial = ingress.expire(now)
                out.extend(partial)
                if expired:
                    out.append(("expired", expired))
            if now - last_stats >= 0.25:
                last_stats = now
                out.append(("stats", ingress.remote_stats()))
            if out and (len(out) >= 32 or now - last_flush >= 0.01):
                conn.send(out)
                out = []
                last_flush = now
            if conn.poll():
                if conn.recv() == "parar":
                    break
    except (EOFError, BrokenPipeError, OSError):
        pass                                       # coordenador encerrado: o adaptador encerra junto
    finally:
        if sock is not None:
            sock.close()
        sys.exit(0)


def worker_config(settings) -> dict[str, Any]:
    net = settings.network
    return {"limits": asdict(settings.cep_limits), "producers": net.get("m5_cep_producers", [{"id": "m5", "hosts": ["*"]}]),
            "max_depth": settings.limits["max_json_depth"], "host": net["m5_cep_bind"]["host"],
            "port": int(net["m5_cep_bind"]["port"]), "rcvbuf": settings.cep_limits.socket_receive_buffer_requested_bytes,
            "shared": bool(net.get("udp_shared_ports", False))}
