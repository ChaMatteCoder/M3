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

- Suba com `bash scripts/demo.sh --rede`: usa `config/network.rede.json`, com M1, M2, M4 e M5 reais e só o M6 simulado.
- Em outra sub-rede (ex.: switch por cabo, 192.168.0.x), acrescente o broadcast dela:
  `bash scripts/demo.sh --rede --broadcast 192.168.0.255`. O script gera `config/network.rede.gerada.json` (fora do git).
- Portas (tabela do grupo, porta de quem recebe): o M3 escuta `0.0.0.0:5000` (M1) e `0.0.0.0:5003` (M2, CEP do M5, M6,
  respostas do 100/11); o M6 simulado escuta `0.0.0.0:5006`. Descubra o IP da máquina com `hostname -I`.
- O firewall do Ubuntu (`ufw`) vem desligado. Se estiver ligado, libere as portas UDP de entrada:
  `sudo ufw allow 5000:5006/udp` (5000 e 5003 pela tabela; 5001, 5002, 5004 e 5005 pela escuta tolerante; 5006 do M6 simulado).
- As saídas para o M2 (5002) e o M4 (5004) vão em broadcast da sub-rede (`10.132.160.255` na ZeroTier do grupo). Com outra
  sub-rede, troque o `host` dessas rotas em `config/network.rede.json`; prefira broadcast dirigido a `255.255.255.255`.
- Portas compartilhadas já vêm ligadas (`udp_shared_ports: true`) para outro módulo no mesmo computador ouvir a 5000.
- A interface web continua só local (127.0.0.1), como pede o memorial.
