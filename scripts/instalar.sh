#!/usr/bin/env bash
# Prepara o M3 no Linux (Ubuntu): ambiente virtual Python e dependências fixadas.
# A interface já vem compilada em frontend/dist; o Node só é usado se ela estiver faltando.
# Uso:  bash scripts/instalar.sh
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

py=""
for cand in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
        py="$cand"; break
    fi
done
if [ -z "$py" ]; then
    echo "Python 3.10 ou mais novo não encontrado. Instale com: sudo apt install -y python3 python3-venv" >&2
    exit 1
fi
echo "== Python: $($py --version) ($(command -v "$py"))"

if [ ! -x .venv/bin/python ] && [ ! -x .venv/Scripts/python.exe ]; then
    echo "== Criando ambiente virtual .venv"
    if ! "$py" -m venv .venv; then
        rm -rf .venv
        ver="$("$py" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
        echo "Falta o módulo venv. Instale com: sudo apt install -y python${ver}-venv  (ou python3-venv)" >&2
        exit 1
    fi
fi
vpy=.venv/bin/python
[ -x "$vpy" ] || vpy=.venv/Scripts/python.exe

echo "== Instalando dependências Python (versões do requirements.lock.txt)"
"$vpy" -m pip install --disable-pip-version-check -q --upgrade pip
if ! "$vpy" -m pip install --disable-pip-version-check -q -r requirements.lock.txt; then
    echo "!! Alguma versão fixada não existe para este Python; instalando pelas faixas de requirements.txt"
    "$vpy" -m pip install --disable-pip-version-check -q -r requirements.txt -r requirements-dev.txt
fi

if [ ! -f frontend/dist/index.html ]; then
    if command -v npm >/dev/null 2>&1; then
        echo "== Compilando a interface"
        (cd frontend && npm install --no-audit --no-fund && npm run build)
    else
        echo "!! frontend/dist ausente e Node não instalado: sudo apt install -y nodejs npm, depois rode de novo" >&2
    fi
fi

echo
echo "Pronto. Demonstração:  bash scripts/demo.sh      (encerrar: bash scripts/parar.sh)"
