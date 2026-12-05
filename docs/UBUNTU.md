# M3 no Ubuntu

O backend e os simuladores são Python puro e rodam no Linux sem mudança. A interface já vem compilada em `frontend/dist`,
então o Node não é necessário. Os scripts `.sh` fazem no Linux o mesmo que os `.ps1` fazem no Windows.

| Windows | Ubuntu |
|---|---|
| `scripts\instalar.ps1` | `bash scripts/instalar.sh` |
| `scripts\demo.ps1 [-SemCep] [-M6TR06] [-SemNavegador]` | `bash scripts/demo.sh [--sem-cep] [--m6-tr06] [--sem-navegador]` |
| `scripts\parar.ps1` | `bash scripts/parar.sh` |
| `scripts\testes.ps1` | `bash scripts/testes.sh` |
| `.venv\Scripts\python.exe -m backend` | `.venv/bin/python -m backend` |

## 1. Pacotes

```bash
sudo apt update && sudo apt install -y git python3 python3-venv python3-pip gh
```

O repositório é privado. Na primeira vez, entre na conta do GitHub com `gh auth login` (opção HTTPS) para o `git` conseguir
baixar.

## 2. Baixar ou atualizar, dentro da pasta da disciplina

O bloco abaixo procura a pasta `Sistemas Computacionais em Tempo Real` dentro da pasta pessoal (ou cria
`~/Projetos/Sistemas Computacionais em Tempo Real`). Se já existir um clone do M3 em outro lugar, ele faz o `pull` nesse clone
e cria o atalho `M3` dentro da pasta da disciplina. Se não existir, clona lá dentro.

```bash
PASTA="$(find "$HOME" -maxdepth 4 -type d -iname 'Sistemas Computacionais em Tempo Real' -print -quit 2>/dev/null)"
[ -n "$PASTA" ] || PASTA="$HOME/Projetos/Sistemas Computacionais em Tempo Real"
mkdir -p "$PASTA"
REPO="$(find "$HOME" -maxdepth 5 -type d -name .git -not -path '*/node_modules/*' 2>/dev/null | while read -r g; do
  d="${g%/.git}"; git -C "$d" remote get-url origin 2>/dev/null | grep -q 'ChaMatteCoder/M3' && { echo "$d"; break; }; done)"
if [ -n "$REPO" ]; then
  git -C "$REPO" pull --ff-only
  [ "$(realpath "$REPO")" = "$(realpath -m "$PASTA/M3")" ] || ln -sfn "$REPO" "$PASTA/M3"
else
  git clone https://github.com/ChaMatteCoder/M3.git "$PASTA/M3"
fi
cd "$PASTA/M3" && bash scripts/instalar.sh
```

Se o `pull` reclamar de alterações locais, veja com `git -C "$REPO" status` o que mudou nessa máquina antes de descartar.

## 3. Rodar

```bash
cd ~/"Projetos/Sistemas Computacionais em Tempo Real/M3"   # ou o caminho que o bloco acima mostrou
bash scripts/demo.sh
```

A interface abre em <http://127.0.0.1:8000/>. Para encerrar: `bash scripts/parar.sh`. Os logs ficam em `evidencias/demo/`.

## 4. Na rede do grupo

- O M3 escuta em `0.0.0.0` (todas as placas de rede). Descubra o IP da máquina com `hostname -I` e passe aos colegas.
- O firewall do Ubuntu (`ufw`) vem desligado. Se estiver ligado, libere as portas UDP de entrada:
  `sudo ufw allow 53001,53003,53005,53006,5002/udp`.
- O endereço do M2 vai em `routes.m2_local` de `config/network.local.json`. Com mais de uma placa de rede, prefira broadcast
  dirigido (ex.: `192.168.1.255`) a `255.255.255.255`.
- Se outro módulo rodar no mesmo computador e precisar da mesma porta, ligue `udp_shared_ports: true`.
- A interface web continua só local (127.0.0.1), como pede o memorial.
