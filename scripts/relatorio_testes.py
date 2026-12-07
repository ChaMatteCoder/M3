"""Gera o relatório de verificação (Markdown) a partir do JUnit XML do pytest.

Associa cada teste aos casos VD/VI/VQ do memorial e registra versão e ambiente,
conforme o 'Registro padronizado de ensaio'. Evidência de simulador é declarada como tal.
"""
from __future__ import annotations

import importlib.metadata
import platform
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CASES = {
    "VD-01": "M3-RF-01/02 inventário e gráfico por MU", "VD-02": "M3-RF-03/04 incorporação automática",
    "VD-03": "M3-RF-05/06 unifilar e últimos valores", "VD-04": "M3-RF-07 estado das chaves M6",
    "VD-05": "M3-RF-08 comandos de abertura/fechamento", "VD-06": "M3-RF-09/10 mapa de eventos M5",
    "VI-01": "M3-RI-01 catálogo e vínculos", "VI-02": "M3-RI-02 perfis e modelo comum",
    "VI-03": "M3-RI-03 avisos do M2", "VI-04": "M3-RI-04 saída M4", "VI-05": "M3-RI-05 andamento de comandos",
    "VI-06": "M3-RI-06 simuladores e rede entre processos", "VI-07": "M3-RI-07 ciclo CEP",
    "VI-08": "M3-RI-08 parametrização 100/11", "VQ-01": "M3-RQ-01 entradas inválidas",
    "VQ-02": "M3-RQ-02 latência local", "VQ-03": "M3-RQ-03 recursos finitos", "VQ-04": "M3-RQ-04 estados distintos",
    "VQ-05": "M3-RQ-05 natureza RMS, unidade e tempo", "VQ-06": "M3-RQ-06 pacote reproduzível",
}
FILE_DEFAULT = {"test_vi07_cep": "VI-07", "test_contrato_canonico": "VQ-01", "test_api_ws": "VQ-03",
                "test_rede_processos": "VI-06", "test_m6_origem": "VI-05",
                "test_escuta_tolerante": "VI-06"}


def case_of(classname: str, name: str) -> str:
    m = re.match(r"test_(v[dqi])(\d{2})", name)
    if m:
        return f"{m.group(1).upper()}-{m.group(2)}"
    module = classname.split(".")[-1]
    if module == "test_vq_qualidade" and "servico" in name:
        return "VI-01"
    return FILE_DEFAULT.get(module, "VQ-01" if "invalid" in name or "sintaxe" in name else "outros")


def main(xml_path: str, out_path: str) -> None:
    root = ET.parse(xml_path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root)
    rows = defaultdict(list)
    totals = {"passou": 0, "falhou": 0, "pulado": 0}
    for suite in suites:
        for tc in suite.iter("testcase"):
            status = "passou"
            detail = ""
            for tag, label in (("failure", "falhou"), ("error", "falhou"), ("skipped", "pulado")):
                node = tc.find(tag)
                if node is not None:
                    status = label
                    detail = (node.get("message") or "")[:160]
            totals[status] += 1
            rows[case_of(tc.get("classname", ""), tc.get("name", ""))].append((tc.get("name"), status, detail,
                                                                               float(tc.get("time", 0))))
    versions = {p: importlib.metadata.version(p) for p in ("fastapi", "uvicorn", "websockets", "pytest", "jsonschema")}
    lines = [
        "# Relatório de verificação automatizada — M3", "",
        f"- Data: {datetime.now().isoformat(timespec='seconds')}",
        f"- Sistema: {platform.platform()} · CPU: {platform.processor()} · Python {platform.python_version()}",
        f"- Bibliotecas: " + ", ".join(f"{k} {v}" for k, v in versions.items()),
        f"- Resultado: {totals['passou']} passaram, {totals['falhou']} falharam, {totals['pulado']} pulados",
        "- Alcance: entradas sintéticas e simuladores controlados (feedback M6 simulado). Não comprova integração",
        "  com os módulos reais dos colegas, atuação física nem capacidade em LAN; esses ensaios são registrados à parte.",
        "", "| Caso | Requisito | Testes | Resultado |", "|---|---|---:|---|",
    ]
    for case in list(CASES) + ["outros"]:
        items = rows.get(case, [])
        if not items:
            if case != "outros":
                lines.append(f"| {case} | {CASES[case]} | 0 | não automatizado nesta campanha |")
            continue
        failed = [i for i in items if i[1] == "falhou"]
        verdict = "passou" if not failed else f"FALHOU ({len(failed)})"
        lines.append(f"| {case} | {CASES.get(case, 'apoio')} | {len(items)} | {verdict} |")
    lines += ["", "## Detalhe por teste", ""]
    for case in sorted(rows):
        lines.append(f"### {case}")
        for name, status, detail, secs in rows[case]:
            lines.append(f"- `{name}` — {status} ({secs:.2f} s){' — ' + detail if detail else ''}")
        lines.append("")
    Path(out_path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Relatório: {out_path} ({totals['passou']} ok, {totals['falhou']} falhas)")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
