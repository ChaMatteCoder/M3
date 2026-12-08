"""Perfis externos documentados (M3-RI-02): conversão para o modelo interno comum.

A seleção de perfil é sempre explícita (endpoint configurado ou discriminador
declarado). Não se tenta "o parser que der certo": formato desconhecido gera
diagnóstico, nunca inferência de grandeza.
"""
from __future__ import annotations

import math
from typing import Any

from ..domain.measurements import MeasurementIn
from .canonical import _ID, parse_time
from .strict_json import Reject


def _rms(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise Reject("valor_invalido", where)
    value = float(value)
    if not math.isfinite(value):
        raise Reject("numero_nao_finito", where)
    if value < 0:
        raise Reject("rms_negativo", where)
    return value


class HeitorM1Profile:
    """M1 (Heitor): JSON achatado rms_fase_a/b/c com contador local.

    v0.1 (S-09): sem identificação; a MU vem da origem de rede (alias configurado ou chave
    temporária de descoberta, com vínculo pendente).
    v0.2 (combinado com o M2 em 04/12/2026): {"URI":"99/1","idMU":1,"seq":1234,"timestamp":...,
    "rms_fase_a/b/c":...,"pickup_ativo":false}. O idMU inteiro segue a mesma numeração do M2
    (mapa `mu_ids`); idMU fora do mapa vira chave temporária "m1-idmu-N" (vínculo pendente).
    `seq` não é usado para descartar mensagens: serve para diagnóstico de lacunas e ordem.
    O contador `timestamp` é preservado bruto e NÃO é convertido para UTC.
    O M1 publica a mesma medição RMS em 99/1 e em 99/2 (este com `pickup_ativo: true`, durante
    a falta, conforme capturado na rede do grupo em 06/12/2026); os dois são aceitos.
    """

    URI = "99/1"
    URIS = frozenset({"99/1", "99/2"})

    def __init__(self, profile: dict[str, Any], cfg: dict[str, Any]) -> None:
        self.profile_id = f"{profile['profile']}-{profile['revision']}"
        self.channel_paths: dict[str, str] = profile["channel_paths"]
        self.wire_fields = frozenset(profile["wire_fields"])
        self.unit = profile["unit"]
        self.discover = bool(cfg.get("discover_unknown_origins", True))
        self.mu_ids = {int(k): v for k, v in cfg.get("mu_ids", {}).items()}
        self.by_endpoint: dict[tuple[str, int], str] = {}
        self.by_host: dict[str, str] = {}
        for origin in cfg.get("origins", []):
            if origin.get("port") is None:
                self.by_host[origin["host"]] = origin["mu_id"]
            else:
                self.by_endpoint[(origin["host"], int(origin["port"]))] = origin["mu_id"]
        self.seq_state: dict[str, dict[str, int]] = {}

    def matches(self, obj: dict[str, Any]) -> bool:
        """Discriminador declarado: URI 99/1 ou 99/2 (v0.2) ou campos RMS do perfil sem protocolo/URI (v0.1)."""
        if obj.get("URI") in self.URIS:
            return True
        return "protocol" not in obj and "URI" not in obj and any(p in obj for p in self.channel_paths.values())

    def _seq(self, mu_id: str, seq: int) -> dict[str, int]:
        st = self.seq_state.setdefault(mu_id, {"ultimo": -1, "lacunas": 0, "fora_de_ordem": 0, "reinicios": 0})
        last = st["ultimo"]
        if last < 0:
            pass
        elif seq == last + 1:
            pass
        elif seq > last + 1:
            st["lacunas"] += seq - last - 1                # pacotes que não chegaram (ou chegarão fora de ordem)
        elif seq < last - 100:
            st["reinicios"] += 1                           # contador recomeçou: provável reinício da placa
        else:
            st["fora_de_ordem"] += 1
            return st
        st["ultimo"] = seq
        return st

    def normalize(self, obj: dict[str, Any], addr: tuple[str, int], now: float) -> MeasurementIn:
        if "URI" in obj and obj["URI"] not in self.URIS:
            raise Reject("uri_desconhecida", str(obj["URI"])[:40])
        samples = tuple((ch, _rms(obj[path], path)) for ch, path in self.channel_paths.items() if path in obj)
        if not samples:
            raise Reject("sem_canal_rms", "nenhum campo rms_fase_* presente")
        for flag in ("pickup_ativo", "anomalia"):
            if flag in obj and not isinstance(obj[flag], bool):
                raise Reject("campo_invalido", flag)
        raw_clock = obj.get("timestamp")
        if raw_clock is not None and (isinstance(raw_clock, bool) or not isinstance(raw_clock, (int, float))):
            raise Reject("campo_invalido", "timestamp")
        seq = obj.get("seq")
        if seq is not None and (isinstance(seq, bool) or not isinstance(seq, int) or seq < 0):
            raise Reject("campo_invalido", "seq")
        host, port = addr[0], addr[1]
        if "idMU" in obj:
            id_mu = obj["idMU"]
            if isinstance(id_mu, bool) or not isinstance(id_mu, int) or id_mu < 0:
                raise Reject("campo_invalido", "idMU")
            mu_id = self.mu_ids.get(id_mu) or f"m1-idmu-{id_mu}"   # fora do mapa: vínculo pendente
        else:
            mu_id = self.by_endpoint.get((host, port)) or self.by_host.get(host)
            if mu_id is None:
                if not self.discover:
                    raise Reject("origem_sem_perfil", f"{host}:{port}")
                mu_id = f"m1-{host.replace(':', '.')}-{port}"       # chave temporária de descoberta
        flags: dict[str, Any] = {k: obj[k] for k in ("pickup_ativo", "anomalia") if k in obj}
        if seq is not None:
            st = self._seq(mu_id, seq)
            flags.update(seq=seq, seq_lacunas=st["lacunas"], seq_fora_de_ordem=st["fora_de_ordem"],
                         seq_reinicios=st["reinicios"])
        extras = sorted(set(obj) - self.wire_fields)
        if extras:
            flags["campos_extras"] = extras[:8]
        return MeasurementIn(t_rx=now, profile=self.profile_id, origin=f"{host}:{port}", mu_id=mu_id,
                             samples=samples, node_id=None, session_id=None, sequence=None,
                             producer_time=None if raw_clock is None else str(raw_clock),
                             producer_time_kind="contador_bruto" if raw_clock is not None else "desconhecido",
                             flags=flags or None, unit_in=self.unit)


def _path(obj: Any, dotted: str) -> Any:
    for part in dotted.split("."):
        if not isinstance(obj, dict) or part not in obj:
            raise Reject("campo_ausente", dotted)
        obj = obj[part]
    return obj


class DeclarativeRmsProfile:
    """Carregador genérico de perfil declarativo (ex.: correntes RMS em mA).

    Declara caminho do ID, dos canais e do horário, e a conversão de unidade.
    Só aceita `quantity: current_rms`: um valor instantâneo não vira RMS por
    mudança de rótulo ou escala.
    """

    def __init__(self, profile: dict[str, Any]) -> None:
        if profile.get("quantity") != "current_rms":
            raise ValueError("perfil declarativo: somente current_rms é admitido")
        if profile.get("unit_out") != "A" or profile.get("codec") != "json":
            raise ValueError("perfil declarativo: saída deve ser ampere em JSON")
        scale = profile.get("scale")
        if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not math.isfinite(scale) or scale <= 0:
            raise ValueError("perfil declarativo: escala inválida")
        self.profile_id = profile["profile_id"]
        self.producer_id: str | None = profile.get("producer_id")   # produtor lógico declarado no perfil
        self.scale = float(scale)
        self.unit_in = profile["unit_in"]
        self.mu_id_path = profile["mu_id_path"]
        self.mu_id_map: dict[str, str] = profile.get("mu_id_map", {})
        self.time_path = profile.get("time_path")
        self.sample_paths: dict[str, str] = profile["sample_paths"]

    def normalize(self, obj: dict[str, Any], addr: tuple[str, int], now: float) -> MeasurementIn:
        raw_id = _path(obj, self.mu_id_path)
        if not isinstance(raw_id, str):
            raise Reject("id_invalido", self.mu_id_path)
        mu_id = self.mu_id_map.get(raw_id, raw_id)
        if not (1 <= len(mu_id) <= 64) or not _ID.match(mu_id):
            raise Reject("id_invalido", self.mu_id_path)
        samples = []
        for channel, path in self.sample_paths.items():
            try:
                raw = _path(obj, path)
            except Reject:
                continue                       # fase ausente permanece ausente
            samples.append((channel, _rms(raw, path) * self.scale))
        if not samples:
            raise Reject("sem_canal_rms", "nenhum canal declarado presente")
        producer_time = None
        if self.time_path:
            try:
                producer_time = parse_time(_path(obj, self.time_path), self.time_path)
            except Reject as exc:
                if exc.code != "campo_ausente":
                    raise
        return MeasurementIn(t_rx=now, profile=self.profile_id, origin=f"{addr[0]}:{addr[1]}", mu_id=mu_id,
                             samples=tuple(samples), node_id=self.producer_id or f"{self.profile_id}:{raw_id}",
                             session_id=None,
                             sequence=None, producer_time=producer_time,
                             producer_time_kind="utc" if producer_time else "desconhecido", unit_in=self.unit_in)


class M2UriProfile:
    """M2 (S-10): recursos selecionados pelo campo URI.

    200/3 evento de proteção e 200/4 diagnóstico entram no M3; 100/11 é a
    solicitação de parametrização que o M3 envia e cujo retorno reconhece.
    Rótulos de tipoEvento sem mapeamento no perfil são preservados como
    diagnóstico: não se inventa estado trip/normal. Na v0.2, INICIO_CURTO_50/51
    ligam o TRIP da MU, FIM_EVENTO desliga, e os avisos de MU restabelecida ou
    removida encerram o alarme de timeout do 200/4.
    """

    def __init__(self, profile: dict[str, Any], mu_ids: dict[str, str]) -> None:
        self.profile_id = f"{profile['profile']}-{profile['revision']}"
        self.fields_200_3 = frozenset(profile["inputs_to_m3"]["200/3"]["fields"])
        self.fields_200_4 = frozenset(profile["inputs_to_m3"]["200/4"]["fields"])
        raw_map = profile["inputs_to_m3"]["200/3"].get("event_value_map", {})
        # v0.1 aceitava rótulo -> estado; v0.2 usa rótulo -> {estado, funcao, encerra_alarmes}
        self.event_map: dict[str, dict[str, Any]] = {
            str(k): (dict(v) if isinstance(v, dict) else {"estado": v}) for k, v in raw_map.items()}
        self.alarm_codes = frozenset(profile["inputs_to_m3"]["200/4"].get("alarm_codes", []))
        self.m2_to_mu = {int(k): v for k, v in mu_ids.items()}

    def _mu(self, obj: dict[str, Any]) -> tuple[int, str | None]:
        id_mu = obj.get("idMU")
        if isinstance(id_mu, bool) or not isinstance(id_mu, int):
            raise Reject("campo_invalido", "idMU")
        return id_mu, self.m2_to_mu.get(id_mu)

    def normalize(self, obj: dict[str, Any], addr: tuple[str, int], wall_ms: float) -> tuple[str, dict[str, Any]]:
        """Devolve (classe, registro): classe em evento | diagnostico | retorno_parametro."""
        uri = obj.get("URI")
        if uri == "100/11":
            return "retorno_parametro", obj
        if uri not in ("200/3", "200/4"):
            raise Reject("uri_desconhecida", str(uri)[:40])
        expected = self.fields_200_3 if uri == "200/3" else self.fields_200_4
        missing = expected - obj.keys()
        if missing:
            raise Reject("campo_ausente", ", ".join(sorted(missing)))
        id_mu, mu_id = self._mu(obj)
        description = obj.get("descricao")
        if not isinstance(description, str):
            raise Reject("campo_invalido", "descricao")
        base = {"uri": uri, "id_mu": id_mu, "mu": mu_id, "tempo_m2": str(obj.get("timeStamping"))[:40],
                "descricao": description[:200], "rx_ms": wall_ms, "origem": f"{addr[0]}:{addr[1]}"}
        if uri == "200/3":
            label = obj.get("tipoEvento")
            if not isinstance(label, (str, int)) or isinstance(label, bool):
                raise Reject("campo_invalido", "tipoEvento")
            mapped = self.event_map.get(str(label), {})
            base.update(classe="evento", tipo_evento=str(label)[:60], estado_mapeado=mapped.get("estado"),
                        funcao=mapped.get("funcao"), encerra_alarmes=list(mapped.get("encerra_alarmes", [])))
            return "evento", base
        code = obj.get("codigoErro")
        if not isinstance(code, (str, int)) or isinstance(code, bool):
            raise Reject("campo_invalido", "codigoErro")
        base.update(classe="diagnostico", codigo_erro=str(code)[:60], estado_sistema=str(obj.get("estadoSistema"))[:40],
                    abre_alarme=str(code) in self.alarm_codes)
        return "diagnostico", base


def _count(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise Reject("campo_invalido", where)
    return value


def _ied(value: Any, where: str) -> int:
    """Número do IED: inteiro, ou texto só com dígitos (chave de objeto JSON)."""
    if isinstance(value, str) and value.isdigit() and len(value) <= 9:
        return int(value)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise Reject("campo_invalido", where)
    return value


class M4ReportProfile:
    """M4 (Anderson): relatório de eventos acumulados, capturado na rede do grupo em 06/12/2026.

    {"origem":"M4","seq":2301,"timestamp_ms":1796597839830,"total_eventos":2,"por_ied":{"4":1,"3":1},
     "condicoes":[{"id":1,"expressao":"Ia > 15","total":2,"por_ied":{"4":1,"3":1},"ieds_ativos":[]}]}

    Publicado a cada ~500 ms para a porta do M3 (5003). Desde o ensaio de 07/12/2026 no switch, o M4 envia sem
    `timestamp_ms`: o campo é opcional e, quando vem, é validado. O número do IED segue a numeração idMU
    do M1/M2 (mapa `mu_ids`); IED fora do mapa fica sem vínculo, sem inventar a MU. As contagens
    são do M4: o M3 só mostra e registra o que mudou, não reavalia as condições.
    """

    FIELDS = frozenset({"origem", "seq", "total_eventos", "por_ied", "condicoes"})      # timestamp_ms é opcional
    MAX_CONDITIONS = 64
    MAX_IEDS = 64

    def __init__(self, mu_ids: dict[Any, str]) -> None:
        self.mu_ids = {int(k): v for k, v in mu_ids.items()}

    @staticmethod
    def matches(obj: dict[str, Any]) -> bool:
        return obj.get("origem") == "M4"

    def _per_ied(self, value: Any, where: str) -> list[dict[str, Any]]:
        if not isinstance(value, dict) or len(value) > self.MAX_IEDS:
            raise Reject("campo_invalido", where)
        rows = [{"ied": _ied(k, where), "mu": None, "eventos": _count(v, f"{where}.{k}")} for k, v in value.items()]
        for row in rows:
            row["mu"] = self.mu_ids.get(row["ied"])
        return sorted(rows, key=lambda r: r["ied"])

    def normalize(self, obj: dict[str, Any], addr: tuple[str, int], wall_ms: float) -> dict[str, Any]:
        missing = self.FIELDS - obj.keys()
        if missing:
            raise Reject("campo_ausente", ", ".join(sorted(missing)))
        stamp = obj.get("timestamp_ms")
        if stamp is not None and (isinstance(stamp, bool) or not isinstance(stamp, (int, float))
                                  or not math.isfinite(stamp)):
            raise Reject("campo_invalido", "timestamp_ms")
        conds = obj["condicoes"]
        if not isinstance(conds, list) or len(conds) > self.MAX_CONDITIONS:
            raise Reject("campo_invalido", "condicoes")
        out_conds = []
        for i, c in enumerate(conds):
            where = f"condicoes[{i}]"
            if not isinstance(c, dict):
                raise Reject("campo_invalido", where)
            expr = c.get("expressao")
            active = c.get("ieds_ativos", [])
            if not isinstance(expr, str) or not isinstance(active, list) or len(active) > self.MAX_IEDS:
                raise Reject("campo_invalido", where)
            ids = sorted({_ied(x, f"{where}.ieds_ativos") for x in active})
            out_conds.append({"id": _count(c.get("id"), f"{where}.id"), "expressao": expr[:120],
                              "total": _count(c.get("total"), f"{where}.total"),
                              "por_ied": self._per_ied(c.get("por_ied", {}), f"{where}.por_ied"),
                              "ativos": [{"ied": n, "mu": self.mu_ids.get(n)} for n in ids]})
        return {"host": addr[0], "origem": f"{addr[0]}:{addr[1]}", "seq": _count(obj["seq"], "seq"),
                "timestamp_ms": stamp, "total": _count(obj["total_eventos"], "total_eventos"),
                "por_ied": self._per_ied(obj["por_ied"], "por_ied"), "condicoes": out_conds, "rx_ms": wall_ms}
