#!/usr/bin/env bash
# Executa a campanha automatizada (domínio, API, rede entre processos) e grava o relatório em evidencias/.
set -uo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
py=.venv/bin/python
[ -x "$py" ] || py=.venv/Scripts/python.exe
export PYTHONIOENCODING=utf-8
stamp="$(date +%Y%m%d-%H%M%S)"
mkdir -p evidencias
"$py" -m pytest tests -v -W ignore::DeprecationWarning --junitxml "evidencias/testes-$stamp.xml" "$@"
code=$?
"$py" scripts/relatorio_testes.py "evidencias/testes-$stamp.xml" "evidencias/relatorio-testes-$stamp.md"
exit $code
