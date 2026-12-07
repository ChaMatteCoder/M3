"""Estado das chaves do M6 e andamento de comandos (M3-RF-07/08, M3-RI-05).

Estado solicitado e estado informado são dados separados:
* a posição mostrada é sempre a última informada pelo M6 (com origem do
  feedback); clique, trip e silêncio nunca viram posição por inferência;
* um comando só chega a ESTADO OBSERVADO com retorno de estado correlacionado
  (mesmo command_id) e posição compatível; aceite isolado não prova posição;
* zero retransmissões automáticas e no máximo uma solicitação pendente por chave;
* expiração local (1 s aceite / 2 s estado, contados do envio) informa
  incerteza: não cancela o datagrama nem impede atuação tardia no M6.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

EXPECTED_POSITION = {"open": "open", "close": "closed"}
PENDING = ("requested", "sent", "accepted")


class CommandBlocked(Exception):
    """Solicitação não admitida: nada foi transmitido."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class M6OriginBlocked(CommandBlocked):
    """Troca da origem do M6 recusada: nenhuma chave mudou de destino."""


@dataclass(slots=True)
class SwitchRecord:
    switch_id: str
    asset_id: str
    route: str | None
    producer_id: str | None
    position: str = "unknown"          # open | closed | unknown (informada pelo M6)
    quality: str = "desconhecido"      # desconhecido | atual | desatualizado
    feedback: str | None = None        # software | contact_sensor | simulated
    observed_at: str | None = None
    rx_ms: float | None = None
    rx_mono: float | None = None
    node_id: str | None = None
    session_id: str | None = None
    last_sequence: int | None = None
    state_command_id: str | None = None
    changed_ms: float | None = None
    reports: int = 0
    pending_command_id: str | None = None
    last_command_id: str | None = None
    protocol: str = "sctr-json"         # sctr-json | m6-tr06
    external_id: str | None = None      # identificador no M6 (ex.: "CH-01" no TR-06)
    lockout: bool | None = None         # bloqueio por proteção informado pelo M6 (None = não informado)

    def view(self) -> dict[str, Any]:
        return {"id": self.switch_id, "ativo": self.asset_id, "posicao": self.position, "qualidade": self.quality,
                "feedback": self.feedback, "observado_em": self.observed_at, "rx_ms": self.rx_ms,
                "mudou_ms": self.changed_ms, "no": self.node_id, "sessao": self.session_id,
                "comando_correlacionado": self.state_command_id, "pendente": self.pending_command_id,
                "protocolo": self.protocol, "id_externo": self.external_id, "bloqueada": self.lockout,
                "ultimo_comando": self.last_command_id, "rota": self.route, "relatos": self.reports}


@dataclass(slots=True)
class CommandRecord:
    command_id: str
    switch_id: str
    action: str
    destination: str
    status: str = "requested"   # requested|sent|accepted|state_observed|rejected|unconfirmed
    requested_ms: float = 0.0
    sent_mono: float | None = None
    sent_ms: float | None = None
    ack_ms: float | None = None
    ack_status: str | None = None
    ack_latency_ms: float | None = None
    state_ms: float | None = None
    state_latency_ms: float | None = None
    observed_position: str | None = None
    feedback: str | None = None
    reason: str | None = None
    late: bool = False
    local: bool = False
    slot_released: bool = False
    notes: list[str] = field(default_factory=list)

    def view(self) -> dict[str, Any]:
        return {"id": self.command_id, "chave": self.switch_id, "acao": self.action, "destino": self.destination,
                "status": self.status, "solicitado_ms": self.requested_ms, "enviado_ms": self.sent_ms,
                "aceite_ms": self.ack_ms, "aceite": self.ack_status, "lat_aceite_ms": self.ack_latency_ms,
                "estado_ms": self.state_ms, "lat_estado_ms": self.state_latency_ms,
                "posicao_observada": self.observed_position, "feedback": self.feedback, "motivo": self.reason,
                "tardio": self.late, "local": self.local, "notas": list(self.notes)}


class SwitchBoard:
    def __init__(self, switches: dict[str, dict[str, Any]], routes: dict[str, Any], node_id: str, session_id: str,
                 ack_wait_ms: float, state_wait_ms: float, stale_ms: float, retained: int) -> None:
        self.routes = routes
        self.node_id = node_id
        self.session_id = session_id
        self.ack_wait = ack_wait_ms / 1000.0
        self.state_wait = state_wait_ms / 1000.0
        self.stale_s = stale_ms / 1000.0
        self.retained = retained
        self.switches: dict[str, SwitchRecord] = {
            sid: SwitchRecord(switch_id=sid, asset_id=s["asset_id"], route=s.get("route"),
                              producer_id=s.get("producer_id")) for sid, s in switches.items()}
        self.commands: OrderedDict[str, CommandRecord] = OrderedDict()
        self.blocked: list[dict[str, Any]] = []
        self.lockout_events: list[tuple[str, bool]] = []
        self._active: set[str] = set()      # comandos cujo prazo local ainda corre
        self._counter = 0
        self.dirty_switches: set[str] = set()
        self.dirty_commands: set[str] = set()
        self.dirty_blocked = False

    # ---------------------------------------------------------------- estado
    def forget_state(self, switch_id: str) -> None:
        """Nova origem do M6 para a chave: a posição relatada pelo dispositivo anterior deixa de valer.

        A chave volta a "desconhecida" até o novo M6 relatar; nada é inferido da troca."""
        sw = self.switches[switch_id]
        sw.position, sw.quality, sw.feedback, sw.observed_at = "unknown", "desconhecido", None, None
        sw.rx_ms = sw.rx_mono = None
        sw.node_id = sw.session_id = None
        sw.last_sequence = None
        sw.state_command_id = None
        sw.lockout = None
        self.dirty_switches.add(switch_id)

    def apply_state(self, data: dict[str, Any], node_id: str, session_id: str, sequence: int,
                    mono: float, wall_ms: float) -> str:
        """Aplica um `switch_state` validado. Resultado diagnosticável."""
        sw = self.switches.get(data["switch_id"])
        if sw is None:
            return "chave_sem_vinculo"
        if sw.producer_id is not None and node_id != sw.producer_id:
            return "origem_sem_vinculo"           # outra origem não substitui o estado válido
        if sw.session_id == session_id and sw.last_sequence is not None and sequence <= sw.last_sequence:
            # Retorno atrasado: concilia com o histórico do comando, sem regredir a posição.
            self._reconcile_state(sw, data, mono, wall_ms, stale=True)
            return "estado_tardio"
        if sw.session_id != session_id:
            sw.session_id = session_id
        sw.node_id = node_id
        sw.last_sequence = sequence
        if data["position"] != sw.position:
            sw.changed_ms = wall_ms
        sw.position = data["position"]
        sw.feedback = data["feedback"]
        sw.observed_at = data["observed_at"]
        sw.state_command_id = data["command_id"]
        if "lockout" in data and data["lockout"] != sw.lockout:
            if data["lockout"] is not None and sw.lockout is not None or data["lockout"]:
                self.lockout_events.append((sw.switch_id, data["lockout"]))
            sw.lockout = data["lockout"]
        sw.rx_ms = wall_ms
        sw.rx_mono = mono
        sw.quality = "atual"
        sw.reports += 1
        self.dirty_switches.add(sw.switch_id)
        self._reconcile_state(sw, data, mono, wall_ms, stale=False)
        return "aplicado"

    def _reconcile_state(self, sw: SwitchRecord, data: dict[str, Any], mono: float, wall_ms: float, stale: bool) -> None:
        command_id = data["command_id"]
        cmd = self.commands.get(command_id) if command_id else None
        if cmd is None or cmd.switch_id != sw.switch_id or cmd.status == "state_observed":
            return
        compatible = data["position"] == EXPECTED_POSITION[cmd.action]
        if data.get("echo") and not stale and cmd.ack_status is None:
            # Perfil sem aceite separado (TR-06): o estado que ecoa o pedido é a resposta do M6.
            cmd.ack_status = "eco"
            cmd.ack_ms = wall_ms
            if cmd.sent_mono is not None:
                cmd.ack_latency_ms = round((mono - cmd.sent_mono) * 1000.0, 1)
        if (data.get("lockout") and not compatible and cmd.action == "close" and not stale
                and cmd.status in ("sent", "accepted", "unconfirmed")):
            cmd.status = "rejected"
            cmd.reason = "recusado pelo M6: chave bloqueada por proteção (TRIP ativo)"
            cmd.observed_position = data["position"]
            cmd.feedback = data["feedback"]
            cmd.notes.append("M6 respondeu ao pedido com a chave aberta e bloqueadaTrip=true.")
            self.dirty_commands.add(cmd.command_id)
            self._release(cmd)
            return
        if stale:
            if not compatible:
                return                              # estado antigo divergente nada acrescenta
            cmd.notes.append("Retorno de estado correlacionado chegou fora de ordem; posição atual preservada.")
        self.dirty_commands.add(cmd.command_id)
        if cmd.status == "rejected":
            if compatible:
                cmd.notes.append("Estado compatível correlacionado após rejeição: retornos contraditórios do M6.")
            return
        if compatible:
            after_deadline = cmd.sent_mono is not None and mono - cmd.sent_mono > self.state_wait
            if cmd.status == "unconfirmed" and after_deadline:
                cmd.late = True
                cmd.notes.append("Estado compatível recebido após o prazo local (confirmação tardia).")
            elif cmd.ack_status is None:
                cmd.notes.append("Estado correlacionado recebido sem aceite prévio.")
            cmd.status = "state_observed"
            cmd.observed_position = data["position"]
            cmd.feedback = data["feedback"]
            cmd.state_ms = wall_ms
            if cmd.sent_mono is not None:
                cmd.state_latency_ms = round((mono - cmd.sent_mono) * 1000.0, 1)
            if data["feedback"] != "contact_sensor":
                cmd.notes.append(f"Feedback '{data['feedback']}': não é medição mecânica independente do contato.")
            self._release(cmd)
        else:
            cmd.observed_position = data["position"]
            cmd.feedback = data["feedback"]
            cmd.notes.append(f"Estado correlacionado divergente da ação: posição informada '{data['position']}'.")
            if cmd.status in PENDING:
                cmd.status = "unconfirmed"
                cmd.reason = "estado correlacionado divergente da ação solicitada"
                self._release(cmd)
        self.dirty_commands.add(cmd.command_id)

    # -------------------------------------------------------------- comandos
    def _block(self, switch_id: str, action: str, code: str, message: str, wall_ms: float) -> CommandBlocked:
        self.blocked.append({"t": wall_ms, "chave": switch_id, "acao": action, "codigo": code, "mensagem": message})
        del self.blocked[:-50]
        self.dirty_blocked = True
        return CommandBlocked(code, message)

    def request(self, switch_id: str, action: str, wall_ms: float, accepting: bool = True) -> CommandRecord:
        """Valida e registra uma solicitação ANTES de qualquer transmissão."""
        if action not in EXPECTED_POSITION:
            raise self._block(switch_id, str(action), "acao_desconhecida", "Ação desconhecida: use abrir ou fechar.", wall_ms)
        sw = self.switches.get(switch_id)
        if sw is None:
            raise self._block(switch_id, action, "chave_sem_vinculo", "Chave sem vínculo no catálogo.", wall_ms)
        if not accepting:
            raise self._block(switch_id, action, "servico_indisponivel", "Serviço não está aceitando solicitações.", wall_ms)
        if sw.route is None or sw.route not in self.routes:
            raise self._block(switch_id, action, "destino_nao_configurado",
                              "Destino da chave não configurado: revisar rota no catálogo.", wall_ms)
        if sw.pending_command_id is not None:
            raise self._block(switch_id, action, "comando_pendente",
                              f"Já existe solicitação em andamento para {switch_id} ({sw.pending_command_id}).", wall_ms)
        self._counter += 1
        command_id = f"{self.node_id}-{self.session_id}-cmd{self._counter:03d}"
        route = self.routes[sw.route]
        cmd = CommandRecord(command_id=command_id, switch_id=switch_id, action=action,
                            destination=f"{sw.route} ({route['host']}:{route['port']})", requested_ms=wall_ms)
        self.commands[command_id] = cmd
        while len(self.commands) > self.retained:
            old_id, old = next(iter(self.commands.items()))
            if old.status in PENDING:
                break
            del self.commands[old_id]
        sw.pending_command_id = command_id
        sw.last_command_id = command_id
        self._active.add(command_id)
        self.dirty_switches.add(switch_id)
        self.dirty_commands.add(command_id)
        return cmd

    def mark_sent(self, cmd: CommandRecord, mono: float, wall_ms: float) -> None:
        cmd.status = "sent"
        cmd.sent_mono = mono
        cmd.sent_ms = wall_ms
        self.dirty_commands.add(cmd.command_id)

    def mark_send_failed(self, cmd: CommandRecord, detail: str) -> None:
        cmd.status = "rejected"
        cmd.local = True
        cmd.reason = f"falha local de transmissão: {detail}"
        self._release(cmd)
        self.dirty_commands.add(cmd.command_id)

    def _release(self, cmd: CommandRecord) -> None:
        cmd.slot_released = True
        self._active.discard(cmd.command_id)
        sw = self.switches.get(cmd.switch_id)
        if sw is not None and sw.pending_command_id == cmd.command_id:
            sw.pending_command_id = None
            self.dirty_switches.add(sw.switch_id)

    def apply_ack(self, data: dict[str, Any], mono: float, wall_ms: float) -> str:
        cmd = self.commands.get(data["command_id"])
        if cmd is None:
            return "ack_sem_comando"
        if cmd.switch_id != data["switch_id"]:
            cmd.notes.append(f"Retorno com chave divergente ({data['switch_id']}) ignorado.")
            self.dirty_commands.add(cmd.command_id)
            return "ack_chave_divergente"
        status = data["status"]
        first = cmd.ack_status is None
        if first:
            cmd.ack_status = status
            cmd.ack_ms = wall_ms
            if cmd.sent_mono is not None:
                cmd.ack_latency_ms = round((mono - cmd.sent_mono) * 1000.0, 1)
        elif status != cmd.ack_status:
            cmd.notes.append(f"Retorno adicional '{status}' difere do primeiro ('{cmd.ack_status}').")
        self.dirty_commands.add(cmd.command_id)
        if status == "rejected":
            if cmd.status == "state_observed":
                cmd.notes.append("Rejeição recebida após estado compatível: retornos contraditórios do M6.")
                return "ack_contraditorio"
            if cmd.status == "unconfirmed":
                cmd.late = True
                cmd.notes.append("Rejeição recebida após o prazo local.")
            cmd.status = "rejected"
            cmd.reason = data["reason"]
            self._release(cmd)
            return "rejeitado"
        if status == "duplicate":
            cmd.notes.append("M6 reconheceu a solicitação como repetição (sem reaplicar a ação).")
        if cmd.status == "sent":
            cmd.status = "accepted"
            return "aceito"
        if cmd.status == "unconfirmed":
            cmd.notes.append("Aceite recebido após o prazo local; a posição continua sem confirmação.")
            return "aceite_tardio"
        return "ack_registrado"

    # ----------------------------------------------------------------- tempo
    def tick(self, mono: float) -> None:
        """Prazos locais de comando e atualidade do estado das chaves."""
        for command_id in list(self._active):
            cmd = self.commands.get(command_id)
            if cmd is None:
                self._active.discard(command_id)
                continue
            if cmd.sent_mono is None:
                continue
            elapsed = mono - cmd.sent_mono
            if cmd.status == "sent" and elapsed >= self.ack_wait:
                cmd.status = "unconfirmed"
                cmd.reason = "sem aceite em %.0f ms" % (self.ack_wait * 1000)
                self.dirty_commands.add(cmd.command_id)
            elif cmd.status == "accepted" and elapsed >= self.state_wait:
                cmd.status = "unconfirmed"
                cmd.reason = "aceito, mas sem estado correlacionado em %.0f ms" % (self.state_wait * 1000)
                self.dirty_commands.add(cmd.command_id)
            if cmd.status == "unconfirmed" and not cmd.slot_released and elapsed >= self.state_wait:
                sw = self.switches.get(cmd.switch_id)
                if sw is not None and sw.rx_mono is not None and sw.rx_mono >= cmd.sent_mono \
                        and sw.position == EXPECTED_POSITION[cmd.action]:
                    cmd.notes.append("Posição compatível observada sem correlação: causalidade com o comando não comprovada.")
                cmd.notes.append("Prazo local encerrado: o datagrama não é cancelado e a atuação pode ocorrer depois.")
                self._release(cmd)
                self.dirty_commands.add(cmd.command_id)
        for sw in self.switches.values():
            if sw.quality == "atual" and sw.rx_mono is not None and mono - sw.rx_mono > self.stale_s:
                sw.quality = "desatualizado"   # silêncio não altera a posição informada
                self.dirty_switches.add(sw.switch_id)

    def pending_count(self) -> int:
        return sum(1 for c in self.commands.values() if c.status in PENDING)
