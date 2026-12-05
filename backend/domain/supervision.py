"""Proteção (M2), eventos geográficos canônicos (M5) e parametrização 100/11.

Separação semântica do memorial: aviso de trip, diagnóstico do M2 e posição da
chave são entidades distintas. Um trip recebido não comprova abertura; ausência
de mensagem não significa normalização.
"""
from __future__ import annotations

import math
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .catalog import Catalog


# --------------------------------------------------------------------- proteção
M2_PROTECTION_ID = "m2-uri"          # TRIP da MU ligado/desligado pelo 200/3 (perfil M2 v0.2)


def _m2_instant(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))      # "Z" só é aceito a partir do Python 3.11
    except (AttributeError, TypeError, ValueError):
        return None


class ProtectionBoard:
    def __init__(self, retained_events: int) -> None:
        self.states: dict[tuple[str, str], dict[str, Any]] = {}
        self.m2_events: deque = deque(maxlen=retained_events)
        self.dirty: set[tuple[str, str]] = set()
        self.new_m2_events: list[dict[str, Any]] = []
        self._last_seq: dict[tuple[str, str, str], int] = {}
        # Alarmes do 200/4 por MU e código: abertos pelo diagnóstico, encerrados por um 200/3 combinado.
        self.m2_alarms: dict[tuple[str, str], dict[str, Any]] = {}
        self.dirty_alarms: set[tuple[str, str]] = set()

    def apply(self, data: dict[str, Any], node_id: str, session_id: str, sequence: int, wall_ms: float) -> str:
        key = (data["mu_id"], data["protection_id"])
        seq_key = (node_id, session_id, data["protection_id"])
        last = self._last_seq.get(seq_key)
        if last is not None and sequence <= last:
            return "tardia"
        self._last_seq[seq_key] = sequence
        previous = self.states.get(key)
        changed = previous is None or previous["estado"] != data["state"]
        self.states[key] = {"mu": data["mu_id"], "protecao": data["protection_id"], "funcao": data["function"],
                            "estado": data["state"], "observado_em": data["observed_at"], "rx_ms": wall_ms,
                            "mudou_ms": wall_ms if changed else previous["mudou_ms"], "no": node_id,
                            "repeticoes": 0 if changed else previous["repeticoes"] + 1}
        self.dirty.add(key)
        return "mudou" if changed else "repetida"

    def state_of_mu(self, mu_id: str | None) -> str:
        """Agregado por MU para a projeção M4: trip > normal > unknown."""
        if mu_id is None:
            return "unknown"
        states = [s["estado"] for (m, _), s in self.states.items() if m == mu_id]
        if "trip" in states:
            return "trip"
        if states and all(s == "normal" for s in states):
            return "normal"
        return "unknown"

    def add_m2_event(self, event: dict[str, Any]) -> None:
        self.m2_events.append(event)
        self.new_m2_events.append(event)

    def apply_m2(self, event: dict[str, Any], wall_ms: float) -> tuple[str, list[tuple[str, str]]]:
        """200/3 e 200/4 já normalizados. Devolve (resultado, entradas de diário).

        Sem ID de evento combinado, um 200/3 com timeStamping anterior ao último aplicado
        é registrado, mas não regride o estado (chegada fora de ordem)."""
        self.add_m2_event(event)
        mu = event.get("mu")
        notes: list[tuple[str, str]] = []
        if mu is None:
            return "sem_vinculo", notes
        if event["classe"] == "diagnostico":
            if not event.get("abre_alarme"):
                return "diagnostico", notes
            key = (mu, event["codigo_erro"])
            alarm = self.m2_alarms.get(key)
            if alarm is None or not alarm["ativo"]:
                alarm = self.m2_alarms[key] = {"mu": mu, "id_mu": event["id_mu"], "codigo": event["codigo_erro"],
                                               "ativo": True, "aberto_ms": wall_ms, "ocorrencias": 0,
                                               "encerrado_ms": None, "encerrado_por": None}
                notes.append(("aviso", f"Alarme {event['codigo_erro']} aberto na {mu} (M2: {event['descricao']})"))
            alarm.update(ocorrencias=alarm["ocorrencias"] + 1, ultimo_ms=wall_ms, tempo_m2=event["tempo_m2"],
                         estado_sistema=event["estado_sistema"], descricao=event["descricao"])
            self.dirty_alarms.add(key)
            return "alarme", notes
        outcome = "evento"
        state = event.get("estado_mapeado")
        if state in ("trip", "normal"):
            key = (mu, M2_PROTECTION_ID)
            previous = self.states.get(key)
            when, before = _m2_instant(event["tempo_m2"]), _m2_instant(previous["observado_em"]) if previous else None
            if when is not None and before is not None and when.tzinfo == before.tzinfo and when < before:
                return "evento_fora_de_ordem", notes
            changed = previous is None or previous["estado"] != state
            funcao = event.get("funcao") or (previous or {}).get("funcao")
            self.states[key] = {"mu": mu, "protecao": M2_PROTECTION_ID, "funcao": funcao, "estado": state,
                                "observado_em": event["tempo_m2"], "rx_ms": wall_ms,
                                "mudou_ms": wall_ms if changed else previous["mudou_ms"], "no": "m2",
                                "repeticoes": 0 if changed else previous["repeticoes"] + 1,
                                "evento": event["tipo_evento"]}
            self.dirty.add(key)
            outcome = "trip" if state == "trip" else "normal"
            if changed:
                notes.append(("aviso" if state == "trip" else "info",
                              f"TRIP {'ligado' if state == 'trip' else 'desligado'} na {mu} pelo M2 "
                              f"({event['tipo_evento']}{f', ANSI {funcao}' if funcao else ''})"))
        for code in event.get("encerra_alarmes", []):
            alarm = self.m2_alarms.get((mu, code))
            if alarm is not None and alarm["ativo"]:
                alarm.update(ativo=False, encerrado_ms=wall_ms, encerrado_por=event["tipo_evento"])
                self.dirty_alarms.add((mu, code))
                notes.append(("info", f"Alarme {code} encerrado na {mu} ({event['tipo_evento']})"))
        return outcome, notes

    def alarms_view(self, keys=None) -> list[dict[str, Any]]:
        keys = self.m2_alarms.keys() if keys is None else keys
        return [self.m2_alarms[k] for k in keys if k in self.m2_alarms]


# --------------------------------------------------------- eventos geográficos
class GeoEventBoard:
    """Eventos `geographic_event` do contrato canônico (até 16 ativos por evento)."""

    def __init__(self, catalog: Catalog, retained: int) -> None:
        self.catalog = catalog
        self.retained = retained
        self.events: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self.dirty: set[str] = set()
        self.conflicts = 0

    def apply(self, data: dict[str, Any], node_id: str, wall_ms: float) -> str:
        event_id = data["event_id"]
        key = f"{node_id}:{event_id}"
        existing = self.events.get(key)
        if existing is not None:
            same = (existing["codigo"] == data["event_code"] and existing["ocorrido_em"] == data["occurred_at"]
                    and tuple(existing["ativos"]) == data["affected_asset_ids"])
            if not same:
                self.conflicts += 1
                return "conflito"            # mesmo ID com conteúdo divergente não é atualização silenciosa
            existing["repeticoes"] += 1
            existing["rx_ms"] = wall_ms
            self.dirty.add(key)
            return "repeticao"
        located, pending = [], []
        for asset_id in data["affected_asset_ids"]:
            pos = self.catalog.position_of(asset_id)
            if pos is None:
                pending.append(asset_id)     # localização pendente: nunca coordenada fictícia
            else:
                located.append({"id": asset_id, "lat": pos[0], "lon": pos[1],
                                "rotulo": self.catalog.assets[asset_id].get("label", asset_id)})
        code = data["event_code"]
        self.events[key] = {"key": key, "id": event_id, "no": node_id, "codigo": code,
                            "tipo": self.catalog.event_types.get(code), "ocorrido_em": data["occurred_at"],
                            "ativos": list(data["affected_asset_ids"]), "localizados": located,
                            "pendentes": pending, "rx_ms": wall_ms, "repeticoes": 0}
        while len(self.events) > self.retained:
            self.events.popitem(last=False)
        self.dirty.add(key)
        return "novo"


# ------------------------------------------------- parametrização M2 (100/11)
class ParameterBlocked(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(slots=True)
class ParameterRequest:
    request_id: str
    mu_id: str
    id_mu: int
    parametro: str
    valor: float
    destination: str
    status: str = "enviado"     # enviado | reconhecido | divergente | nao_confirmado
    requested_ms: float = 0.0
    sent_mono: float = 0.0
    answer_ms: float | None = None
    answer_valor: float | None = None
    latency_ms: float | None = None
    late: bool = False
    notes: list[str] = field(default_factory=list)

    def view(self) -> dict[str, Any]:
        return {"id": self.request_id, "mu": self.mu_id, "id_mu": self.id_mu, "parametro": self.parametro,
                "valor": self.valor, "destino": self.destination, "status": self.status,
                "solicitado_ms": self.requested_ms, "resposta_ms": self.answer_ms,
                "valor_resposta": self.answer_valor, "lat_ms": self.latency_ms, "tardio": self.late,
                "notas": list(self.notes)}


class ParameterBoard:
    """Solicitações 100/11: uma pendente por par MU/parâmetro, sem reenvio automático.

    O valor aplicado nunca é inferido do envio. O booleano de reconhecimento,
    isolado, não comprova aplicação persistente nem causalidade única.
    """

    def __init__(self, m2_cfg: dict[str, Any], profile: dict[str, Any], routes: dict[str, Any],
                 fanout: list[str], retained: int) -> None:
        self.parameters: dict[str, dict[str, Any]] = m2_cfg.get("parameters", {})
        self.numeric = set(profile["output_100_11"]["numeric_parameters"])
        self.curve_parameter = profile["output_100_11"]["curve_parameter"]
        encoding = profile["output_100_11"]["curve_encoding"]
        self.curve_encoding: dict[int, str] | None = {int(k): v for k, v in encoding.items()} if encoding else None
        self.rules: list[tuple[str, str]] = [(r["maior"], r["menor"])
                                             for r in profile["output_100_11"].get("ordering_rules", [])]
        # Último valor que o M2 informou como aplicado (reconhecimento=true), por idMU e parâmetro.
        self.in_force: dict[tuple[int, str], float] = {}
        self.mu_to_m2 = {mu: int(k) for k, mu in m2_cfg.get("mu_ids", {}).items()}
        self.m2_to_mu = {int(k): mu for k, mu in m2_cfg.get("mu_ids", {}).items()}
        self.wait = m2_cfg.get("parameter_wait_ms", 1000) / 1000.0
        self.routes = routes
        self.fanout = fanout
        self.retained = retained
        self.requests: OrderedDict[str, ParameterRequest] = OrderedDict()
        self.pending: dict[tuple[int, str], str] = {}
        self.dirty: set[str] = set()
        self._counter = 0

    def options(self) -> dict[str, Any]:
        params = [{"nome": name, "rotulo": spec.get("label", name), "unidade": spec.get("unit", ""),
                   "min": spec.get("min"), "max": spec.get("max"), "disponivel": name in self.numeric,
                   "situacao": spec.get("status")} for name, spec in self.parameters.items()]
        curve = {"nome": self.curve_parameter, "rotulo": "Tipo de curva", "unidade": "", "min": None,
                 "max": None, "disponivel": self.curve_encoding is not None,
                 "situacao": "indisponível: codificação numérica não definida pelo M2 (IC-06)"}
        if self.curve_encoding is not None:
            curve.update(situacao="códigos combinados com o M2", opcoes=[
                {"valor": code, "rotulo": label} for code, label in sorted(self.curve_encoding.items())])
        params.append(curve)
        return {"parametros": params, "mus": sorted(self.mu_to_m2), "espera_ms": self.wait * 1000,
                "destinos": self.fanout, "regras": [{"maior": hi, "menor": lo} for hi, lo in self.rules]}

    def _check_rules(self, id_mu: int, parametro: str, valor: float) -> None:
        """Regra do M2: pickup_F50 > pickup_F51, conferida com o valor em vigor na MU.
        Só bloqueia quando o M3 conhece o outro valor (confirmado pelo M2); senão o M2 decide."""
        for hi, lo in self.rules:
            if parametro == hi and (id_mu, lo) in self.in_force and valor <= self.in_force[(id_mu, lo)]:
                raise ParameterBlocked("regra_pickup", f"{hi} precisa ser maior que {lo} em vigor "
                                       f"({self.in_force[(id_mu, lo)]:g}); o M2 recusaria sem responder.")
            if parametro == lo and (id_mu, hi) in self.in_force and valor >= self.in_force[(id_mu, hi)]:
                raise ParameterBlocked("regra_pickup", f"{lo} precisa ser menor que {hi} em vigor "
                                       f"({self.in_force[(id_mu, hi)]:g}); o M2 recusaria sem responder.")

    def request(self, mu_id: str, parametro: str, valor: Any, mono: float, wall_ms: float) -> ParameterRequest:
        if mu_id not in self.mu_to_m2:
            raise ParameterBlocked("mu_sem_vinculo_m2", f"MU {mu_id} sem identificador M2 (idMU) configurado.")
        if parametro == self.curve_parameter:
            if self.curve_encoding is None:
                raise ParameterBlocked("parametro_indisponivel", "tipo_curva indisponível: o campo 'valor' é numérico "
                                       "e a codificação não foi definida.")
            if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor)                     or valor != int(valor) or int(valor) not in self.curve_encoding:
                codes = ", ".join(f"{c} = {n}" for c, n in sorted(self.curve_encoding.items()))
                raise ParameterBlocked("valor_invalido", f"tipo_curva aceita só os códigos inteiros {codes}.")
        else:
            spec = self.parameters.get(parametro)
            if spec is None or parametro not in self.numeric:
                raise ParameterBlocked("parametro_sem_mapeamento", f"Parâmetro sem mapeamento no perfil: {parametro}")
            if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
                raise ParameterBlocked("valor_invalido", "Valor deve ser um número finito.")
            lo, hi = spec.get("min"), spec.get("max")
            if (lo is not None and valor < lo) or (hi is not None and valor > hi):
                raise ParameterBlocked("faixa_invalida",
                                       f"Valor fora da faixa configurada [{lo}; {hi}] {spec.get('unit', '')}.")
            self._check_rules(self.mu_to_m2[mu_id], parametro, float(valor))
        if not self.fanout or any(r not in self.routes for r in self.fanout):
            raise ParameterBlocked("destino_nao_configurado", "Endpoint M2 não configurado para 100/11.")
        id_mu = self.mu_to_m2[mu_id]
        if (id_mu, parametro) in self.pending:
            raise ParameterBlocked("solicitacao_pendente",
                                   f"Já existe solicitação pendente para {mu_id}/{parametro}.")
        self._counter += 1
        dest = ", ".join(f"{r} ({self.routes[r]['host']}:{self.routes[r]['port']})" for r in self.fanout)
        req = ParameterRequest(request_id=f"par{self._counter:03d}", mu_id=mu_id, id_mu=id_mu, parametro=parametro,
                               valor=float(valor), destination=dest, requested_ms=wall_ms, sent_mono=mono)
        self.requests[req.request_id] = req
        while len(self.requests) > self.retained:
            self.requests.popitem(last=False)
        self.pending[(id_mu, parametro)] = req.request_id
        self.dirty.add(req.request_id)
        return req

    def wire_object(self, req: ParameterRequest) -> dict[str, Any]:
        valor: float | int = int(req.valor) if req.parametro == self.curve_parameter else req.valor
        return {"URI": "100/11", "idMU": req.id_mu, "parametro": req.parametro, "valor": valor,
                "reconhecimento": False}

    def cancel(self, req: ParameterRequest, detail: str) -> None:
        req.status = "nao_confirmado"
        req.notes.append(f"Falha local de transmissão: {detail}")
        self.pending.pop((req.id_mu, req.parametro), None)
        self.dirty.add(req.request_id)

    def apply_answer(self, obj: dict[str, Any], mono: float, wall_ms: float) -> str:
        """Retorno 100/11 do M2 (convenção candidata: mesmo objeto com reconhecimento=true)."""
        id_mu, parametro = obj.get("idMU"), obj.get("parametro")
        if isinstance(id_mu, bool) or not isinstance(id_mu, int) or not isinstance(parametro, str):
            return "retorno_invalido"
        if obj.get("reconhecimento") is not True:
            return "retorno_sem_reconhecimento"
        valor = obj.get("valor")
        request_id = self.pending.get((id_mu, parametro))
        late = False
        if request_id is None:
            # Retorno tardio: associa à solicitação expirada mais recente do mesmo par.
            for req in reversed(self.requests.values()):
                if req.id_mu == id_mu and req.parametro == parametro and req.status == "nao_confirmado" \
                        and req.answer_ms is None:
                    request_id, late = req.request_id, True
                    break
            if request_id is None:
                return "retorno_sem_solicitacao"
        req = self.requests[request_id]
        req.answer_ms = wall_ms
        req.latency_ms = round((mono - req.sent_mono) * 1000.0, 1)
        req.answer_valor = float(valor) if isinstance(valor, (int, float)) and not isinstance(valor, bool) else None
        req.late = late
        if req.answer_valor is not None:
            self.in_force[(id_mu, parametro)] = req.answer_valor     # M2: reconhecimento=true quer dizer aplicado
        compatible = req.answer_valor is not None and math.isclose(req.answer_valor, req.valor, rel_tol=1e-9, abs_tol=1e-12)
        if late:
            req.notes.append("Retorno recebido após a espera local; a solicitação permanece como não confirmada no prazo.")
        elif compatible:
            req.status = "reconhecido"
            req.notes.append("Reconhecimento compatível (MU, parâmetro e valor): o M2 informa o valor como em uso na MU. "
                             "Não comprova aplicação persistente no M2.")
        else:
            req.status = "divergente"
            req.notes.append("Retorno divergente do valor solicitado.")
        if not late:
            self.pending.pop((id_mu, parametro), None)
        self.dirty.add(req.request_id)
        return "retorno_tardio" if late else ("reconhecido" if compatible else "divergente")

    def tick(self, mono: float) -> None:
        for key, request_id in list(self.pending.items()):
            req = self.requests.get(request_id)
            if req is None or mono - req.sent_mono >= self.wait:
                if req is not None:
                    req.status = "nao_confirmado"
                    req.notes.append("Sem retorno na espera local. A expiração não cancela o datagrama transmitido.")
                    self.dirty.add(request_id)
                del self.pending[key]
