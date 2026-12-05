#!/usr/bin/env bash
# Encerra os processos iniciados por scripts/demo.sh.
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
file="$root/evidencias/demo/pids.txt"
if [ ! -s "$file" ]; then
    echo "Nenhum registro de demonstração em execução."
    exit 0
fi
while read -r pid; do
    [ -n "$pid" ] || continue
    if kill "$pid" 2>/dev/null; then echo "encerrado pid $pid"; fi
done < "$file"
sleep 1
while read -r pid; do                       # quem não saiu com SIGTERM sai com SIGKILL
    [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null
done < "$file"
rm -f "$file"
exit 0
