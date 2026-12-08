"""Relatório de eventos do M4: último relatório por origem e o que mudou entre relatórios.

As contagens são do M4 (motor de condições dele). O M3 não reavalia condições:
guarda o último relatório de cada origem, mostra os totais acumulados e por
dispositivo, e registra no histórico os eventos novos e as ativações que
aparecem de um relatório para o seguinte.

Para o gráfico do acumulado, guarda também uma série com um ponto a cada mudança dos contadores (total e
total por condição), no instante de recepção. Os valores do M4 já são acumulados: cada ponto substitui o
anterior, nunca é somado. O reinício do M4 (seq volta a 0) entra na série como corte.
"""
from __future__ import annotations

from collections import deque
from typing import Any

RESTART_GAP = 100        # seq menor que o último por mais que isso: o M4 recomeçou a contagem
SERIES_POINTS = 600      # pontos da série do acumulado (só nas mudanças), somando todas as origens


class M4ReportBoard:
    def __init__(self, retained: int) -> None:
        self.sources: dict[str, dict[str, Any]] = {}
        self.history: deque = deque(maxlen=retained)
        self.new_history: list[dict[str, Any]] = []
        self.dirty: set[str] = set()
        self._n = 0
        self.series: deque = deque(maxlen=SERIES_POINTS)
        self.new_series: list[dict[str, Any]] = []
        self._p = 0

    def _point(self, rec: dict[str, Any], restart: bool = False) -> None:
        self._p += 1
        point = {"n": self._p, "fonte": rec["host"], "t": rec["rx_ms"], "seq": rec["seq"], "total": rec["total"],
                 "condicoes": [{"id": c["id"], "expressao": c["expressao"], "total": c["total"]}
                               for c in rec["condicoes"]],
                 "reinicio": restart}
        self.series.append(point)
        self.new_series.append(point)

    def _entry(self, rec: dict[str, Any], kind: str, cond: dict[str, Any] | None = None, **extra: Any) -> dict[str, Any]:
        self._n += 1
        entry = {"n": self._n, "t": rec["rx_ms"], "fonte": rec["host"], "tipo": kind,
                 "condicao": cond["id"] if cond else None, "expressao": cond["expressao"] if cond else None}
        entry.update(extra)
        self.history.append(entry)
        self.new_history.append(entry)
        return entry

    def apply(self, rec: dict[str, Any]) -> tuple[str, list[tuple[str, str]]]:
        """Aplica um relatório normalizado. Devolve (resultado, notas para o diário)."""
        host = rec["host"]
        prev = self.sources.get(host)
        notes: list[tuple[str, str]] = []
        result = "aplicado"
        if prev is None:
            stats = {"recebidos": 1, "lacunas": 0, "reinicios": 0, "primeiro_ms": rec["rx_ms"]}
            notes.append(("info", f"Relatório do M4 recebido de {rec['origem']}: {rec['total']} evento(s) acumulado(s) "
                                  f"em {len(rec['condicoes'])} condição(ões)"))
        else:
            if rec["seq"] == prev["seq"]:
                return "duplicado", notes
            restarted = rec["seq"] < prev["seq"] and (rec["seq"] == 0 or rec["seq"] < prev["seq"] - RESTART_GAP)
            if rec["seq"] < prev["seq"] and not restarted:
                return "fora_de_ordem", notes
            stats = {k: prev[k] for k in ("recebidos", "lacunas", "reinicios", "primeiro_ms")}
            stats["recebidos"] += 1
            if restarted:
                stats["reinicios"] += 1
                result = "reinicio"
                notes.append(("aviso", f"M4 em {host} recomeçou a contagem (seq {prev['seq']} → {rec['seq']})"))
            elif rec["seq"] > prev["seq"] + 1:
                stats["lacunas"] += rec["seq"] - prev["seq"] - 1
            notes.extend(self._changes(prev, rec))
        if prev is None or result == "reinicio" or _counters(rec) != _counters(prev):
            self._point(rec, restart=result == "reinicio")
        self.sources[host] = {**rec, **stats}
        self.dirty.add(host)
        return result, notes

    def _changes(self, prev: dict[str, Any], rec: dict[str, Any]) -> list[tuple[str, str]]:
        notes: list[tuple[str, str]] = []
        if rec["total"] < prev["total"]:
            self._entry(rec, "contadores_reduzidos", antes=prev["total"], depois=rec["total"])
            notes.append(("aviso", f"M4 reduziu o total de eventos de {prev['total']} para {rec['total']} "
                                   "(contadores zerados no M4?)"))
        before = {c["id"]: c for c in prev["condicoes"]}
        for cond in rec["condicoes"]:
            old = before.pop(cond["id"], None)
            if old is None:
                self._entry(rec, "condicao_nova", cond, total=cond["total"])
                notes.append(("info", f"M4: condição {cond['id']} ({cond['expressao']}) passou a constar no relatório"))
                continue
            counts = {row["ied"]: row["eventos"] for row in old["por_ied"]}
            for row in cond["por_ied"]:
                new = row["eventos"] - counts.get(row["ied"], 0)
                if new > 0:
                    self._entry(rec, "eventos", cond, ied=row["ied"], mu=row["mu"], novos=new, total=row["eventos"])
                    notes.append(("aviso", f"M4: condição {cond['id']} ({cond['expressao']}) +{new} evento(s) no IED "
                                           f"{row['ied']}{_mu_text(row['mu'])}, {row['eventos']} no total"))
            was = {a["ied"] for a in old["ativos"]}
            now = {a["ied"]: a["mu"] for a in cond["ativos"]}
            for ied in sorted(now.keys() - was):
                self._entry(rec, "ativou", cond, ied=ied, mu=now[ied])
                notes.append(("aviso", f"M4: condição {cond['id']} ({cond['expressao']}) ativa no IED {ied}"
                                       f"{_mu_text(now[ied])}"))
            for ied in sorted(was - now.keys()):
                mu = next((a["mu"] for a in old["ativos"] if a["ied"] == ied), None)
                self._entry(rec, "desativou", cond, ied=ied, mu=mu)
                notes.append(("info", f"M4: condição {cond['id']} ({cond['expressao']}) deixou de estar ativa no IED "
                                      f"{ied}{_mu_text(mu)}"))
        for cond in before.values():
            self._entry(rec, "condicao_removida", cond)
            notes.append(("info", f"M4: condição {cond['id']} ({cond['expressao']}) saiu do relatório"))
        return notes

    def view(self, hosts=None) -> list[dict[str, Any]]:
        keys = self.sources.keys() if hosts is None else hosts
        return [self.sources[h] for h in keys if h in self.sources]

    def take_new(self) -> list[dict[str, Any]]:
        out, self.new_history = self.new_history, []
        return out

    def take_new_series(self) -> list[dict[str, Any]]:
        out, self.new_series = self.new_series, []
        return out


def _counters(rec: dict[str, Any]) -> tuple:
    return rec["total"], tuple((c["id"], c["total"]) for c in rec["condicoes"])


def _mu_text(mu: str | None) -> str:
    return f" ({mu})" if mu else " (sem vínculo)"
