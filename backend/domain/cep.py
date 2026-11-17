"""Ciclo de vida de alarmes CEP por produtor, sessão e ocorrência (M3-RI-07).

Implementa as guardas de sequência do memorial (diagrama 'Ciclo de vida de
alarme CEP' e oráculo de `tools/verificar_integracao_final.py`):

* somente estados completos e mais recentes (numMsg) são aplicados;
* manifesto SESSAO_CEP é uma marca de sequência: ausência só remove alarme
  cuja versão não seja posterior ao manifesto, e dado anterior à ausência
  conhecida não reabre o alarme;
* FIM por parada (regra 0) ou remoção por sincronização NÃO comprovam retomada
  elétrica; silêncio apenas degrada a qualidade, nunca apaga alarmes.
"""
from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Any

from ..adapters.cep_wire import CepEnd, CepLimits, CepManifest, CepSnapshot, CepStart

END_CAUSES = {
    "fim_retomada": "Fim por retomadas declaradas pelo M5 (regra 2)",
    "fim_parada": "Fim por parada do M5 (regra 0) — fornecimento não comprovado",
    "fim_outro": "Fim informado pelo M5 com regra sem interpretação",
    "fim_sincronizacao": "Encerrado por ausência no manifesto SESSAO_CEP — causa elétrica não informada",
    "sessao_substituida": "Sessão do M5 substituída — não indica retomada elétrica",
}


@dataclass(slots=True)
class CepAlarm:
    alarm_id: int
    version: int
    tipo: str | None = None
    regra: int | None = None
    cod_evento: int | None = None
    qtd_pacotes: int | None = None
    centro_lat: float | None = None
    centro_lon: float | None = None
    raio_m: float | None = None
    timestamp: str | None = None
    casas: tuple | None = None  # None = pendente de geometria (ID só no manifesto)
    ids: frozenset = frozenset()
    opened_ms: float = 0.0
    updated_ms: float = 0.0
    updated_mono: float = 0.0
    updates: int = 0
    n_partes: int = 0
    added_last: int = 0
    removed_last: int = 0

    @property
    def pending(self) -> bool:
        return self.casas is None


class CepProducerState:
    """Estado CEP de uma origem lógica configurada (produtor M5)."""

    def __init__(self, producer: str, limits: CepLimits, history: deque) -> None:
        self.producer = producer
        self.limits = limits
        self.history = history
        self.session: str | None = None
        self.retired: OrderedDict[str, float] = OrderedDict()
        self.alarms: dict[int, CepAlarm] = {}
        self.versions: OrderedDict[int, int] = OrderedDict()
        self.manifest_n = -1
        self.manifest_ids: frozenset = frozenset()
        self.last_sync_mono: float | None = None
        self.last_rx_mono: float | None = None
        self.session_since_ms: float | None = None
        self.house_links: dict[int, int] = {}
        self.counters = {"aplicados": 0, "versao_antiga": 0, "reabertura_antiga": 0, "sessao_aposentada": 0,
                         "manifesto_antigo": 0, "capacidade_alarmes": 0, "fins": 0, "manifestos": 0,
                         "inicios": 0, "trocas_de_sessao": 0}

    # ------------------------------------------------------------------ apoio
    def _log(self, wall_ms: float, kind: str, alarm_id: int | None, version: int | None, n: int | None = None,
             detail: str = "") -> None:
        self.history.append({"t": wall_ms, "producer": self.producer, "sessao": self.session, "kind": kind,
                             "alarme": alarm_id, "versao": version, "casas": n, "detalhe": detail})

    def _mark(self, alarm_id: int, version: int) -> None:
        self.versions[alarm_id] = version
        self.versions.move_to_end(alarm_id)
        cap = self.limits.completed_cache_entries
        while len(self.versions) > cap:
            for old in self.versions:
                if old not in self.alarms:  # nunca esquecer a versão de alarme ainda ativo
                    del self.versions[old]
                    break
            else:
                break

    def _unlink(self, ids: frozenset) -> None:
        links = self.house_links
        for hid in ids:
            n = links.get(hid, 0) - 1
            if n > 0:
                links[hid] = n
            else:
                links.pop(hid, None)

    def _link(self, ids: frozenset) -> None:
        links = self.house_links
        for hid in ids:
            links[hid] = links.get(hid, 0) + 1

    def _remove(self, alarm_id: int, wall_ms: float, cause: str, version: int | None) -> bool:
        alarm = self.alarms.pop(alarm_id, None)
        if alarm is None:
            return False
        self._unlink(alarm.ids)
        self._log(wall_ms, cause, alarm_id, version, None if alarm.casas is None else len(alarm.casas),
                  END_CAUSES.get(cause, cause))
        return True

    def _select(self, session: str, mono: float, wall_ms: float) -> bool:
        """Admite/seleciona a sessão. Sessão aposentada conhecida não retorna."""
        if session in self.retired:
            self.counters["sessao_aposentada"] += 1
            return False
        if session != self.session:
            if self.session is not None:
                self.retired[self.session] = mono
                while len(self.retired) > 64:
                    self.retired.popitem(last=False)
                for alarm_id in list(self.alarms):
                    self._remove(alarm_id, wall_ms, "sessao_substituida", None)
                self.counters["trocas_de_sessao"] += 1
            self.session = session
            self.alarms = {}
            self.versions = OrderedDict()
            self.house_links = {}
            self.manifest_n = -1
            self.manifest_ids = frozenset()
            self.last_sync_mono = None
            self.session_since_ms = wall_ms
            self._log(wall_ms, "sessao_admitida", None, None, None, "Sessão admitida por mensagem completa válida")
        self.last_rx_mono = mono
        return True

    # ------------------------------------------------------------- mutações
    def apply_start(self, msg: CepStart, wall_ms: float) -> tuple[bool, str]:
        self.counters["inicios"] += 1
        if not self._select(msg.sessao, msg.t_rx, wall_ms):
            return False, "sessao_aposentada"
        return True, "inicio"  # INICIO repetido da sessão ativa não apaga alarmes

    def apply_full(self, snap: CepSnapshot, wall_ms: float) -> tuple[bool, str]:
        if not self._select(snap.sessao, snap.t_complete, wall_ms):
            return False, "sessao_aposentada"
        alarm_id, n = snap.alarme, snap.num_msg
        if n <= self.versions.get(alarm_id, -1):
            self.counters["versao_antiga"] += 1
            return False, "versao_antiga"
        if n <= self.manifest_n and alarm_id not in self.manifest_ids:
            self.counters["reabertura_antiga"] += 1
            return False, "reabertura_antiga"
        current = self.alarms.get(alarm_id)
        if current is None and len(self.alarms) >= self.limits.active_alarms:
            self.counters["capacidade_alarmes"] += 1
            return False, "capacidade_alarmes"
        ids = frozenset(c[0] for c in snap.casas)
        if current is None:
            current = CepAlarm(alarm_id=alarm_id, version=n, opened_ms=wall_ms)
            self.alarms[alarm_id] = current
            self._log(wall_ms, "aberto", alarm_id, n, len(snap.casas),
                      "Abertura" if snap.tipo == "ALARME_CEP" else "Criado por atualização completa (abertura não recebida)")
            added, removed = len(ids), 0
        elif current.casas is None:
            self._log(wall_ms, "geometria_resolvida", alarm_id, n, len(snap.casas), "Estado completo recebido")
            added, removed = len(ids), 0
        else:
            added, removed = len(ids - current.ids), len(current.ids - ids)
        if ids != current.ids:
            self._unlink(current.ids)
            self._link(ids)
        current.version = n
        current.tipo = snap.tipo
        current.regra = snap.regra
        current.cod_evento = snap.cod_evento
        current.qtd_pacotes = snap.qtd_pacotes
        current.centro_lat, current.centro_lon, current.raio_m = snap.centro_lat, snap.centro_lon, snap.raio_m
        current.timestamp = snap.timestamp
        current.casas = snap.casas
        current.ids = ids
        current.updated_ms = wall_ms
        current.updated_mono = snap.t_complete
        current.updates += 1
        current.n_partes = snap.n_partes
        current.added_last, current.removed_last = added, removed
        self._mark(alarm_id, n)
        self.counters["aplicados"] += 1
        return True, "aplicado"

    def apply_end(self, msg: CepEnd, wall_ms: float) -> tuple[bool, str]:
        if not self._select(msg.sessao, msg.t_rx, wall_ms):
            return False, "sessao_aposentada"
        if msg.num_msg <= self.versions.get(msg.alarme, -1):
            self.counters["versao_antiga"] += 1
            return False, "versao_antiga"
        cause = {2: "fim_retomada", 0: "fim_parada"}.get(msg.regra, "fim_outro")
        if not self._remove(msg.alarme, wall_ms, cause, msg.num_msg):
            self._log(wall_ms, cause, msg.alarme, msg.num_msg, None, "FIM de alarme sem estado local")
        self._mark(msg.alarme, msg.num_msg)
        self.counters["fins"] += 1
        return True, cause

    def apply_manifest(self, msg: CepManifest, wall_ms: float) -> tuple[bool, str]:
        if not self._select(msg.sessao, msg.t_rx, wall_ms):
            return False, "sessao_aposentada"
        n = msg.num_msg
        if n <= self.manifest_n:
            self.counters["manifesto_antigo"] += 1
            return False, "manifesto_antigo"
        self.manifest_n = n
        self.manifest_ids = msg.ids
        self.last_sync_mono = msg.t_rx
        self.counters["manifestos"] += 1
        for alarm_id in list(self.alarms):
            if alarm_id not in msg.ids and self.versions.get(alarm_id, -1) <= n:
                self._remove(alarm_id, wall_ms, "fim_sincronizacao", n)
                self._mark(alarm_id, n)
        for alarm_id in msg.ids:
            if alarm_id not in self.alarms and self.versions.get(alarm_id, -1) <= n:
                if len(self.alarms) >= self.limits.active_alarms:
                    self.counters["capacidade_alarmes"] += 1
                    continue
                self.alarms[alarm_id] = CepAlarm(alarm_id=alarm_id, version=n, opened_ms=wall_ms, updated_ms=wall_ms,
                                                 updated_mono=msg.t_rx)
                self._mark(alarm_id, n)
                self._log(wall_ms, "pendente", alarm_id, n, None, "ID ativo no manifesto, aguardando geometria")
        return True, "manifesto"

    # ------------------------------------------------------------- consultas
    def sync_quality(self, mono: float) -> str:
        if self.session is None:
            return "sem_dados"
        if self.last_sync_mono is None or mono - self.last_sync_mono > self.limits.cep_sync_stale_seconds:
            return "degradada"
        return "sincronizada"

    def alarm_summary(self, alarm: CepAlarm) -> dict[str, Any]:
        return {"key": f"{self.producer}:{alarm.alarm_id}", "producer": self.producer, "sessao": self.session,
                "id": alarm.alarm_id, "versao": alarm.version, "tipo": alarm.tipo, "regra": alarm.regra,
                "cod_evento": alarm.cod_evento, "qtd_pacotes": alarm.qtd_pacotes,
                "n_casas": None if alarm.casas is None else len(alarm.casas),
                "centro": None if alarm.centro_lat is None else [alarm.centro_lat, alarm.centro_lon],
                "raio_m": alarm.raio_m, "timestamp": alarm.timestamp, "estado": "pendente" if alarm.pending else "ativo",
                "aberto_ms": alarm.opened_ms, "atualizado_ms": alarm.updated_ms, "atualizacoes": alarm.updates,
                "partes": alarm.n_partes, "delta_casas": [alarm.added_last, alarm.removed_last]}

    def summary(self, mono: float) -> dict[str, Any]:
        return {"id": self.producer, "sessao": self.session, "qualidade": self.sync_quality(mono),
                "manifesto_n": self.manifest_n if self.manifest_n >= 0 else None,
                "idade_sync_s": None if self.last_sync_mono is None else round(mono - self.last_sync_mono, 1),
                "sessao_desde_ms": self.session_since_ms, "alarmes_ativos": len(self.alarms),
                "vinculos_casa_alarme": sum(len(a.ids) for a in self.alarms.values()),
                "casas_distintas": len(self.house_links), "sessoes_aposentadas": len(self.retired),
                "contadores": dict(self.counters)}
