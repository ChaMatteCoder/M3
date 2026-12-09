# M3 no Ubuntu

O backend e os simuladores são Python puro e rodam no Linux sem mudança. A interface já vem compilada em `frontend/dist`,
então o Node.js não é necessário. Os scripts `.sh` fazem no Linux o mesmo que os `.ps1` fazem no Windows.

| Windows | Ubuntu |
|---|---|
| `scripts\instalar.ps1` | `bash scripts/instalar.sh` |
| `scripts\demo.ps1 [-SemCep] [-M6TR06] [-SemNavegador]` | `bash scripts/demo.sh [--sem-cep] [--m6-tr06] [--sem-navegador]` |
| `scripts\parar.ps1` | `bash scripts/parar.sh` |
| `scripts\testes.ps1` | `bash scripts/testes.sh` |
| `.venv\Scripts\python.exe -m backend` | `.venv/bin/python -m backend` |

## 1. Pacotes

```bash
sudo apt update && sudo apt install -y git python3 python3-venv python3-pip
```

## 2. Baixar e instalar

```bash
git clone https://github.com/ChaMatteCoder/M3.git
cd M3
bash scripts/instalar.sh
```

O `instalar.sh` cria o ambiente virtual em `.venv/` e instala as versões fixadas em `requirements.lock.txt`. Para atualizar
um clone existente: `git pull --ff-only`.

## 3. Rodar

```bash
bash scripts/demo.sh
```

A interface abre em <http://127.0.0.1:8000/>. Para encerrar: `bash scripts/parar.sh`. Os registros dos simuladores ficam
em `evidencias/demo/`.

## 4. Na rede do grupo

```bash
bash scripts/demo.sh --rede                              # ZeroTier do grupo (10.132.160.0/24)
bash scripts/demo.sh --rede --broadcast 192.168.0.255    # switch do grupo ou outra sub-rede
```

Com `--rede`, M1, M2, M4 e M5 são os módulos reais e só o M6 é simulado. Para descobrir o IP e o broadcast da placa:
`ip -4 addr`. Portas, escuta tolerante e firewall: [REDE_DO_GRUPO.md](REDE_DO_GRUPO.md).
