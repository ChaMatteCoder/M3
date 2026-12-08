#!/usr/bin/env bash
# Demonstração do M3 com os papéis externos SIMULADOS (cada um em processo separado).
#   bash scripts/demo.sh                 tudo no mesmo PC (config/network.local.json) e abre o navegador
#   bash scripts/demo.sh --rede          rede do grupo (config/network.rede.json): M1, M2, M4 e M5 reais; só o M6 simulado
#   bash scripts/demo.sh --rede --broadcast 192.168.0.255   mesma rede do grupo em outra sub-rede (ex.: switch por cabo)
#   bash scripts/demo.sh --sem-cep       sem o gerador CEP do M5
#   bash scripts/demo.sh --sem-m1        sem o M1 simulado (medições vindas do M1 real)
#   bash scripts/demo.sh --sem-m2        sem o M2 simulado (proteção e 100/11 com o M2 real)
#   bash scripts/demo.sh --sem-m4        sem o M4 simulado (estado vai ao M4 real)
#   bash scripts/demo.sh --m6-tr06       chave Q1 num atuador no formato TR-06
#   bash scripts/demo.sh --sem-navegador --mus 3 --hz 20
#   bash scripts/parar.sh                encerra tudo
# Portas (tabela do grupo, porta de quem recebe): M1 5000, M2 5002, M3 5003 (inclusive CEP), M4 5004, M6 5006.
# Logs de cada processo: evidencias/demo/*.log
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

config=config/network.local.json
rede=0; broadcast=""; sem_cep=0; sem_m1=0; sem_m2=0; sem_m4=0; sem_navegador=0; tr06=0; mus=3; hz=20
while [ $# -gt 0 ]; do
    case "$1" in
        --rede) rede=1; config=config/network.rede.json; sem_cep=1; sem_m1=1; sem_m2=1; sem_m4=1 ;;
        --broadcast) broadcast="$2"; shift ;;
        --sem-cep) sem_cep=1 ;;
        --sem-m1) sem_m1=1 ;;
        --sem-m2) sem_m2=1 ;;
        --sem-m4) sem_m4=1 ;;
        --sem-navegador) sem_navegador=1 ;;
        --m6-tr06) tr06=1 ;;
        --mus) mus="$2"; shift ;;
        --hz) hz="$2"; shift ;;
        -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
        *) echo "opção desconhecida: $1" >&2; exit 2 ;;
    esac
    shift
done

py=.venv/bin/python
[ -x "$py" ] || py=.venv/Scripts/python.exe
[ -x "$py" ] || { echo "Ambiente não preparado: execute bash scripts/instalar.sh" >&2; exit 1; }
[ -f frontend/dist/index.html ] || echo "!! Interface não compilada: execute bash scripts/instalar.sh" >&2

if [ -n "$broadcast" ]; then   # mesma configuração da rede do grupo, trocando só o endereço de broadcast
    [ "$rede" = 1 ] || { echo "--broadcast vale só com --rede" >&2; exit 2; }
    "$py" - "$broadcast" <<'PY' || exit 2
import ipaddress, json, sys
from pathlib import Path
try:
    novo = str(ipaddress.IPv4Address(sys.argv[1]))
except ValueError:
    sys.exit(f"broadcast inválido: {sys.argv[1]}")
cfg = json.loads(Path("config/network.rede.json").read_text(encoding="utf-8"))
antigo = cfg["rede"]["broadcast"]
for rota in cfg["routes"].values():
    if rota["host"] == antigo:
        rota["host"] = novo
cfg["rede"].update(broadcast=novo, sub_rede="", nota=f"Gerada por demo.sh --broadcast a partir de network.rede.json ({antigo} -> {novo}); não editar.")
Path("config/network.rede.gerada.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
PY
    config=config/network.rede.gerada.json
fi

logs="$root/evidencias/demo"
mkdir -p "$logs"
if [ -s "$logs/pids.txt" ]; then
    echo "== Encerrando a demonstração anterior"
    bash "$root/scripts/parar.sh"
fi
export PYTHONIOENCODING=utf-8 PYTHONUTF8=1
: > "$logs/pids.txt"

start_role() {   # nome, argumentos...
    local name="$1"; shift
    nohup "$py" "$@" >"$logs/$name.log" 2>"$logs/$name.err.log" </dev/null &
    echo "$!" >> "$logs/pids.txt"
    printf '  %-8s pid %s\n' "$name" "$!"
}

health() {
    "$py" - <<'EOF' 2>/dev/null
import sys, urllib.request
try:
    urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=2)
except Exception:
    sys.exit(1)
EOF
}

echo "== Supervisório M3 (backend + interface) com $config"
backend_args=(-m backend --config "$config")
[ "$tr06" = 1 ] && backend_args+=(--m6-tr06 g1-q-001=CH-01)
start_role backend "${backend_args[@]}"
ok=0
for _ in $(seq 1 40); do
    sleep 0.25
    if health; then ok=1; break; fi
done
[ "$ok" = 1 ] || echo "!! Backend não respondeu; veja $logs/backend.err.log" >&2

echo "== Papéis externos simulados"
m6_args=(-m simulators.m6_chaves --config "$config")
[ "$rede" = 1 ] && m6_args+=(--escutar 0.0.0.0)          # 200/1 do M2 real chega pela rede na 5006
m2_args=(-m simulators.m2_protecao --config "$config")
m1_args=(-m simulators.m1_mu --config "$config" --mus "$mus" --hz "$hz" --seguir-chaves 53016 --silencioso)
if [ "$tr06" = 1 ]; then
    m6_args+=(--excluir g1-q-001)
    m2_args+=(--tr06-mu g1-mu-001=MU-01)
    m1_args+=(--seguir-tr06 53026:g1-q-001)
    start_role m6tr06 -m simulators.m6_tr06 --config "$config" --id-chave CH-01 --id-mu MU-01 --broadcast
fi
start_role m6 "${m6_args[@]}"
[ "$sem_m4" = 1 ] || start_role m4 -m simulators.m4_consumidor --config "$config" --log "$logs/m4_recebido.jsonl"
[ "$sem_m2" = 1 ] || start_role m2 "${m2_args[@]}"
sleep 0.5
[ "$sem_m1" = 1 ] || start_role m1 "${m1_args[@]}"
[ "$sem_cep" = 1 ] || start_role m5 -m simulators.m5_cep --config "$config"

echo
echo "Interface: http://127.0.0.1:8000/   (encerrar: bash scripts/parar.sh)"
if [ "$rede" = 1 ]; then
    echo "Rede do grupo: M3 escuta 0.0.0.0:5000 (M1) e 0.0.0.0:5003 (M2, M5/CEP, M6, respostas 100/11, relatório do M4);"
    echo "escuta tolerante também na 5001, 5002, 5004 e 5005, para quem publicar na própria porta (veja o Diagnóstico);"
    echo "envia 100/11 ao M2 e o estado ao M4 em broadcast ${broadcast:-10.132.160.255} (5002 e 5004); M6 simulado em 0.0.0.0:5006."
else
    echo "Sugestões: abrir/fechar chaves no unifilar; em Proteção, pickup_F51 = 25 A na g1-mu-003 -> TRIP 51 em ~1,5 s -> M6 abre Q3; FECHAR fica recusado até o FIM_EVENTO."
fi
[ "$tr06" = 1 ] && echo "TR-06: Q1 é o atuador TR-06. pickup_F51 = 5 A na g1-mu-001 -> TRIP -> Q1 aberta e BLOQUEADA; corrente cai a 0 -> TRIP FIM libera."
if [ "$sem_navegador" = 0 ]; then
    if command -v xdg-open >/dev/null 2>&1; then
        xdg-open http://127.0.0.1:8000/ >/dev/null 2>&1 &
    elif command -v cmd.exe >/dev/null 2>&1; then
        cmd.exe /c start http://127.0.0.1:8000/ >/dev/null 2>&1
    fi
fi
exit 0
