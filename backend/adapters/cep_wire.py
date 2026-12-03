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
    assembly_timeout_seconds: float = 1.0      # perfil 0.5: inatividade (sem parte nova) da montagem
    assembly_max_seconds: float = 5.0          # perfil 0.5: duração máxima de uma montagem
    accept_partial: bool = False               # perfil 0.5: aplica a versão com as partes recebidas
    assembly_budget_bytes: int = 33554432      # teto global de bytes em montagens abertas
    houses_per_alarm: int = 1000
    max_house_links: int = 200000              # teto global de vínculos casa–alarme ativos por produtor
    unconfirmed_retention_seconds: float = 25.0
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
        d = cls()
        return cls(
            udp_json_bytes=cfg["udp_json_bytes"],
            session_manifest_max_bytes=cfg["session_manifest_max_bytes"],
            logical_message_bytes=cfg["logical_message_bytes"],
            parts_per_message=cfg["parts_per_message"],
            parallel_assemblies=cfg["parallel_assemblies"],
            assembly_timeout_seconds=float(cfg["assembly_timeout_seconds"]),
            assembly_max_seconds=float(cfg.get("assembly_max_seconds", d.assembly_max_seconds)),
            accept_partial=bool(cfg.get("accept_partial", d.accept_partial)),
            assembly_budget_bytes=int(cfg.get("assembly_budget_bytes", d.assembly_budget_bytes)),
            houses_per_alarm=cfg["houses_per_alarm"],
            max_house_links=int(cfg.get("max_house_links", d.max_house_links)),
            unconfirmed_retention_seconds=float(cfg.get("unconfirmed_retention_seconds", d.unconfirmed_retention_seconds)),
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
    """Versão de um alarme (abertura ou atualização integral). `partial` indica que só
    `parts_received` de `n_partes` partes chegaram (perfil 0.5, montagem encerrada por prazo)."""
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
    partial: bool = False
    parts_received: int = 0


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
    last_t: float
    total: int
    meta: tuple
    parts: dict = field(default_factory=dict)
    nbytes: int = 0
    duplicates: int = 0


class CepAssembler:
    """Montagem limitada de versões CEP (diagrama 'Montagem de uma versão').

    Perfil 0.4: prazo de 1 s desde a primeira parte; versão incompleta é descartada.
    Perfil 0.5 (`accept_partial`): a montagem termina após `assembly_timeout_seconds` sem parte
    nova ou `assembly_max_seconds` no total; se incompleta, a versão é entregue PARCIAL, com as
    partes recebidas, e o domínio a marca como tal (não remove casas com base nela).
    Uma versão mais nova do mesmo alarme encerra a montagem mais antiga ainda aberta.
    """

    def __init__(self, limits: CepLimits) -> None:
        self.limits = limits
        self._open: dict[tuple, _Assembly] = {}
        self._by_alarm: dict[tuple, tuple] = {}          # (produtor, sessão, alarme) -> montagem aberta
        self._open_bytes = 0
        # identidade -> (situação, instante): completa | parcial | expirada | descartada | superada
        self._done: OrderedDict[tuple, tuple[str, float]] = OrderedDict()
        self.expired_log: list[dict[str, Any]] = []
        self.ready: list[CepSnapshot] = []

    @property
    def open_count(self) -> int:
        return len(self._open)

    @property
    def open_bytes(self) -> int:
        return self._open_bytes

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

    def _pop(self, key: tuple) -> _Assembly | None:
        asm = self._open.pop(key, None)
        if asm is not None:
            self._open_bytes -= asm.nbytes
            if self._by_alarm.get(key[:2] + (key[3],)) == key:
                del self._by_alarm[key[:2] + (key[3],)]
        return asm

    def _discard(self, key: tuple, now: float, code: str, detail: str) -> Reject:
        self._pop(key)
        self._retain(key, "descartada", now)
        return Reject(code, detail)

    def _late(self, asm: _Assembly, now: float) -> bool:
        lim = self.limits
        if lim.accept_partial:
            return now - asm.last_t >= lim.assembly_timeout_seconds or now - asm.first_t >= lim.assembly_max_seconds
        return now - asm.first_t >= lim.assembly_timeout_seconds

    def _build(self, key: tuple, asm: _Assembly, now: float, partial: bool) -> CepSnapshot | None:
        casas: list[tuple] = []
        for index in sorted(asm.parts):
            casas.extend(asm.parts[index])
        if len(casas) > self.limits.houses_per_alarm:
            raise self._discard(key, now, "cep_casas_excedidas", f"{len(casas)} casas")
        if len({c[0] for c in casas}) != len(casas):
            raise self._discard(key, now, "cep_id_repetido", "casa repetida entre partes")
        producer, sessao, num_msg, alarme, tipo = key
        regra, cod, qtd, clat, clon, raio, ts = asm.meta
        return CepSnapshot(producer, sessao, alarme, num_msg, tipo, regra, cod, qtd, clat, clon, raio, ts, tuple(casas),
                           asm.total, asm.nbytes, asm.first_t, now, partial, len(asm.parts))

    def add(self, producer: str, part: CepPart, now: float) -> CepSnapshot | None:
        """Admite uma parte válida. Devolve a versão completa quando fecha o conjunto."""
        key = (producer, part.sessao, part.num_msg, part.alarme, part.tipo)
        done = self._done.get(key)
        if done is not None:
            if now - done[1] <= self.limits.completed_retention_seconds:
                code = {"completa": "cep_versao_repetida", "expirada": "cep_parte_tardia",
                        "parcial": "cep_parte_tardia", "superada": "cep_parte_tardia"}.get(done[0], "cep_identidade_retida")
                raise Reject(code, f"alarme {part.alarme} numMsg {part.num_msg}")
            del self._done[key]
        asm = self._open.get(key)
        lim = self.limits
        if asm is None:
            alarm_key = (producer, part.sessao, part.alarme)
            older = self._by_alarm.get(alarm_key)
            if older is not None and older[2] < part.num_msg:
                self._finish(older, self._open[older], now, superseded=True)
            if part.total > 1:
                if len(self._open) >= lim.parallel_assemblies or self._open_bytes + part.nbytes > lim.assembly_budget_bytes:
                    raise Reject("cep_capacidade_montagens", f"{len(self._open)} montagens, {self._open_bytes} bytes")
            asm = _Assembly(first_t=now, last_t=now, total=part.total, meta=part.meta)
            if part.total > 1:
                self._open[key] = asm
                if older is None or older[2] < part.num_msg:
                    self._by_alarm[alarm_key] = key
        elif self._late(asm, now):
            # Venceu entre duas verificações periódicas: a parte tardia não reabre a versão.
            self._finish(key, asm, now)
            raise Reject("cep_parte_tardia", f"alarme {part.alarme} numMsg {part.num_msg}")
        if part.total != asm.total or part.meta != asm.meta:
            raise self._discard(key, now, "cep_metadados_divergentes", f"alarme {part.alarme} numMsg {part.num_msg}")
        previous = asm.parts.get(part.parte)
        if previous is not None:
            if previous != part.casas:
                raise self._discard(key, now, "cep_parte_conflitante", f"alarme {part.alarme} parte {part.parte}")
            asm.duplicates += 1                       # repetição não renova nenhum prazo
            raise Reject("cep_parte_duplicada", f"alarme {part.alarme} parte {part.parte}")
        if key in self._open:
            if self._open_bytes + part.nbytes > lim.assembly_budget_bytes:
                # teto global de memória das montagens: a parte é recusada e a versão termina parcial
                raise Reject("cep_capacidade_montagens", f"{self._open_bytes} bytes em montagem")
            self._open_bytes += part.nbytes
        asm.nbytes += part.nbytes
        if asm.nbytes > lim.logical_message_bytes:
            raise self._discard(key, now, "cep_tamanho_logico_excedido", f"alarme {part.alarme}")
        asm.parts[part.parte] = part.casas
        asm.last_t = now
        if len(asm.parts) < asm.total:
            return None
        self._pop(key)
        snap = self._build(key, asm, now, partial=False)
        self._retain(key, "completa", now)
        return snap

    def _finish(self, key: tuple, asm: _Assembly, now: float, superseded: bool = False) -> None:
        """Encerra uma montagem incompleta. No perfil 0.5 ela vira versão PARCIAL, inclusive quando
        uma versão mais nova do mesmo alarme começa (as partes de uma mensagem vêm em sequência,
        então a anterior já terminou). No perfil 0.4 é descartada ('expirada' ou 'superada')."""
        self._pop(key)
        applied = False
        if self.limits.accept_partial and asm.parts:
            try:
                snap = self._build(key, asm, now, partial=True)
            except Reject:
                return                                 # _build já descartou e reteve a identidade
            self.ready.append(snap)
            status, applied = "parcial", True
        else:
            status = "superada" if superseded else "expirada"
        self._retain(key, status, now)
        self.expired_log.append({"producer": key[0], "sessao": key[1], "num_msg": key[2], "alarme": key[3],
                                 "tipo": key[4], "partes_recebidas": len(asm.parts), "total_partes": asm.total,
                                 "situacao": status, "aplicada_parcial": applied,
                                 "motivo": "versao_mais_nova" if superseded else "prazo"})

    def take_ready(self) -> list[CepSnapshot]:
        out, self.ready = self.ready, []
        return out

    def expire(self, now: float) -> list[dict[str, Any]]:
        """Encerra montagens vencidas; devolve os diagnósticos gerados desde a última chamada.
        Versões parciais produzidas ficam em `take_ready()`."""
        for key, asm in [item for item in self._open.items() if self._late(item[1], now)]:
            self._finish(key, asm, now)
        self._purge(now)
        out, self.expired_log = self.expired_log, []
        return out
