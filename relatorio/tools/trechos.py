"""Extrai do repositório os trechos de código citados no relatório, com a numeração real das linhas.

Uso (na raiz do repositório):  python3 relatorio/tools/trechos.py
Gera relatorio/trechos/<nome>.tex (blocos Verbatim coloridos pelo Pygments) e relatorio/trechos/estilo.tex.
Cada trecho é uma lista de intervalos [primeira, última] do arquivo; intervalos separados viram blocos
distintos, ligados no PDF por uma marca de omissão. Nada é reescrito à mão: o PDF mostra o código do commit.
"""
from __future__ import annotations

from pathlib import Path

from pygments import highlight
from pygments.formatters import LatexFormatter
from pygments.lexers import get_lexer_by_name

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "relatorio" / "trechos"

TRECHOS = {
    "parser_estrito": ("backend/adapters/strict_json.py", [(54, 75)]),
    "on_main": ("backend/application/coordinator.py", [(352, 380)]),
    "admit": ("backend/application/coordinator.py", [(321, 338)]),
    "process": ("backend/application/coordinator.py", [(555, 562), (579, 581), (604, 606), (611, 618)]),
    "tarefas": ("backend/runtime.py", [(129, 132), (298, 317)]),
    "tolerante": ("backend/runtime.py", [(46, 54)]),
    "dedup": ("backend/adapters/udp.py", [(90, 103)]),
    "guard": ("backend/runtime.py", [(152, 164)]),
    "cep_split": ("backend/adapters/cep_ingress.py", [(124, 131)]),
    "cep_runtime": ("backend/runtime.py", [(134, 144)]),
    "servico": ("backend/application/coordinator.py", [(270, 287), (289, 299), (691, 698)]),
    "request_command": ("backend/application/coordinator.py", [(758, 788)]),
    "sw_request": ("backend/domain/switching.py", [(234, 250), (267, 271)]),
    "sw_reconcile": ("backend/domain/switching.py", [(197, 226)]),
    "sw_tick": ("backend/domain/switching.py", [(328, 357)]),
    "qualidade_mu": ("backend/domain/measurements.py", [(220, 228)]),
    "m4_apply": ("backend/domain/m4_report.py", [(50, 79)]),
    "m4_projecao": ("backend/application/coordinator.py", [(709, 743)]),
    "ack_ui": ("frontend/src/connection.js", [(19, 25)]),
    "ack_raf": ("frontend/src/App.jsx", [(47, 52)]),
    "rev_lat": ("backend/application/coordinator.py", [(1018, 1024)]),
    "client_ack": ("backend/application/coordinator.py", [(1119, 1136)]),
    "m2_perfil": ("config/profiles/m2_uri_v0_2.json", [(15, 23)]),
    "m2_apply": ("backend/domain/supervision.py", [(95, 122)]),
    "m4_changes": ("backend/domain/m4_report.py", [(81, 116)]),
    "m6_sim": ("simulators/m6_chaves.py", [(1, 22)]),
    "relogio": ("backend/application/coordinator.py", [(257, 258)]),
    "dispatch_runtime": ("backend/runtime.py", [(237, 252)]),
}

LEXER = {".py": "python", ".js": "javascript", ".jsx": "javascript", ".json": "json", ".sh": "bash"}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fmt0 = LatexFormatter(style="friendly", commandprefix="PY")
    (OUT / "estilo.tex").write_text(fmt0.get_style_defs(), encoding="utf-8")
    index = []
    for name, (rel, ranges) in TRECHOS.items():
        path = ROOT / rel
        lines = path.read_text(encoding="utf-8").splitlines()
        lexer = get_lexer_by_name(LEXER[path.suffix])
        blocks = []
        for first, last in ranges:
            code = "\n".join(lines[first - 1:last]) + "\n"
            fmt = LatexFormatter(style="friendly", commandprefix="PY", linenos=True, linenostart=first)
            blocks.append(highlight(code, lexer, fmt))
        (OUT / f"{name}.tex").write_text("\\trechogap\n".join(blocks), encoding="utf-8")
        spans = ", ".join(f"{a}--{b}" for a, b in ranges)
        index.append(f"\\expandafter\\def\\csname trecho@{name}\\endcsname{{{rel.replace('_', chr(92) + '_')}}}"
                     f"\\expandafter\\def\\csname linhas@{name}\\endcsname{{{spans}}}")
    (OUT / "indice.tex").write_text("\n".join(index) + "\n", encoding="utf-8")
    print(f"{len(TRECHOS)} trechos em {OUT}")


if __name__ == "__main__":
    main()
