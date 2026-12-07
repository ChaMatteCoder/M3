"""Perfil M6 no formato TR-06 (atuador ESP32 com recursos URI 103/1 e 103/2).

Mensagens:
  103/2 CMD_CHAVE  M3 -> M6 (UDP 5006): {"tipo":"CMD_CHAVE","origem":"MODULO3","idChave":"CH-01",
                                         "acao":"ABRIR"|"FECHAR","idRequisicao":41,"timestampMs":...}
  103/1 EST_CHAVE  M6 -> M3 (UDP 5002, broadcast, a cada 1 s e logo após cada comando):
                                        {"tipo":"EST_CHAVE","idChave":"CH-01","estado":"ABERTA"|"FECHADA",
                                         "bloqueadaTrip":false,"idRequisicao":41,"timestampMs":123456}

Diferenças em relação ao contrato canônico SCTR-JSON, tratadas aqui:
- não há aceite separado: o EST_CHAVE que repete o idRequisicao do comando pendente é a confirmação
  ("eco"); um FECHAR respondido com ABERTA + bloqueadaTrip=true é recusa por proteção;
- o idRequisicao é inteiro; o M3 mantém o mapa inteiro <-> command_id;
- os heartbeats repetem o último idRequisicao processado, então só há correlação com comando pendente;
- o estado vem de variável de software do firmware (sem contato auxiliar): feedback "software";
- timestampMs é millis() do ESP32: usado só como ordem; queda grande indica reinício da placa;
- campos desconhecidos são ignorados (convenção do TR-06).
"""
from __future__ import annotations

import time
from typing import Any

from .strict_json import Reject

ESTADO = {"ABERTA": "open", "FECHADA": "closed"}
ACAO = {"open": "ABRIR", "close": "FECHAR"}
MAX_REQ = 2_147_483_647
REBOOT_DROP_MS = 3000


class Tr06M6Profile:
    profile_id = "m6-tr06-1.0"

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.switches: dict[str, str] = dict(cfg.get("switches", {}))          # chave M3 -> idChave
        self.by_external = {ext: sw for sw, ext in self.switches.items()}
        self.route = cfg.get("route", "m6_tr06")
        self.feedback = cfg.get("feedback", "software")
        self.hosts = set(cfg.get("hosts", []))                               # vazio = qualquer origem
        # M6 externo escolhido na interface: idChave -> IPs aceitos (vazio = qualquer origem).
        self.hosts_by_external: dict[str, set[str]] = {}
        self.extra_hosts: set[str] = set()                                   # passam pelo filtro global `hosts`
        # idRequisicao inicial derivado do relógio: reinícios do M3 não repetem números recentes.
        self._next = (int(time.time()) % 2_000_000) * 1000 + 1
        self.req_to_cmd: dict[int, str] = {}
        self.cmd_to_req: dict[str, int] = {}
        self._clock: dict[str, tuple[int, int]] = {}                         # idChave -> (último ts, boot)
        self._rx_counter = 0

    def node_id(self, external_id: str) -> str:
        return f"tr06:{external_id}"

    def handles(self, switch_id: str) -> bool:
        return switch_id in self.switches

    def remap(self, switches: dict[str, str], hosts_by_external: dict[str, set[str]],
              extra_hosts: set[str]) -> None:
        """Troca, em operação, o mapa chave do M3 <-> idChave e os IPs aceitos por idChave.

        O relógio (millis) de um idChave que mudou de chave ou de origem é esquecido: o novo dispositivo
        começa a própria contagem e não deve parecer um reinício do anterior."""
        before = {ext: (sw, frozenset(self.hosts_by_external.get(ext, ()))) for sw, ext in self.switches.items()}
        self.switches = dict(switches)
        self.by_external = {ext: sw for sw, ext in self.switches.items()}
        self.hosts_by_external = {ext: set(hosts) for ext, hosts in hosts_by_external.items() if hosts}
        self.extra_hosts = set(extra_hosts)
        for ext, sw in self.by_external.items():
            if before.get(ext) != (sw, frozenset(self.hosts_by_external.get(ext, ()))):
                self._clock.pop(ext, None)

    def build_command(self, command_id: str, switch_id: str, action: str) -> dict[str, Any]:
        req = self._next
        self._next = 1 if self._next >= MAX_REQ else self._next + 1
        self.req_to_cmd[req] = command_id
        self.cmd_to_req[command_id] = req
        if len(self.req_to_cmd) > 4096:                                     # retenção finita
            for old in list(self.req_to_cmd)[:1024]:
                self.cmd_to_req.pop(self.req_to_cmd.pop(old), None)
        return {"tipo": "CMD_CHAVE", "origem": "MODULO3", "idChave": self.switches[switch_id],
                "acao": ACAO[action], "idRequisicao": req, "timestampMs": int(time.monotonic() * 1000)}

    def normalize(self, obj: dict[str, Any], addr: tuple) -> dict[str, Any]:
        """EST_CHAVE validado -> campos para SwitchBoard.apply_state (sem resolver correlação)."""
        if obj.get("tipo") != "EST_CHAVE":
            raise Reject("tipo_desconhecido", str(obj.get("tipo"))[:40])
        if self.hosts and addr[0] not in self.hosts and addr[0] not in self.extra_hosts:
            raise Reject("origem_sem_perfil", addr[0])
        external = obj.get("idChave")
        if not isinstance(external, str) or not external:
            raise Reject("campo_invalido", "idChave")
        switch_id = self.by_external.get(external)
        if switch_id is None:
            raise Reject("chave_sem_vinculo", external)
        allowed = self.hosts_by_external.get(external)
        if allowed and addr[0] not in allowed:
            raise Reject("origem_sem_vinculo", f"{external} de {addr[0]}"[:60])  # outro M6 com o mesmo idChave
        position = ESTADO.get(obj.get("estado"))
        if position is None:
            raise Reject("enum_invalido", f"estado={obj.get('estado')!r}"[:60])
        lockout = obj.get("bloqueadaTrip")
        if lockout is not None and not isinstance(lockout, bool):
            raise Reject("campo_invalido", "bloqueadaTrip")
        req = obj.get("idRequisicao", 0)
        if isinstance(req, bool) or not isinstance(req, int) or req < 0:
            raise Reject("campo_invalido", "idRequisicao")
        ts = obj.get("timestampMs")
        if ts is not None and (isinstance(ts, bool) or not isinstance(ts, int) or ts < 0):
            raise Reject("campo_invalido", "timestampMs")
        self._rx_counter += 1
        last_ts, boot = self._clock.get(external, (None, 0))
        if ts is None:
            sequence = self._rx_counter                                     # sem relógio: ordem de chegada
        else:
            if last_ts is not None and ts < last_ts - REBOOT_DROP_MS:
                boot += 1                                                   # millis() voltou: placa reiniciou
                newest = ts
            else:
                newest = ts if last_ts is None else max(ts, last_ts)
            sequence = ts
            self._clock[external] = (newest, boot)
        return {"switch_id": switch_id, "position": position, "observed_at": None, "feedback": self.feedback,
                "lockout": lockout, "request": req or None, "node_id": self.node_id(external),
                "session_id": f"tr06-{external}-boot{boot}", "sequence": sequence, "raw_clock": ts}

    def command_for(self, req: int | None) -> str | None:
        return self.req_to_cmd.get(req) if req else None
