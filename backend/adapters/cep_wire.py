"""Perfil CEP M5->M3 revisão 0.4: validação de datagramas e montagem em partes.

Sem ACK e sem retransmissão: nenhuma função deste módulo produz resposta UDP.
Somente versões completas e consistentes saem daqui (M3-RI-07). O prazo de
montagem é um temporizador de aplicação contado da primeira parte válida.
"""
from __future__ import annotations

import math
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from .canonical import _TIME
from .strict_json import Reject

PROFILE_ID = "m5-cep-0.4"
ALARM_TYPES = ("ALARME_CEP", "ATUALIZACAO_CEP")
SINGLE_TYPES = ("FIM_ALARME_CEP", "INICIO_SESSAO_CEP", "SESSAO_CEP")
MAX_INT = 2147483647
MAX_ID = 2 ** 53


@dataclass(slots=True)
class CepLimits:
    udp_json_bytes: int = 1200
    session_manifest_max_bytes: int = 1400
    logical_message_bytes: int = 131072
    parts_per_message: int = 128
    parallel_assemblies: int = 256
    assembly_timeout_seconds: float = 1.0
    houses_per_alarm: int = 1000
    active_alarms: int = 100
    completed_cache_entries: int = 32768
    completed_retention_seconds: float = 120.0
    complete_snapshot_queue: int = 32
    control_queue: int = 128
    visible_house_markers: int = 5000
    detail_http_page_bytes: int = 262144
    socket_receive_buffer_requested_bytes: int = 4194304
    socket_receive_buffer_minimum_bytes: int = 262144
    cep_sync_stale_seconds: float = 25.0

    @classmethod
    def from_config(cls, cfg: dict[str, Any]) -> "CepLimits":
        return cls(
            udp_json_bytes=cfg["udp_json_bytes"],
            session_manifest_max_bytes=cfg["session_manifest_max_bytes"],
            logical_message_bytes=cfg["logical_message_bytes"],
            parts_per_message=cfg["parts_per_message"],
            parallel_assemblies=cfg["parallel_assemblies"],
            assembly_timeout_seconds=float(cfg["assembly_timeout_seconds"]),
            houses_per_alarm=cfg["houses_per_alarm"],
            active_alarms=cfg["active_alarms"],
            completed_cache_entries=cfg["m5_completed_message_cache_entries"],
            completed_retention_seconds=float(cfg["completed_and_closed_retention_seconds"]),
            complete_snapshot_queue=cfg["complete_snapshot_queue"],
            control_queue=cfg["control_queue"],
            visible_house_markers=cfg["visible_house_markers"],
            detail_http_page_bytes=cfg["detail_http_page_bytes"],
            socket_receive_buffer_requested_bytes=cfg["socket_receive_buffer_requested_bytes"],
            socket_receive_buffer_minimum_bytes=cfg["socket_receive_buffer_minimum_bytes"],
            cep_sync_stale_seconds=float(cfg["cep_sync_stale_seconds"]),
        )


@dataclass(slots=True)
class CepPart:
    tipo: str
    sessao: str
    alarme: int
    num_msg: int
    meta: tuple  # metadados repetidos em cada parte (devem coincidir)
    parte: int
    total: int
    casas: tuple  # ((id, lat, lon), ...)
    nbytes: int
    timestamp_ok: bool
    sem_campos_de_parte: bool


@dataclass(slots=True)
class CepSnapshot:
    """Versão completa de um alarme (abertura ou atualização integral)."""
    producer: str
    sessao: str
    alarme: int
    num_msg: int
    tipo: str
    regra: int
    cod_evento: int
    qtd_pacotes: int
    centro_lat: float
    centro_lon: float
    raio_m: float
    timestamp: str
    casas: tuple
    n_partes: int
    nbytes: int
    t_first: float
    t_complete: float


@dataclass(slots=True)
class CepEnd:
    producer: str
    sessao: str
    alarme: int
    num_msg: int
    regra: int
    timestamp: str
    t_rx: float


@dataclass(slots=True)
class CepStart:
    producer: str
    sessao: str
    num_msg: int
    timestamp: str
    t_rx: float


@dataclass(slots=True)
class CepManifest:
    producer: str
    sessao: str
    num_msg: int
    ids: frozenset
    timestamp: str
    t_rx: float


def _int(obj: dict, key: str, lo: int, hi: int) -> int:
    value = obj.get(key)
    if isinstance(value, bool):
        raise Reject("cep_campo_invalido", key)
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if not isinstance(value, int) or not (lo <= value <= hi):
        raise Reject("cep_campo_invalido", key)
    return value


def _num(obj: dict, key: str, lo: float, hi: float) -> float:
    value = obj.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise Reject("cep_campo_invalido", key)
    value = float(value)
    if not math.isfinite(value) or not (lo <= value <= hi):
        raise Reject("cep_coordenada_invalida" if key in ("lat", "lon", "centroLat", "centroLon") else "cep_campo_invalido", key)
    return value


def _session(obj: dict) -> str:
    value = obj.get("idSessao")
    if not isinstance(value, str) or not (1 <= len(value) <= 64) or not value.isprintable():
        raise Reject("cep_campo_invalido", "idSessao")
    return value


def _timestamp(obj: dict) -> tuple[str, bool]:
    """O timestamp do M5 é informativo; a ordem usa numMsg e o relógio local."""
    value = obj.get("timestamp")
    if isinstance(value, str) and 1 <= len(value) <= 40:
        return value, bool(_TIME.match(value))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value), False
    raise Reject("cep_campo_invalido", "timestamp")


def _parts_fields(obj: dict, max_parts: int) -> tuple[int, int, bool]:
    has_p, has_t = "parte" in obj, "totalPartes" in obj
    if not has_p and not has_t:
        return 1, 1, True
    if has_p != has_t:
        raise Reject("cep_partes_invalidas", "parte/totalPartes incompletos")
    total = _int(obj, "totalPartes", 1, max_parts)
    parte = _int(obj, "parte", 1, total)
    return parte, total, False


def parse_cep(obj: dict[str, Any], nbytes: int, producer: str, now: float, limits: CepLimits):
    """Valida um objeto CEP. Devolve CepPart, CepEnd, CepStart ou CepManifest."""
    tipo = obj.get("tipo")
    if tipo == "SESSAO_CEP":
        if nbytes > limits.session_manifest_max_bytes:
            raise Reject("tamanho_excedido", f"SESSAO_CEP {nbytes} bytes")
        ids = obj.get("idsAlarmesAtivos")
        if not isinstance(ids, list) or len(ids) > 1024:
            raise Reject("cep_campo_invalido", "idsAlarmesAtivos")
        clean = []
        for x in ids:
            if isinstance(x, bool) or not isinstance(x, int) or not (0 <= x <= MAX_ID):
                raise Reject("cep_campo_invalido", "idsAlarmesAtivos")
            clean.append(x)
        if len(set(clean)) != len(clean):
            raise Reject("cep_id_repetido", "idsAlarmesAtivos")
        ts, _ = _timestamp(obj)
        return CepManifest(producer, _session(obj), _int(obj, "numMsg", 0, MAX_INT), frozenset(clean), ts, now)
    if tipo not in ALARM_TYPES and tipo not in SINGLE_TYPES:
        raise Reject("cep_tipo_desconhecido", str(tipo)[:40])
    if nbytes > limits.udp_json_bytes:
        raise Reject("tamanho_excedido", f"{tipo} {nbytes} bytes")
    sessao = _session(obj)
    num_msg = _int(obj, "numMsg", 0, MAX_INT)
    ts, ts_ok = _timestamp(obj)
    if tipo == "INICIO_SESSAO_CEP":
        parte, total, _ = _parts_fields(obj, 1)
        return CepStart(producer, sessao, num_msg, ts, now)
    alarme = _int(obj, "idAlarme", 0, MAX_ID)
    regra = _int(obj, "regra", 0, 255)
    if tipo == "FIM_ALARME_CEP":
        parte, total, _ = _parts_fields(obj, 1)
        return CepEnd(producer, sessao, alarme, num_msg, regra, ts, now)
    parte, total, no_parts = _parts_fields(obj, limits.parts_per_message)
    casas_raw = obj.get("casas")
    ids_raw = obj.get("idsCasas")
    if not isinstance(casas_raw, list) or not isinstance(ids_raw, list):
        raise Reject("cep_campo_invalido", "casas/idsCasas")
    if len(casas_raw) != len(ids_raw):
        raise Reject("cep_listas_divergentes", "casas e idsCasas com tamanhos diferentes")
    casas = []
    seen = set()
    for house in casas_raw:
        # Caminho rápido (custo por casa domina a carga CEP); mesma semântica de _int/_num:
        # bool não é número; NaN falha nas comparações de faixa; float inteiro não é ID.
        if type(house) is not dict:
            raise Reject("cep_campo_invalido", "casas[]")
        hid = house.get("id")
        if type(hid) is not int or not (0 <= hid <= MAX_ID):
            raise Reject("cep_campo_invalido", "casas[].id")
        if hid in seen:
            raise Reject("cep_id_repetido", f"casa {hid}")
        seen.add(hid)
        lat, lon = house.get("lat"), house.get("lon")
        tl, tn = type(lat), type(lon)
        if (tl is not float and tl is not int) or (tn is not float and tn is not int):
            raise Reject("cep_campo_invalido", "casas[].lat/lon")
        if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
            raise Reject("cep_coordenada_invalida", f"casa {hid}")
        casas.append((hid, float(lat), float(lon)))
    for x in ids_raw:
        if isinstance(x, bool) or not isinstance(x, int) or x not in seen:
            raise Reject("cep_listas_divergentes", "idsCasas difere de casas")
    if len(set(ids_raw)) != len(ids_raw):
        raise Reject("cep_id_repetido", "idsCasas")
    meta = (regra, _int(obj, "codEvento", 0, 65535), _int(obj, "qtdPacotes", 0, MAX_ID),
            _num(obj, "centroLat", -90.0, 90.0), _num(obj, "centroLon", -180.0, 180.0),
            _num(obj, "raioM", 0.0, 1e7), ts)
    return CepPart(tipo, sessao, alarme, num_msg, meta, parte, total, tuple(casas), nbytes, ts_ok, no_parts)


@dataclass(slots=True)
class _Assembly:
    first_t: float
    total: int
    meta: tuple
    parts: dict = field(default_factory=dict)
    nbytes: int = 0
    duplicates: int = 0


class CepAssembler:
    """Montagem limitada de versões CEP (diagrama 'Montagem de uma versão')."""

    def __init__(self, limits: CepLimits) -> None:
        self.limits = limits
        self._open: dict[tuple, _Assembly] = {}
        # identidade -> (situação, instante): completa | expirada | descartada
        self._done: OrderedDict[tuple, tuple[str, float]] = OrderedDict()
        self.expired_log: list[dict[str, Any]] = []

    @property
    def open_count(self) -> int:
        return len(self._open)

    @property
    def retained_count(self) -> int:
        return len(self._done)

    def _retain(self, key: tuple, status: str, now: float) -> None:
        self._done[key] = (status, now)
        self._done.move_to_end(key)
        self._purge(now)

    def _purge(self, now: float) -> None:
        limit = self.limits.completed_retention_seconds
        done = self._done
        while done:
            key, (_, t) = next(iter(done.items()))
            if len(done) > self.limits.completed_cache_entries or now - t > limit:
                del done[key]
            else:
                break

    def _discard(self, key: tuple, now: float, code: str, detail: str) -> Reject:
        self._open.pop(key, None)
        self._retain(key, "descartada", now)
        return Reject(code, detail)

    def add(self, producer: str, part: CepPart, now: float) -> CepSnapshot | None:
        """Admite uma parte válida. Devolve a versão completa quando fecha o conjunto."""
        key = (producer, part.sessao, part.num_msg, part.alarme, part.tipo)
        done = self._done.get(key)
        if done is not None:
            if now - done[1] <= self.limits.completed_retention_seconds:
                code = {"completa": "cep_versao_repetida", "expirada": "cep_parte_tardia"}.get(done[0], "cep_identidade_retida")
                raise Reject(code, f"alarme {part.alarme} numMsg {part.num_msg}")
            del self._done[key]
        asm = self._open.get(key)
        if asm is None:
            if part.total > 1 and len(self._open) >= self.limits.parallel_assemblies:
                raise Reject("cep_capacidade_montagens", str(len(self._open)))
            asm = _Assembly(first_t=now, total=part.total, meta=part.meta)
            if part.total > 1:
                self._open[key] = asm
        elif now - asm.first_t >= self.limits.assembly_timeout_seconds:
            # Venceu entre duas verificações periódicas: a parte tardia não reabre a versão.
            self._expire_one(key, asm, now)
            raise Reject("cep_parte_tardia", f"alarme {part.alarme} numMsg {part.num_msg}")
        if part.total != asm.total or part.meta != asm.meta:
            raise self._discard(key, now, "cep_metadados_divergentes", f"alarme {part.alarme} numMsg {part.num_msg}")
        previous = asm.parts.get(part.parte)
        if previous is not None:
            if previous != part.casas:
                raise self._discard(key, now, "cep_parte_conflitante", f"alarme {part.alarme} parte {part.parte}")
            asm.duplicates += 1
            raise Reject("cep_parte_duplicada", f"alarme {part.alarme} parte {part.parte}")
        asm.nbytes += part.nbytes
        if asm.nbytes > self.limits.logical_message_bytes:
            raise self._discard(key, now, "cep_tamanho_logico_excedido", f"alarme {part.alarme}")
        asm.parts[part.parte] = part.casas
        if len(asm.parts) < asm.total:
            return None
        self._open.pop(key, None)
        casas: list[tuple] = []
        for index in range(1, asm.total + 1):
            casas.extend(asm.parts[index])
        if len(casas) > self.limits.houses_per_alarm:
            raise self._discard(key, now, "cep_casas_excedidas", f"{len(casas)} casas")
        if len({c[0] for c in casas}) != len(casas):
            raise self._discard(key, now, "cep_id_repetido", "casa repetida entre partes")
        self._retain(key, "completa", now)
        regra, cod, qtd, clat, clon, raio, ts = asm.meta
        return CepSnapshot(producer, part.sessao, part.alarme, part.num_msg, part.tipo, regra, cod, qtd,
                           clat, clon, raio, ts, tuple(casas), asm.total, asm.nbytes, asm.first_t, now)

    def _expire_one(self, key: tuple, asm: _Assembly, now: float) -> None:
        self._open.pop(key, None)
        self._retain(key, "expirada", now)
        self.expired_log.append({"producer": key[0], "sessao": key[1], "num_msg": key[2], "alarme": key[3],
                                 "tipo": key[4], "partes_recebidas": len(asm.parts), "total_partes": asm.total})

    def expire(self, now: float) -> list[dict[str, Any]]:
        """Descarta montagens vencidas; devolve os diagnósticos gerados desde a última chamada."""
        timeout = self.limits.assembly_timeout_seconds
        for key, asm in [item for item in self._open.items() if now - item[1].first_t >= timeout]:
            self._expire_one(key, asm, now)
        self._purge(now)
        out, self.expired_log = self.expired_log, []
        return out
