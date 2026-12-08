"""Coordenador de aplicação: único dono das mutações do estado do M3.

Recepção, solicitações da interface e temporizadores produzem ENTRADAS; só o
coordenador muta o domínio. Não há coleções mutáveis compartilhadas com o
navegador: a interface recebe snapshot + deltas identificados por revisão.

Contabilidade auditável (memorial, campanha de verificação):
  N_rx = N_rejeitado + N_duplicado + N_admitido + N_descartado_antes   (por endpoint)
  N_admitido = N_processado + N_descartado_na_fila + Q_final − Q_inicial   (por fila)

O coordenador é síncrono e recebe o relógio por injeção: os testes o conduzem
sem rede e sem tempo real; `backend/runtime.py` o liga a UDP/HTTP/WebSocket.
"""
from __future__ import annotations

import ipaddress
import re
import time
from collections import Counter, OrderedDict, deque
from typing import Any, Callable

from ..adapters import canonical
from ..adapters.cep_ingress import CepIngress
from ..adapters.m6_tr06 import Tr06M6Profile
from ..adapters.cep_wire import CepEnd, CepManifest, CepSnapshot
from ..adapters.profiles import DeclarativeRmsProfile, HeitorM1Profile, M2UriProfile, M4ReportProfile
from ..adapters.strict_json import Reject, loads_strict, wire
from ..domain.catalog import Catalog, CatalogError, load_catalog
from ..domain.cep import CepProducerState
from ..domain.m4_report import M4ReportBoard
from ..domain.measurements import Inventory, MeasurementIn
from ..domain.supervision import GeoEventBoard, ParameterBlocked, ParameterBoard, ProtectionBoard
from ..domain.switching import CommandBlocked, M6OriginBlocked, SwitchBoard
from ..settings import Settings

M6_EXTERNAL_ROUTE = "m6_externo"
EXTERNAL_ID = re.compile(r"[A-Za-z0-9_.:-]{1,32}")
QUALITY_M4 ={"desconhecido": "unknown", "atual": "good", "desatualizado": "stale"}
COMMAND_M4 = {"requested": "sent", "sent": "sent", "accepted": "accepted", "state_observed": "state_observed",
              "rejected": "rejected", "unconfirmed": "unconfirmed"}
DEGRADATION_HOLD_S = 10.0     # recuperação verificada: sem reincidência nesse intervalo


class Journal:
    """Registro finito com política de remoção declarada (o mais antigo sai)."""

    def __init__(self, maxlen: int) -> None:
        self.items: deque = deque(maxlen=maxlen)
        self.total = 0
        self._sent = 0

    def append(self, item: dict[str, Any]) -> None:
        self.items.append(item)
        self.total += 1

    def take_new(self) -> list[dict[str, Any]]:
        n = min(self.total - self._sent, len(self.items))
        self._sent = self.total
        return list(self.items)[-n:] if n else []

    def tail(self, n: int) -> list[dict[str, Any]]:
        return list(self.items)[-n:]


class LatencyStats:
    """Distribuição empírica com resolução de 1 ms (não é WCET)."""

    LIMIT = 10000

    def __init__(self) -> None:
        self.hist = [0] * (self.LIMIT + 2)
        self.count = 0
        self.total = 0.0
        self.maximum = 0.0

    def add(self, ms: float) -> None:
        self.hist[min(max(int(ms), 0), self.LIMIT + 1)] += 1
        self.count += 1
        self.total += ms
        if ms > self.maximum:
            self.maximum = ms

    def percentile(self, p: float) -> float | None:
        if not self.count:
            return None
        target = max(1, int(-(-self.count * p // 100)))
        acc = 0
        for ms, n in enumerate(self.hist):
            acc += n
            if acc >= target:
                return float(ms + 1)       # limite superior do intervalo de 1 ms (conservador)
        return float(self.LIMIT + 1)

    def summary(self) -> dict[str, Any]:
        return {"n": self.count, "media_ms": round(self.total / self.count, 2) if self.count else None,
                "p50_ms": self.percentile(50), "p95_ms": self.percentile(95), "p99_ms": self.percentile(99),
                "max_ms": round(self.maximum, 2) if self.count else None}


class Coordinator:
    def __init__(self, settings: Settings, clock: Callable[[], float] = time.monotonic,
                 wall: Callable[[], float] = time.time,
                 sender: Callable[[str, bytes], None] | None = None) -> None:
        self.s = settings
        self.clock = clock
        self._mono0 = clock()
        self._wall0_ms = wall() * 1000.0
        self.sender = sender or (lambda route, payload: None)
        self.wake: Callable[[], None] = lambda: None
        L = settings.limits
        self.limits = L
        self.journal = Journal(L["events_retained"])
        self.state = "INICIALIZANDO"
        self.state_since_ms = self._wall0_ms
        self.config_problems: list[str] = list(settings.problems)
        self.degradations: dict[str, dict[str, Any]] = {}
        self.service_dirty = True

        try:
            self.catalog: Catalog = load_catalog(settings.catalog_raw, settings.routes)
        except CatalogError as exc:
            self.config_problems.extend(exc.problems)
            self.catalog = Catalog(revision="invalido", raw={"assets": [], "mus": [], "switches": [], "nodes": [],
                                                              "edges": []})
        urgent = settings.network.get("rms_urgent_projection", {})
        self.inventory = Inventory(L["max_mus"], L["history_seconds"], urgent.get("bucket_ms", 50),
                                   urgent.get("maximum_points_per_series_60_seconds", 3601), L["state_stale_ms"],
                                   self.catalog.mu_asset, self.catalog.mu_producer)
        self.switchboard = SwitchBoard(self.catalog.switches, settings.routes, settings.node_id, settings.session_id,
                                       L["ack_wait_ms"], L["state_wait_ms"], L["state_stale_ms"], L["commands_retained"])
        self.protection = ProtectionBoard(L["events_retained"])
        self.geo = GeoEventBoard(self.catalog, L["events_retained"])
        self.params = ParameterBoard(settings.network.get("m2", {}), settings.m2_profile, settings.routes,
                                     settings.fanout("M3_parameter_100_11"), L["commands_retained"])
        self.envelopes = canonical.EnvelopeFactory(3, settings.node_id, settings.session_id)

        # Perfil M6 no formato TR-06 (atuador com CMD_CHAVE/EST_CHAVE) para as chaves configuradas.
        tr06_cfg = settings.network.get("m6_tr06", {})
        self.m6tr06: Tr06M6Profile | None = None
        if tr06_cfg.get("enabled", False):
            self.m6tr06 = Tr06M6Profile(tr06_cfg)
            for switch_id, external in self.m6tr06.switches.items():
                sw = self.switchboard.switches.get(switch_id)
                if sw is None:
                    self.config_problems.append(f"perfil M6 TR-06: chave {switch_id} fora do catálogo")
                    continue
                if self.m6tr06.route not in settings.routes:
                    self.config_problems.append(f"perfil M6 TR-06: rota {self.m6tr06.route} não configurada")
                sw.protocol, sw.external_id = "m6-tr06", external
                sw.route, sw.producer_id = self.m6tr06.route, self.m6tr06.node_id(external)

        # Origem do M6 por chave: a configuração de partida (o simulador, na demonstração) ou um M6 externo
        # no formato TR-06, escolhido na interface sem reiniciar o backend.
        self._m6_startup = {sid: (sw.protocol, sw.external_id, sw.route, sw.producer_id)
                            for sid, sw in self.switchboard.switches.items()}
        self.m6_external: dict[str, Any] = {"host": None, "porta": 5006, "filtrar_origem": True, "chaves": {}}
        self.on_route_change: Callable[[str, str, int], None] = lambda name, host, port: None
        self.m6_dirty = False
        ext_cfg = settings.network.get("m6_externo", {})
        if ext_cfg.get("host") and ext_cfg.get("switches"):
            try:
                self.set_m6_origin(ext_cfg["host"], ext_cfg.get("port", 5006), ext_cfg.get("filtrar_origem", True),
                                   ext_cfg["switches"], startup=True)
            except M6OriginBlocked as exc:
                self.config_problems.append(f"m6_externo: {exc.message}")

        # Perfis de entrada (seleção explícita).
        m1_cfg = settings.network.get("m1_heitor", {})
        self.m1 = HeitorM1Profile(settings.m1_profile, m1_cfg) if m1_cfg.get("enabled", True) else None
        self.m1_on_main = bool(m1_cfg.get("accept_on_main_port", False))
        self.m2 = M2UriProfile(settings.m2_profile, settings.network.get("m2", {}).get("mu_ids", {}))
        # Relatório do M4: IED = idMU na numeração do M1/M2.
        self.m4in = M4ReportProfile({**settings.network.get("m2", {}).get("mu_ids", {}), **m1_cfg.get("mu_ids", {})})
        self.m4report = M4ReportBoard(L["events_retained"])
        self.external: dict[str, DeclarativeRmsProfile] = {}
        for _endpoint, prof in settings.external_profiles:
            try:
                loaded = DeclarativeRmsProfile(prof)
                self.external[loaded.profile_id] = loaded
            except (ValueError, KeyError) as exc:      # erro de um perfil isolado bloqueia só essa interface
                self.config_problems.append(f"perfil externo inválido: {exc}")

        # CEP: adaptador (montagem) + estado por produtor lógico configurado.
        self.cep_limits = settings.cep_limits
        self.cep_history = Journal(L["events_retained"])
        self.cep_producers: dict[str, CepProducerState] = {}
        self._cep_producer_cfg = settings.network.get("m5_cep_producers", [{"id": "m5", "hosts": ["*"]}])
        for prod in self._cep_producer_cfg:
            self.cep_producers[prod["id"]] = CepProducerState(prod["id"], self.cep_limits, self.cep_history)
        self.cep_remote: dict[str, Any] | None = None    # estatísticas do adaptador CEP em processo dedicado
        self.cep_dirty: set[str] = set()
        self.cep_removed: set[str] = set()
        self.cep_meta_dirty = True
        self._cep_quality: dict[str, str] = {}
        self.cep_stats = Counter()

        # Filas limitadas por classe.
        self.q_tel: deque = deque()
        self.q_evt: deque = deque()
        self.q_ctl: deque = deque()
        self.q_cep: deque = deque()
        self.q_cep_ctl: deque = deque()
        self.queues = {
            "telemetria": {"cap": L["telemetry_queue"], "q": self.q_tel},
            "eventos": {"cap": L["event_queue"], "q": self.q_evt},
            "controle": {"cap": L["control_queue"], "q": self.q_ctl},
            "cep_snapshots": {"cap": self.cep_limits.complete_snapshot_queue, "q": self.q_cep},
            "cep_controle": {"cap": self.cep_limits.control_queue, "q": self.q_cep_ctl},
        }
        for q in self.queues.values():
            q.update(admitido=0, processado=0, descartado_fila=0, descartado_idade=0, recusado=0, max=0)
        self.rx: dict[str, dict[str, int]] = {}
        self.reject_codes: Counter = Counter()
        self.recent_rejects: deque = deque(maxlen=200)
        self.outcomes: Counter = Counter()
        self.tx: dict[str, dict[str, int]] = {}
        self.max_datagram = L["max_datagram_bytes"]
        self.max_depth = L["max_json_depth"]
        self.tel_max_age = L["telemetry_max_age_ms"] / 1000.0
        self._dedup: OrderedDict = OrderedDict()
        self._dedup_cap = L["dedup_entries"]
        self._dedup_ttl = float(L["dedup_ttl_seconds"])
        # Adaptador CEP no próprio processo (testes / modo local); em produção roda em processo dedicado.
        self.cep_ingress = CepIngress(self.cep_limits, self._cep_producer_cfg, self.max_depth,
                                      endpoint=self._endpoint("cep"), reject_codes=self.reject_codes,
                                      recent=self.recent_rejects, stats=self.cep_stats, wall_ms=self.wall_ms)
        self.assembler = self.cep_ingress.assembler

        # Saída M4 (supervisor_state por ativo).
        self.m4_queue: deque = deque()
        self.m4_cap = L["m4_output_queue"]
        self.m4_lost = 0
        self.m4_sent = 0
        self._m4_last: dict[str, tuple] = {}
        self._m4_updated: dict[str, str | None] = {}
        self._m4_next_summary = self._mono0
        self.m4_period = L.get("m4_summary_period_ms", 1000) / 1000.0

        # Interface local: revisões, clientes e instrumentação de latência.
        self.rev = 0
        self._rev_rx: list[float] = []
        self._rev_new_mus: list[tuple[str, float]] = []
        self.lat_pending: OrderedDict[int, tuple[list[float], list[tuple[str, float]]]] = OrderedDict()
        self.clients: dict[str, dict[str, Any]] = {}
        self._client_seq = 0
        self._stats_next = self._mono0
        self.stats_dirty = True
        self.sockets: dict[str, Any] = {}
        self.discoveries: list[dict[str, Any]] = []

        if self.config_problems and not self.catalog.assets:
            self._set_state("FALHA DE CONFIGURAÇÃO")
        for problem in self.config_problems:
            self.log("erro", "configuração", problem)

    # ------------------------------------------------------------ utilidades
    def wall_ms(self, mono: float | None = None) -> float:
        return self._wall0_ms + ((self.clock() if mono is None else mono) - self._mono0) * 1000.0

    def log(self, level: str, source: str, text: str, mono: float | None = None) -> None:
        self.journal.append({"t": round(self.wall_ms(mono)), "nivel": level, "origem": source, "texto": text})

    def _set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.state_since_ms = self.wall_ms()
            self.service_dirty = True
            self.log("info", "serviço", f"Estado do serviço: {state}")

    def start(self) -> None:
        """PARADO -> INICIALIZANDO -> OPERACIONAL somente com configuração local válida."""
        if self.state in ("PARADO", "ENCERRANDO"):
            self._set_state("INICIALIZANDO")
        if self.state == "INICIALIZANDO":
            self._set_state("OPERACIONAL")

    def stop(self) -> None:
        """ENCERRANDO: impede novas solicitações e registra comandos sem conclusão.
        Não representa cancelamento de atuação já transmitida."""
        self._set_state("ENCERRANDO")
        for cmd in self.switchboard.commands.values():
            if cmd.status in ("requested", "sent", "accepted"):
                self.log("aviso", "comando", f"Encerramento com comando sem conclusão: {cmd.command_id} ({cmd.status})")

    @property
    def accepting(self) -> bool:
        return self.state in ("OPERACIONAL", "DEGRADADO")

    def degrade(self, cause: str, detail: str, mono: float | None = None, hold: bool = False) -> None:
        """Registra causa, instante e detalhe. `hold` mantém a causa até reinício (ex.: porta indisponível)."""
        mono = self.clock() if mono is None else mono
        entry = self.degradations.get(cause)
        if entry is None:
            self.degradations[cause] = {"causa": cause, "detalhe": detail, "desde_ms": round(self.wall_ms(mono)),
                                        "ultima_mono": float("inf") if hold else mono, "ocorrencias": 1,
                                        "permanente": hold}
            self.log("aviso", "serviço", f"Degradação: {cause} — {detail}", mono)
            self.service_dirty = True
            if self.state == "OPERACIONAL":
                self._set_state("DEGRADADO")
        else:
            if not entry["permanente"]:
                entry["ultima_mono"] = mono
            entry["ocorrencias"] += 1
            entry["detalhe"] = detail

    def _reject(self, endpoint: str, addr: tuple, exc: Reject, nbytes: int, mono: float) -> None:
        self.rx[endpoint]["rejeitado"] += 1
        self.reject_codes[exc.code] += 1
        self.recent_rejects.append({"t": round(self.wall_ms(mono)), "endpoint": endpoint,
                                    "origem": f"{addr[0]}:{addr[1]}", "codigo": exc.code,
                                    "detalhe": exc.detail[:160], "bytes": nbytes})
        self.stats_dirty = True

    def _endpoint(self, name: str) -> dict[str, int]:
        ep = self.rx.get(name)
        if ep is None:
            ep = self.rx[name] = {"rx": 0, "rejeitado": 0, "duplicado": 0, "admitido": 0, "descartado_antes": 0}
        return ep

    def _admit(self, cls: str, item: tuple, ep: dict[str, int], mono: float) -> None:
        q = self.queues[cls]
        queue: deque = q["q"]
        if len(queue) >= q["cap"]:
            if cls == "telemetria":
                queue.popleft()                    # descartar a mais antiga, contando a perda
                q["descartado_fila"] += 1
                self.degrade("fila_telemetria", "fila de telemetria cheia: amostra mais antiga descartada", mono)
            else:
                ep["descartado_antes"] += 1        # não admitida: histórico/retorno incompleto sinalizado
                self.degrade(f"fila_{cls}", f"fila de {cls} cheia: entrada não admitida", mono)
                return
        queue.append(item)
        ep["admitido"] += 1
        q["admitido"] += 1
        if len(queue) > q["max"]:
            q["max"] = len(queue)
        self.wake()

    def _is_duplicate(self, key: tuple, mono: float) -> bool:
        cache = self._dedup
        seen = cache.get(key)
        if seen is not None and mono - seen <= self._dedup_ttl:
            return True
        cache[key] = mono
        cache.move_to_end(key)
        while len(cache) > self._dedup_cap:
            cache.popitem(last=False)
        return False

    # --------------------------------------------------------------- entradas
    def on_main(self, data: bytes, addr: tuple, mono: float | None = None, endpoint: str = "principal") -> None:
        """Porta principal (5003): SCTR-JSON, URI do M2, EST_CHAVE do M6 TR-06, relatório do M4 e M1 achatado.
        Quando o CEP divide a mesma porta, a runtime separa os datagramas CEP antes de chegar aqui.
        As portas da escuta tolerante usam o mesmo tratamento, contadas no próprio endpoint."""
        mono = self.clock() if mono is None else mono
        ep = self._endpoint(endpoint)
        ep["rx"] += 1
        try:
            obj = loads_strict(data, self.max_datagram, self.max_depth)
            if "protocol" in obj:
                self._ingest_canonical(canonical.validate(obj), addr, mono, ep)
            elif self.m1 is not None and obj.get("URI") in self.m1.URIS:    # M1 v0.2 (99/1, 99/2)
                self._admit("telemetria", ("medicao", mono, self.m1.normalize(obj, addr, mono)), ep, mono)
            elif "URI" in obj:
                kind, record = self.m2.normalize(obj, addr, self.wall_ms(mono))
                if kind == "retorno_parametro":
                    self._admit("controle", ("param_answer", mono, record), ep, mono)
                else:
                    self._admit("eventos", ("m2", mono, record), ep, mono)
            elif obj.get("tipo") == "EST_CHAVE" and self.m6tr06 is not None:
                self._ingest_tr06(obj, addr, mono, ep)
            elif self.m4in.matches(obj):
                self._admit("eventos", ("m4_relatorio", mono, self.m4in.normalize(obj, addr, self.wall_ms(mono))), ep, mono)
            elif self.m1 is not None and self.m1_on_main and self.m1.matches(obj):
                self._admit("telemetria", ("medicao", mono, self.m1.normalize(obj, addr, mono)), ep, mono)
            else:
                raise Reject("sem_perfil", "estrutura sem perfil admitido nesta porta")
        except Reject as exc:
            self._reject(endpoint, addr, exc, len(data), mono)

    def cross_port_duplicate(self, endpoint: str) -> None:
        """Cópia de um datagrama que já chegou por outra porta do M3 (escuta tolerante): contada, não tratada."""
        ep = self._endpoint(endpoint)
        ep["rx"] += 1
        ep["duplicado"] += 1
        self.stats_dirty = True

    def _ingest_canonical(self, env: dict[str, Any], addr: tuple, mono: float, ep: dict[str, int]) -> None:
        if self._is_duplicate((env["node_id"], env["session_id"], env["message_id"]), mono):
            ep["duplicado"] += 1
            return
        kind, data = env["type"], env["data"]
        if kind == "measurement":
            m = MeasurementIn(t_rx=mono, profile=canonical.PROFILE_ID, origin=f"{addr[0]}:{addr[1]}",
                              mu_id=data["mu_id"], samples=data["samples"], node_id=env["node_id"],
                              session_id=env["session_id"], sequence=env["sequence"], message_id=env["message_id"],
                              producer_time=data["measured_at"],
                              producer_time_kind="utc" if data["measured_at"] else "desconhecido")
            self._admit("telemetria", ("medicao", mono, m), ep, mono)
        elif kind in ("protection", "geographic_event"):
            self._admit("eventos", (kind, mono, env), ep, mono)
        elif kind in ("switch_state", "command_ack"):
            self._admit("controle", (kind, mono, env), ep, mono)
        else:
            raise Reject("tipo_nao_consumido", f"{kind} não é entrada do M3")

    def on_m6tr06(self, data: bytes, addr: tuple, mono: float | None = None) -> None:
        """Endpoint dos estados EST_CHAVE (103/1) publicados pelo M6 TR-06 (broadcast na porta 5002)."""
        mono = self.clock() if mono is None else mono
        ep = self._endpoint("m6_tr06")
        ep["rx"] += 1
        try:
            if self.m6tr06 is None:
                raise Reject("sem_perfil", "perfil M6 TR-06 desabilitado")
            obj = loads_strict(data, self.max_datagram, self.max_depth)
            self._ingest_tr06(obj, addr, mono, ep)
        except Reject as exc:
            self._reject("m6_tr06", addr, exc, len(data), mono)

    def _ingest_tr06(self, obj: dict[str, Any], addr: tuple, mono: float, ep: dict[str, int]) -> None:
        d = self.m6tr06.normalize(obj, addr)
        sw = self.switchboard.switches[d["switch_id"]]
        cmd_id = self.m6tr06.command_for(d["request"])
        # Heartbeats repetem o último idRequisicao processado: só há correlação com o comando pendente.
        echo = cmd_id is not None and sw.pending_command_id == cmd_id
        data = {"switch_id": d["switch_id"], "position": d["position"], "observed_at": None,
                "feedback": d["feedback"], "command_id": cmd_id if echo else None,
                "lockout": d["lockout"], "echo": echo}
        self._admit("controle", ("switch_state", mono, {"data": data, "node_id": d["node_id"],
                                                        "session_id": d["session_id"], "sequence": d["sequence"]}),
                    ep, mono)

    def on_m1(self, data: bytes, addr: tuple, mono: float | None = None) -> None:
        """Endpoint dedicado ao perfil M1 achatado (seleção por endpoint)."""
        mono = self.clock() if mono is None else mono
        ep = self._endpoint("m1")
        ep["rx"] += 1
        try:
            if self.m1 is None:
                raise Reject("sem_perfil", "perfil M1 desabilitado")
            obj = loads_strict(data, self.max_datagram, self.max_depth)
            self._admit("telemetria", ("medicao", mono, self.m1.normalize(obj, addr, mono)), ep, mono)
        except Reject as exc:
            self._reject("m1", addr, exc, len(data), mono)

    def on_external(self, profile_id: str, data: bytes, addr: tuple, mono: float | None = None) -> None:
        mono = self.clock() if mono is None else mono
        name = f"externo:{profile_id}"
        ep = self._endpoint(name)
        ep["rx"] += 1
        try:
            profile = self.external.get(profile_id)
            if profile is None:
                raise Reject("sem_perfil", profile_id)
            obj = loads_strict(data, self.max_datagram, self.max_depth)
            self._admit("telemetria", ("medicao", mono, profile.normalize(obj, addr, mono)), ep, mono)
        except Reject as exc:
            self._reject(name, addr, exc, len(data), mono)

    def on_cep(self, data: bytes, addr: tuple, mono: float | None = None) -> None:
        """Entrada CEP (53005). Nenhum caminho deste método emite resposta UDP ao M5."""
        mono = self.clock() if mono is None else mono
        self._cep_outputs(self.cep_ingress.handle(data, addr, mono), mono)
        self.stats_dirty = True

    def _cep_outputs(self, outputs: list[tuple], mono: float) -> None:
        for out in outputs:
            kind = out[0]
            if kind == "snap":
                self._queue_cep("cep_snapshots", ("cep_full", out[1].t_complete, out[1]), mono)
            elif kind == "ctl":
                self._queue_cep("cep_controle", ("cep_ctl", out[1].t_rx, out[1]), mono)
            elif kind == "degrade":
                self.degrade(out[1], out[2], mono)
            elif kind == "expired":
                self._on_expired(out[1], mono)

    def on_cep_batch(self, batch: list[tuple]) -> None:
        """Lote do adaptador CEP em processo dedicado (ordem de admissão preservada)."""
        mono = self.clock()
        for item in batch:
            kind = item[0]
            if kind in ("snap", "ctl", "degrade"):
                self._cep_outputs([item], mono)
            elif kind == "expired":
                self._on_expired(item[1], mono)
            elif kind == "stats":
                remote = item[1]
                self.cep_remote = remote
                self.rx["cep"] = remote["ep"]
                self.cep_stats.clear()
                self.cep_stats.update(remote["estatisticas"])
                self.cep_meta_dirty = True
            elif kind == "socket":
                info = item[1]
                self.sockets["cep"] = info
                if not info.get("ok", False):
                    self.degrade("socket_cep", f"porta CEP {info['bind']} indisponível: {info.get('erro')}", mono, hold=True)
                elif info.get("rcvbuf_efetivo", 0) < self.cep_limits.socket_receive_buffer_minimum_bytes:
                    self.degrade("cep_buffer", f"SO_RCVBUF efetivo {info['rcvbuf_efetivo']} abaixo do mínimo de projeto", mono,
                                 hold=True)
                else:
                    self.log("info", "rede", f"Adaptador CEP em processo dedicado em {info['bind']} (SO_RCVBUF solicitado "
                             f"{info.get('rcvbuf_solicitado')}, efetivo {info.get('rcvbuf_efetivo')})", mono)
        self.stats_dirty = True

    def cep_worker_down(self) -> None:
        if self.state not in ("ENCERRANDO", "PARADO"):
            # Indisponibilidade CEP: estado preservado com idade/qualidade; recomeço não indica retomada elétrica.
            self.degrade("cep_adaptador", "adaptador CEP encerrado: entrada CEP indisponível; alarmes preservados", hold=True)
            if "cep" in self.sockets:
                self.sockets["cep"]["ok"] = False

    def _on_expired(self, expired: list[dict[str, Any]], mono: float) -> None:
        """Montagens encerradas incompletas: parciais aplicadas (perfil 0.5), expiradas ou superadas."""
        if not expired:
            return
        self.cep_meta_dirty = True
        lost = [e for e in expired if e["situacao"] in ("parcial", "expirada")]
        if lost:
            partial = sum(1 for e in lost if e["situacao"] == "parcial")
            self.degrade("cep_partes_perdidas", f"{len(lost)} versão(ões) CEP com partes ausentes no último ciclo"
                         + (f" ({partial} aplicada(s) parcialmente; casas não recebidas ficam 'não confirmadas')" if partial
                            else "; últimos estados completos preservados"), mono)
        for item in expired[:20]:
            what = {"parcial": ("encerrada pela versão seguinte; " if item.get("motivo") == "versao_mais_nova" else "")
                    + "aplicada parcialmente; casas da versão anterior não recebidas ficam 'não confirmadas'",
                    "expirada": "descartada; último estado completo preservado",
                    "superada": "encerrada por versão mais nova do mesmo alarme"}[item["situacao"]]
            self.log("aviso" if item["situacao"] != "superada" else "info", "CEP",
                     "Montagem incompleta: alarme %s numMsg %s, %s/%s partes; %s" % (
                         item["alarme"], item["num_msg"], item["partes_recebidas"], item["total_partes"], what), mono)
        if len(expired) > 20:
            self.log("aviso", "CEP", f"... e mais {len(expired) - 20} montagem(ns) incompleta(s) neste ciclo", mono)

    def _queue_cep(self, cls: str, item: tuple, mono: float) -> None:
        q = self.queues[cls]
        queue: deque = q["q"]
        if len(queue) >= q["cap"]:
            q["recusado"] += 1                     # completo, mas sem recurso de admissão: perda diagnosticada
            self.cep_stats[f"{cls}_cheia"] += 1
            self.degrade(cls, f"fila {cls} cheia: versão/controle CEP completo não admitido", mono)
            return
        queue.append(item)
        q["admitido"] += 1
        if len(queue) > q["max"]:
            q["max"] = len(queue)
        self.wake()

    # ----------------------------------------------------------- processamento
    def has_work(self) -> bool:
        return bool(self.q_ctl or self.q_evt or self.q_cep_ctl or self.q_cep or self.q_tel)

    def process(self, max_items: int = 256) -> int:
        """Aplica entradas admitidas ao domínio, por prioridade de classe."""
        done = 0
        mono = self.clock()
        wall = self.wall_ms(mono)
        while self.q_ctl and done < max_items:
            kind, t_rx, payload = self.q_ctl.popleft()
            self.queues["controle"]["processado"] += 1
            done += 1
            if kind == "switch_state":
                out = self.switchboard.apply_state(payload["data"], payload["node_id"], payload["session_id"],
                                                   payload["sequence"], t_rx, self.wall_ms(t_rx))
                for switch_id, locked in self.switchboard.lockout_events:
                    self.log("aviso" if locked else "info", "M6",
                             f"Chave {switch_id}: " + ("bloqueio por proteção informado pelo M6 (TRIP ativo)" if locked
                                                       else "bloqueio por proteção liberado pelo M6"), t_rx)
                self.switchboard.lockout_events.clear()
            elif kind == "command_ack":
                out = self.switchboard.apply_ack(payload["data"], t_rx, self.wall_ms(t_rx))
            else:
                out = self.params.apply_answer(payload, t_rx, self.wall_ms(t_rx))
            self.outcomes[out] += 1
            if out in ("chave_sem_vinculo", "origem_sem_vinculo", "ack_sem_comando", "retorno_sem_solicitacao"):
                self.log("aviso", "controle", f"Retorno não aplicado ({out})", t_rx)
        while self.q_evt and done < max_items:
            kind, t_rx, payload = self.q_evt.popleft()
            self.queues["eventos"]["processado"] += 1
            done += 1
            if kind == "protection":
                out = "protecao_" + self.protection.apply(payload["data"], payload["node_id"], payload["session_id"],
                                                          payload["sequence"], self.wall_ms(t_rx))
            elif kind == "geographic_event":
                out = "evento_" + self.geo.apply(payload["data"], payload["node_id"], self.wall_ms(t_rx))
                if out == "evento_conflito":
                    self.log("aviso", "M5", f"Evento {payload['data']['event_id']} repetido com conteúdo divergente", t_rx)
            elif kind == "m4_relatorio":
                result, notes = self.m4report.apply(payload)
                out = "m4_" + result
                for level, text in notes:
                    self.log(level, "M4", text, t_rx)
            else:
                result, notes = self.protection.apply_m2(payload, self.wall_ms(t_rx))
                out = "m2_" + result
                for level, text in notes:
                    self.log(level, "M2", text, t_rx)
            self.outcomes[out] += 1
        # CEP: controles de parte única não esperam montagens, mas a APLICAÇÃO segue a ordem de
        # admissão (instante monotônico) — um manifesto recebido depois de um alarme completo
        # não pode ser aplicado antes dele.
        while (self.q_cep_ctl or self.q_cep) and done < max_items:
            take_ctl = bool(self.q_cep_ctl) and (not self.q_cep or self.q_cep_ctl[0][1] <= self.q_cep[0][1])
            queue, name = (self.q_cep_ctl, "cep_controle") if take_ctl else (self.q_cep, "cep_snapshots")
            _kind, t_rx, msg = queue.popleft()
            self.queues[name]["processado"] += 1
            done += 1
            self._apply_cep(msg, t_rx)
        tel = self.queues["telemetria"]
        while self.q_tel and done < max_items:
            _kind, t_rx, m = self.q_tel.popleft()
            done += 1
            if mono - t_rx > self.tel_max_age:
                tel["descartado_idade"] += 1       # telemetria velha: descartada com contador explícito
                continue
            tel["processado"] += 1
            out = self.inventory.apply(m, self.wall_ms(t_rx))
            self.outcomes["medicao_" + out] += 1
            if out in ("criada", "atualizada"):
                self._rev_rx.append(t_rx)
                if out == "criada":
                    self._rev_new_mus.append((m.mu_id, t_rx))
                    bound = self.catalog.mu_asset.get(m.mu_id)
                    self.log("info", "inventário",
                             f"MU descoberta: {m.mu_id} (perfil {m.profile}, origem {m.origin}); "
                             + (f"vinculada a {bound}" if bound else "vínculo pendente no catálogo"), t_rx)
            elif out == "capacidade":
                self.degrade("capacidade_mus", f"limite de {self.inventory.max_mus} MUs atingido: {m.mu_id} não incorporada", mono)
            elif out == "origem_conflitante":
                self.reject_codes["origem_conflitante"] += 1
        if done:
            self._project_m4(mono, wall)
            self.stats_dirty = True
        return done

    def _apply_cep(self, msg: Any, t_rx: float) -> None:
        state = self.cep_producers[msg.producer]
        before = set(state.alarms)
        session_before = state.session
        wall = self.wall_ms(t_rx)
        if isinstance(msg, CepSnapshot):
            ok, why = state.apply_full(msg, wall)
            if ok:
                self.cep_dirty.add(f"{msg.producer}:{msg.alarme}")
                self.cep_stats["latencia_montagem_ms_ultima"] = round((msg.t_complete - msg.t_first) * 1000)
        elif isinstance(msg, CepEnd):
            ok, why = state.apply_end(msg, wall)
        elif isinstance(msg, CepManifest):
            ok, why = state.apply_manifest(msg, wall)
        else:
            ok, why = state.apply_start(msg, wall)
        self.outcomes["cep_" + why] += 1
        if why == "capacidade_alarmes":
            self.degrade("cep_capacidade", f"limite de {self.cep_limits.active_alarms} alarmes CEP ativos atingido", t_rx)
        after = set(state.alarms)
        for alarm_id in before - after:
            key = f"{msg.producer}:{alarm_id}"
            self.cep_removed.add(key)
            self.cep_dirty.discard(key)
        for alarm_id in after - before:
            key = f"{msg.producer}:{alarm_id}"
            self.cep_dirty.add(key)
            self.cep_removed.discard(key)
        if state.session != session_before and session_before is not None:
            self.log("aviso", "CEP", f"Sessão CEP substituída em {msg.producer}: não indica retomada elétrica", t_rx)
        self._cep_quality[msg.producer] = state.sync_quality(t_rx)
        self.cep_meta_dirty = True

    # ------------------------------------------------------------------ tempo
    def tick(self) -> None:
        """Temporizadores de aplicação (prazos, atualidade, expirações, resumo M4)."""
        mono = self.clock()
        wall = self.wall_ms(mono)
        self.switchboard.tick(mono)
        self.inventory.refresh_quality(mono)
        self.params.tick(mono)
        if self.cep_remote is None:                 # adaptador local; o dedicado expira no próprio processo
            expired, partial = self.cep_ingress.expire(mono)
            self._cep_outputs(partial, mono)
            self._on_expired(expired, mono)
        for name, state in self.cep_producers.items():
            quality = state.sync_quality(mono)
            if self._cep_quality.get(name) != quality:
                if quality == "degradada" and self._cep_quality.get(name) == "sincronizada":
                    self.log("aviso", "CEP", f"Sincronização CEP degradada em {name}: sem SESSAO_CEP há mais de "
                             f"{self.cep_limits.cep_sync_stale_seconds:.0f} s; alarmes preservados", mono)
                self._cep_quality[name] = quality
                self.cep_meta_dirty = True
        for cause in [c for c, e in self.degradations.items() if mono - e["ultima_mono"] > DEGRADATION_HOLD_S]:
            entry = self.degradations.pop(cause)
            self.log("info", "serviço", f"Recuperação verificada: {cause} ({entry['ocorrencias']} ocorrência(s))", mono)
            self.service_dirty = True
        if self.state == "DEGRADADO" and not self.degradations:
            self._set_state("OPERACIONAL")
        elif self.state == "OPERACIONAL" and self.degradations:
            self._set_state("DEGRADADO")
        if mono >= self._m4_next_summary:
            self._m4_next_summary = mono + self.m4_period
            self._project_m4(mono, wall, summary=True)
        else:
            self._project_m4(mono, wall)
        if mono >= self._stats_next:
            self._stats_next = mono + 1.0
            self.stats_dirty = True

    # ------------------------------------------------------------- saída M4
    def _project_m4(self, mono: float, wall: float, summary: bool = False) -> None:
        """Publica `supervisor_state` por ativo quando mudam posição, qualidade,
        proteção ou andamento de comando, e um resumo periódico. RMS sozinho não dispara."""
        routes = self.s.fanout("M3_supervisor_state")
        if not routes or not self.accepting:
            return
        sb = self.switchboard
        for asset_id in self.catalog.assets:
            mu_id = self.catalog.asset_mu.get(asset_id)
            switch_id = self.catalog.asset_switch.get(asset_id)
            sw = sb.switches.get(switch_id) if switch_id else None
            cmd = sb.commands.get(sw.last_command_id) if sw and sw.last_command_id else None
            value = (sw.position if sw else "unknown", QUALITY_M4[sw.quality] if sw else "unknown",
                     self.protection.state_of_mu(mu_id), cmd.command_id if cmd else None,
                     COMMAND_M4[cmd.status] if cmd else "none")
            changed = self._m4_last.get(asset_id) != value
            if changed:
                self._m4_last[asset_id] = value
                self._m4_updated[asset_id] = canonical.utc_now_text()
            if not (changed or summary):
                continue
            if len(self.m4_queue) >= self.m4_cap:
                self.m4_lost += 1
                self.degrade("saida_m4", "fila de saída M4 cheia: projeção incompleta", mono)
                continue
            data = {"asset_id": asset_id, "mu_id": mu_id, "switch_id": switch_id, "position": value[0],
                    "state_quality": value[1], "protection_state": value[2], "last_command_id": value[3],
                    "last_command_status": value[4], "topology_revision": self.catalog.revision,
                    "updated_at": self._m4_updated.get(asset_id)}
            self.m4_queue.append(data)
        while self.m4_queue:
            payload = wire(self.envelopes.build("supervisor_state", self.m4_queue.popleft()))
            for route in routes:
                self._send(route, payload)
            self.m4_sent += 1

    def _send(self, route: str, payload: bytes) -> None:
        stats = self.tx.get(route)
        if stats is None:
            stats = self.tx[route] = {"enviados": 0, "bytes": 0, "falhas": 0}
        try:
            self.sender(route, payload)
        except Exception:
            stats["falhas"] += 1
            raise
        stats["enviados"] += 1
        stats["bytes"] += len(payload)

    # ---------------------------------------------------- solicitações da UI
    def request_command(self, switch_id: str, action: str) -> dict[str, Any]:
        """Valida, registra e transmite UMA vez. Levanta CommandBlocked sem transmitir."""
        mono = self.clock()
        wall = self.wall_ms(mono)
        sb = self.switchboard
        if len(self.q_ctl) >= self.queues["controle"]["cap"]:
            raise sb._block(switch_id, action, "fila_controle_cheia", "Fila de controle cheia: solicitação não admitida.", wall)
        if action == "close" and switch_id in sb.switches:
            # Arbitragem combinada com o M2 (item 9): o trip da proteção prevalece. O M6 não recebe o
            # FIM_EVENTO, então quem segura o FECHAR é o M3 até a proteção da MU voltar ao normal.
            mu_id = self.catalog.asset_mu.get(sb.switches[switch_id].asset_id)
            if self.protection.state_of_mu(mu_id) == "trip":
                raise sb._block(switch_id, action, "trip_protecao_ativo",
                                f"TRIP da proteção ativo na {mu_id}: fechamento recusado até o fim do evento.", wall)
        cmd = sb.request(switch_id, action, wall, accepting=self.accepting)
        if sb.switches[switch_id].protocol == "m6-tr06" and self.m6tr06 is not None:
            payload = wire(self.m6tr06.build_command(cmd.command_id, switch_id, action))
        else:
            payload = wire(self.envelopes.build("command", {"command_id": cmd.command_id, "switch_id": switch_id,
                                                            "action": action}))
        try:
            self._send(sb.switches[switch_id].route, payload)
        except Exception as exc:                     # falha local: não fica registrado como transmitido
            sb.mark_send_failed(cmd, str(exc)[:120])
            self.log("erro", "comando", f"{cmd.command_id}: falha de transmissão para {cmd.destination}", mono)
            raise CommandBlocked("falha_transmissao", f"Falha ao transmitir: {exc}") from exc
        sb.mark_sent(cmd, self.clock(), wall)
        verb = "ABRIR" if action == "open" else "FECHAR"
        self.log("info", "comando", f"{cmd.command_id}: {verb} {switch_id} enviado a {cmd.destination}", mono)
        self._project_m4(mono, wall)
        self.wake()
        return cmd.view()

    def set_m6_origin(self, host: str | None, port: Any, only_from_host: Any, switches: dict[str, Any] | None,
                      startup: bool = False) -> dict[str, Any]:
        """Escolhe, por chave, entre o M6 da configuração de partida e um M6 externo no formato TR-06.

        `switches` lista as chaves que passam ao M6 externo (chave do catálogo -> idChave); as demais voltam
        à configuração de partida. Tudo é validado antes de mudar qualquer chave. A chave que muda de
        origem volta a "desconhecida" até o novo M6 relatar. Recusada com comando em andamento."""
        mono = self.clock()
        sb = self.switchboard
        chaves: dict[str, str] = {}
        for sid, ext in (switches or {}).items():
            if sid not in sb.switches:
                raise M6OriginBlocked("chave_sem_vinculo", f"Chave {sid} fora do catálogo.")
            ext = ext.strip() if isinstance(ext, str) else ""
            if not EXTERNAL_ID.fullmatch(ext):
                raise M6OriginBlocked("id_externo_invalido", f"idChave inválido para {sid}: use até 32 letras, "
                                      "números, '-', '_', '.' ou ':' (ex.: CH-01).")
            chaves[sid] = ext
        host_text = host.strip() if isinstance(host, str) else ""
        if isinstance(port, str) and port.strip().isdigit():
            port = int(port.strip())
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise M6OriginBlocked("porta_invalida", "Porta do M6 externo deve ser um inteiro de 1 a 65535 (padrão 5006).")
        if chaves:
            try:
                ip = ipaddress.IPv4Address(host_text)
            except ValueError:
                raise M6OriginBlocked("host_invalido", "Informe o IPv4 do M6 externo (ex.: 10.132.160.50).") from None
            if ip.is_unspecified or ip.is_multicast:
                raise M6OriginBlocked("host_invalido", f"{host_text} não identifica um M6: informe o IP do dispositivo.")
        effective = {sid: ext for sid, (proto, ext, _route, _producer) in self._m6_startup.items()
                     if proto == "m6-tr06" and sid not in chaves}
        effective.update(chaves)
        seen: dict[str, str] = {}
        for sid, ext in effective.items():
            if ext in seen:
                raise M6OriginBlocked("id_externo_repetido", f"idChave {ext} usado por {seen[ext]} e por {sid}: "
                                      "cada atuador TR-06 precisa de um idChave próprio.")
            seen[ext] = sid
        pending = next((sw.pending_command_id for sw in sb.switches.values() if sw.pending_command_id), None)
        if pending:
            raise M6OriginBlocked("comando_pendente", f"Aguarde o fim do comando {pending} antes de trocar a origem do M6.")

        # Validado: aplica.
        before = {sid: (sw.protocol, sw.external_id, sw.route, sw.producer_id) for sid, sw in sb.switches.items()}
        old_destination = self.s.routes.get(M6_EXTERNAL_ROUTE)
        if chaves:
            self.s.routes[M6_EXTERNAL_ROUTE] = {"host": host_text, "port": port}
            self.on_route_change(M6_EXTERNAL_ROUTE, host_text, port)
        moved_destination = chaves and old_destination != self.s.routes[M6_EXTERNAL_ROUTE]
        if self.m6tr06 is None:
            self.m6tr06 = Tr06M6Profile({"enabled": True, "switches": {}})
        changed = []
        for sid, sw in sb.switches.items():
            if sid in chaves:
                new = ("m6-tr06", chaves[sid], M6_EXTERNAL_ROUTE, self.m6tr06.node_id(chaves[sid]))
            else:
                new = self._m6_startup[sid]
            if new != before[sid] or (sid in chaves and moved_destination):
                sw.protocol, sw.external_id, sw.route, sw.producer_id = new
                sb.forget_state(sid)
                changed.append(sid)
        only = bool(only_from_host)
        self.m6tr06.remap(effective, {chaves[sid]: {host_text} for sid in chaves} if only else {},
                          {host_text} if chaves else set())
        self.m6_external = {"host": host_text or None, "porta": port, "filtrar_origem": only, "chaves": chaves}
        self.m6_dirty = True
        if chaves:
            listed = ", ".join(f"{sid} ({ext})" for sid, ext in chaves.items())
            origin = "só desse IP" if only else "de qualquer IP"
            text = f"Origem do M6: {listed} no M6 externo {host_text}:{port} (TR-06), estados aceitos {origin}"
            rest = [sid for sid in sb.switches if sid not in chaves]
            if rest:
                text += f"; {', '.join(rest)} na configuração de partida"
        else:
            text = "Origem do M6: todas as chaves na configuração de partida"
        if changed:
            text += f". Posição volta a desconhecida até o novo relato: {', '.join(changed)}"
        self.log("aviso" if chaves else "info", "M6", text + ".", mono)
        if not startup:
            self._project_m4(mono, self.wall_ms(mono))
            self.wake()
        return self.m6_origin_view()

    def m6_origin_view(self) -> dict[str, Any]:
        def destination(route: str | None) -> str | None:
            r = self.s.routes.get(route) if route else None
            return f"{r['host']}:{r['port']}" if r else None

        def local(route: str | None) -> bool:
            r = self.s.routes.get(route) if route else None
            try:
                return bool(r) and ipaddress.ip_address(r["host"]).is_loopback
            except ValueError:
                return False

        chaves = {}
        for sid, sw in self.switchboard.switches.items():
            proto, ext, route, _producer = self._m6_startup[sid]
            chaves[sid] = {"origem": "externo" if sid in self.m6_external["chaves"] else "partida",
                           "protocolo": sw.protocol, "id_externo": sw.external_id, "rota": sw.route,
                           "destino": destination(sw.route),
                           "partida": {"protocolo": proto, "id_externo": ext, "rota": route,
                                       "destino": destination(route), "local": local(route)}}
        ext = self.m6_external
        return {"externo": {"host": ext["host"], "porta": ext["porta"], "filtrar_origem": ext["filtrar_origem"]},
                "chaves": chaves}

    def request_parameter(self, mu_id: str, parametro: str, valor: Any) -> dict[str, Any]:
        mono = self.clock()
        wall = self.wall_ms(mono)
        if not self.accepting:
            raise ParameterBlocked("servico_indisponivel", "Serviço não está aceitando solicitações.")
        req = self.params.request(mu_id, parametro, valor, mono, wall)
        payload = wire(self.params.wire_object(req))
        try:
            for route in self.params.fanout:
                self._send(route, payload)
        except Exception as exc:
            self.params.cancel(req, str(exc)[:120])
            raise ParameterBlocked("falha_transmissao", f"Falha ao transmitir: {exc}") from exc
        self.log("info", "parâmetro", f"{req.request_id}: 100/11 {parametro}={req.valor} para MU {mu_id} "
                 f"(idMU {req.id_mu}) enviado a {req.destination}", mono)
        self.wake()
        return req.view()

    # --------------------------------------------------- projeção para a UI
    def _service_view(self) -> dict[str, Any]:
        return {"estado": self.state, "desde_ms": round(self.state_since_ms),
                "degradacoes": [{k: v for k, v in e.items() if k != "ultima_mono"} for e in self.degradations.values()],
                "problemas_config": self.config_problems, "sessao": self.s.session_id, "no": self.s.node_id}

    def _cep_view(self, mono: float) -> dict[str, Any]:
        return {"produtores": [s.summary(mono) for s in self.cep_producers.values()],
                "isolamento": "processo dedicado" if self.cep_remote is not None else "processo do coordenador",
                "montagens_abertas": (self.cep_remote or {}).get("montagens_abertas", self.assembler.open_count),
                "identidades_retidas": (self.cep_remote or {}).get("identidades_retidas", self.assembler.retained_count),
                "estatisticas": dict(self.cep_stats)}

    def stats_view(self, mono: float) -> dict[str, Any]:
        return {"rx": self.rx,
                "filas": {name: {k: (len(v) if k == "q" else v) for k, v in q.items()} for name, q in self.queues.items()},
                "rejeicoes": dict(self.reject_codes + Counter((self.cep_remote or {}).get("rejeicoes", {}))),
                "resultados": dict(self.outcomes), "tx": self.tx,
                "m4": {"enviados": self.m4_sent, "perdidos": self.m4_lost},
                "mus": len(self.inventory.mus), "pontos": self.inventory.total_points(),
                "dedup": len(self._dedup), "comandos_pendentes": self.switchboard.pending_count(),
                "clientes": {cid: {"latencia": c["lat"].summary(), "revisoes_enviadas": c["sent"],
                                   "revisoes_confirmadas": c["acked"], "ressincronizacoes": c["resyncs"]}
                             for cid, c in self.clients.items()},
                "uptime_s": round(mono - self._mono0, 1)}

    def flush(self) -> dict[str, Any] | None:
        """Monta o lote incremental (delta) da revisão seguinte, ou None se nada mudou."""
        mono = self.clock()
        delta: dict[str, Any] = {}
        inv = self.inventory
        if inv.dirty:
            mus = []
            for mu_id in inv.dirty:
                mu = inv.mus[mu_id]
                entry = mu.meta()
                entry["ch"] = {ch: d for ch, s in mu.channels.items() if (d := s.take_delta()) is not None}
                mus.append(entry)
            inv.dirty.clear()
            delta["mus"] = mus
        sb = self.switchboard
        if sb.dirty_switches:
            delta["chaves"] = [sb.switches[i].view() for i in sb.dirty_switches]
            sb.dirty_switches.clear()
        if sb.dirty_commands:
            delta["comandos"] = [sb.commands[i].view() for i in sb.dirty_commands if i in sb.commands]
            sb.dirty_commands.clear()
        if sb.dirty_blocked:
            delta["bloqueados"] = sb.blocked[-20:]
            sb.dirty_blocked = False
        if self.m6_dirty:
            delta["m6_origem"] = self.m6_origin_view()
            self.m6_dirty = False
        if self.protection.dirty:
            delta["protecoes"] = [self.protection.states[k] for k in self.protection.dirty]
            self.protection.dirty.clear()
        if self.protection.new_m2_events:
            delta["m2"] = self.protection.new_m2_events
            self.protection.new_m2_events = []
        if self.protection.dirty_alarms:
            delta["alarmes_m2"] = self.protection.alarms_view(self.protection.dirty_alarms)
            self.protection.dirty_alarms.clear()
        if self.geo.dirty:
            delta["eventos_geo"] = [self.geo.events[k] for k in self.geo.dirty if k in self.geo.events]
            self.geo.dirty.clear()
        if self.m4report.dirty or self.m4report.new_history or self.m4report.new_series:
            delta["m4_relatorio"] = {"fontes": self.m4report.view(self.m4report.dirty),
                                     "historico": self.m4report.take_new(), "serie": self.m4report.take_new_series()}
            self.m4report.dirty.clear()
        if self.params.dirty:
            delta["parametros"] = [self.params.requests[i].view() for i in self.params.dirty if i in self.params.requests]
            self.params.dirty.clear()
        if self.cep_dirty or self.cep_removed or self.cep_meta_dirty:
            cep: dict[str, Any] = {"meta": self._cep_view(mono)}
            alarms = []
            for key in self.cep_dirty:
                producer, alarm_id = key.rsplit(":", 1)
                state = self.cep_producers[producer]
                alarm = state.alarms.get(int(alarm_id))
                if alarm is not None:
                    alarms.append(state.alarm_summary(alarm))
            cep["alarmes"] = alarms
            cep["removidos"] = sorted(self.cep_removed)
            fresh = self.cep_history.take_new()    # somente as transições novas desde o último lote
            if fresh:
                cep["historico"] = fresh[-200:]
            delta["cep"] = cep
            self.cep_dirty.clear()
            self.cep_removed.clear()
            self.cep_meta_dirty = False
        diary = self.journal.take_new()
        if diary:
            delta["diario"] = diary
        if self.service_dirty:
            delta["servico"] = self._service_view()
            self.service_dirty = False
        if self.stats_dirty:
            delta["estatisticas"] = self.stats_view(mono)
            self.stats_dirty = False
        if not delta:
            return None
        self.rev += 1
        delta.update(type="delta", rev_from=self.rev - 1, rev=self.rev, now=round(self.wall_ms(mono)))
        if self._rev_rx or self._rev_new_mus:
            self.lat_pending[self.rev] = (self._rev_rx, self._rev_new_mus)
            self._rev_rx, self._rev_new_mus = [], []
            while len(self.lat_pending) > 64:
                self.lat_pending.popitem(last=False)
        return delta

    def snapshot(self) -> dict[str, Any]:
        """Projeção completa e coerente na revisão atual. Chamar logo após `flush()`."""
        mono = self.clock()
        inv = self.inventory
        mus = []
        for mu in inv.mus.values():
            entry = mu.meta()
            entry["ch"] = {ch: s.full() for ch, s in mu.channels.items()}
            mus.append(entry)
        sb = self.switchboard
        alarms = [state.alarm_summary(a) for state in self.cep_producers.values() for a in state.alarms.values()]
        L = self.limits
        return {"type": "snapshot", "rev": self.rev, "now": round(self.wall_ms(mono)),
                "servico": self._service_view(),
                "catalogo": self.catalog.raw, "area": self.s.area,
                "limites": {"historico_s": L["history_seconds"], "atualizacao_ms": L["ui_update_ms"],
                            "desatualizado_ms": L["state_stale_ms"], "espera_aceite_ms": L["ack_wait_ms"],
                            "espera_estado_ms": L["state_wait_ms"], "max_mus": L["max_mus"],
                            "marcadores_visiveis": self.cep_limits.visible_house_markers,
                            "alarmes_cep": self.cep_limits.active_alarms,
                            "casas_por_alarme": self.cep_limits.houses_per_alarm,
                            "cep_sem_sync_s": self.cep_limits.cep_sync_stale_seconds},
                "mus": mus,
                "chaves": [s.view() for s in sb.switches.values()],
                "m6_origem": self.m6_origin_view(),
                "comandos": [c.view() for c in list(sb.commands.values())[-100:]],
                "bloqueados": sb.blocked[-20:],
                "protecoes": list(self.protection.states.values()),
                "m2": list(self.protection.m2_events)[-100:],
                "alarmes_m2": self.protection.alarms_view(),
                "eventos_geo": list(self.geo.events.values())[-200:],
                "parametros": [r.view() for r in list(self.params.requests.values())[-100:]],
                "opcoes_parametros": self.params.options(),
                "m4_relatorio": {"fontes": self.m4report.view(), "historico": list(self.m4report.history)[-200:],
                                 "serie": list(self.m4report.series)},
                "cep": {"meta": self._cep_view(mono), "alarmes": alarms, "removidos": [],
                        "historico": self.cep_history.tail(200)},
                "diario": self.journal.tail(300),
                "estatisticas": self.stats_view(mono)}

    def cep_houses(self, key: str, offset: int = 0, limit: int = 1000) -> dict[str, Any] | None:
        """Detalhe paginado e versionado das casas de um alarme (canal HTTP próprio)."""
        producer, _, alarm_text = key.rpartition(":")
        state = self.cep_producers.get(producer)
        if state is None or not alarm_text.isdigit():
            return None
        alarm = state.alarms.get(int(alarm_text))
        if alarm is None:
            return None
        if alarm.casas is None:
            return {"key": key, "versao": alarm.version, "total": None, "offset": 0, "casas": [], "multiplos": [],
                    "pendente": True}
        limit = max(1, min(int(limit), 5000))
        offset = max(0, int(offset))
        page = alarm.casas[offset:offset + limit]
        links = state.house_links
        unconfirmed = alarm.unconfirmed
        # Cada casa: [id, lat, lon, 1 se "não confirmada" na versão parcial mais recente, senão 0]
        return {"key": key, "versao": alarm.version, "total": len(alarm.casas), "offset": offset,
                "parcial": alarm.partial, "partes_recebidas": alarm.parts_received, "partes_total": alarm.n_partes,
                "casas": [[c[0], c[1], c[2], 1 if c[0] in unconfirmed else 0] for c in page],
                "multiplos": [[c[0], links.get(c[0], 1)] for c in page if links.get(c[0], 1) > 1],
                "pendente": False}

    # -------------------------------------------------------------- clientes
    def client_connected(self) -> str | None:
        if len(self.clients) >= self.limits["max_ws_clients"]:
            return None
        self._client_seq += 1
        cid = f"c{self._client_seq}"
        # Revisões anteriores à conexão chegam pelo snapshot inicial: não entram na distribuição
        # de latência deste cliente (mediriam o tempo até a abertura da aba, não o caminho de atualização).
        self.clients[cid] = {"lat": LatencyStats(), "sent": 0, "acked": 0, "last_ack": self.rev, "resyncs": 0,
                             "desde_ms": round(self.wall_ms())}
        self.log("info", "interface", f"Cliente {cid} conectado")
        return cid

    def client_gone(self, cid: str) -> None:
        if self.clients.pop(cid, None) is not None:
            self.log("info", "interface", f"Cliente {cid} desconectado")

    def client_sent(self, cid: str) -> None:
        client = self.clients.get(cid)
        if client is not None:
            client["sent"] += 1

    def client_resync(self, cid: str, reason: str) -> None:
        client = self.clients.get(cid)
        if client is not None:
            client["resyncs"] += 1
            self.log("aviso", "interface", f"Cliente {cid} ressincronizado ({reason})")

    def client_ack(self, cid: str, rev: int) -> None:
        """ACK de aplicação da UI: L_ack = t_ack − t_rx no MESMO relógio monotônico do backend."""
        client = self.clients.get(cid)
        if client is None or not isinstance(rev, int) or rev <= client["last_ack"]:
            return
        mono = self.clock()
        lat: LatencyStats = client["lat"]
        for pending_rev in [r for r in self.lat_pending if client["last_ack"] < r <= rev]:
            rx_times, new_mus = self.lat_pending[pending_rev]
            for t_rx in rx_times:
                lat.add((mono - t_rx) * 1000.0)
            for mu_id, t_rx in new_mus:
                ms = round((mono - t_rx) * 1000.0, 1)
                self.discoveries.append({"mu": mu_id, "cliente": cid, "incorporacao_ms": ms})
                del self.discoveries[:-200]
                self.log("info", "inventário", f"MU {mu_id} incorporada na interface ({cid}) em {ms} ms desde a recepção", mono)
        client["last_ack"] = rev
        client["acked"] += 1

    # ----------------------------------------------------------- diagnóstico
    def diagnostics(self) -> dict[str, Any]:
        mono = self.clock()
        balance = {}
        for name, ep in self.rx.items():
            balance[name] = ep["rx"] == ep["rejeitado"] + ep["duplicado"] + ep["admitido"] + ep["descartado_antes"]
        queues_ok = {}
        for name, q in self.queues.items():
            queues_ok[name] = q["admitido"] == q["processado"] + q["descartado_fila"] + q["descartado_idade"] + len(q["q"])
        return {"servico": self._service_view(), "estatisticas": self.stats_view(mono),
                "balanco_rx_fecha": balance, "balanco_filas_fecha": queues_ok,
                "rejeicoes_recentes": sorted(list(self.recent_rejects) + (self.cep_remote or {}).get("recentes", []),
                                             key=lambda r: r["t"])[-100:],
                "cep": self._cep_view(mono), "m6_origem": self.m6_origin_view(),
                "sockets": self.sockets, "descobertas": self.discoveries[-50:],
                "limites": self.limits, "limites_cep": {k: getattr(self.cep_limits, k) for k in self.cep_limits.__slots__},
                "catalogo_revisao": self.catalog.revision, "memoria_mib": process_memory_mib()}


def process_memory_mib() -> float | None:
    """Working set do processo (MiB) — evidência para VQ-03; None se indisponível."""
    try:
        import ctypes
        import sys
        if sys.platform != "win32":
            import resource
            return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)

        class PMC(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

        counters = PMC()
        counters.cb = ctypes.sizeof(PMC)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), ctypes.c_ulong]
        if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return None
        return round(counters.WorkingSetSize / (1024.0 * 1024.0), 1)
    except Exception:
        return None
