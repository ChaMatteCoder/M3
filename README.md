# M3 · Supervisório — Sistemas Computacionais em Tempo Real (UFU)

Módulo 3 do "Sistema de monitoramento de plantas elétricas" (proposta de trabalho do
Prof. Alan Petrônio Pinheiro). Implementa o projeto do memorial **MEM-M3-001 rev. 2.0**
([PDF](docs/memorial/Memorial_Engenharia_Modulo3_v2_0.pdf)), que é a fonte de requisitos,
arquitetura e contratos deste repositório. Fontes consultadas: [docs/REFERENCIAS.md](docs/REFERENCIAS.md).

## O que esta base já faz

Caminho completo de corrente RMS (primeiro marco do cronograma do memorial):

`MU (UDP, SCTR-JSON 1.0) → validação estrita → estado único → WebSocket → gráfico por MU`

- Inventário e um gráfico por MU, com descoberta automática pela primeira mensagem válida
  (M3-RF-01 a 04); MU fora do catálogo aparece com "vínculo pendente".
- Mensagens inválidas são rejeitadas com código de diagnóstico, sem afetar as válidas (M3-RQ-01).
- Filas, histórico e clientes com limites explícitos (M3-RQ-03); dado antigo marcado como
  desatualizado por texto e símbolo, não só cor (M3-RQ-04).

## O que ainda não existe

| Item do escopo | Situação |
|---|---|
| Unifilar com últimos valores (ESC-03) | não implementado |
| Estado das chaves M6 (ESC-04) e comandos (ESC-05) | não implementado; `switch_state`/`command_ack` são validados e apenas contados |
| Mapa de eventos M5 / perfil CEP 0.4 (ESC-06) | não implementado |
| Perfis externos M1 (Heitor) e M2, saída para M4, parametrização 100/11 | não implementado; só o contrato canônico é aceito |
| Projeção por janelas para a cadência urgente de 1 ms | não implementada (há apenas um teto de pontos por série) |
| Medição de latência p95 (VQ-02) e ensaios de carga | não realizados |

Nenhum resultado aqui é ensaio físico: os dados vêm de simulador.

## Como executar (Windows)

Requisitos: Python ≥ 3.12 e Node.js ≥ 20. Versões usadas no primeiro build: Python 3.14.7, Node 24.21.0.

```bash
python -m venv .venv
```

```bash
.venv\Scripts\python -m pip install -r requirements.lock.txt
```

```bash
npm --prefix frontend ci
```

```bash
npm --prefix frontend run build
```

Iniciar o supervisório (HTTP em `127.0.0.1:8000`, UDP em `127.0.0.1:53003`) e abrir http://127.0.0.1:8000:

```bash
.venv\Scripts\python -m backend
```

Em outro terminal, simular 3 MUs (10, 20 e 30 A, como no caso VD-01):

```bash
.venv\Scripts\python -m simulators.m1_mu --mus 3 --rate 10
```

Para ver a descoberta de uma MU nova sem reiniciar (VD-02):

```bash
.venv\Scripts\python -m simulators.m1_mu --mus 1 --prefix g2-mu- --start-index 99 --no-clock
```

Testes e validação estática dos contratos:

```bash
.venv\Scripts\python -m pytest
```

```bash
.venv\Scripts\python contratos/tools/validar_contratos.py
```

Desenvolvimento da UI com recarga: `npm --prefix frontend run dev` (porta 5173, com proxy para o backend).

## Organização (seção "Organização do código" do memorial)

| Pasta | Conteúdo |
|---|---|
| `backend/domain` | modelo interno e estado (inventário, séries RMS, retenção) — sem I/O |
| `backend/application` | coordenador: único dono das mutações, filas limitadas, lotes para a UI |
| `backend/adapters` | UDP, contrato SCTR-JSON (schema + checagens), API HTTP/WebSocket |
| `frontend` | React + ECharts; aplica snapshot e deltas, pede ressincronização em lacunas |
| `config` | rotas/limites (`network.local.json`) e catálogo de vínculos (`catalog.demo.json`) usados na execução |
| `contratos` | cópia fiel dos contratos do memorial: schema, exemplos, perfis e validador |
| `simulators` | fontes determinísticas dos papéis externos (por ora, M1) |
| `tests` | verificação por requisito (contrato, domínio, caminho UDP→UI) |
| `docs` | memorial (PDF e LaTeX) e referências |

Decisões que vêm do memorial: um único worker (ADR-02), JSON canônico + perfis (ADR-03),
UDP configurável (ADR-04), retenção só em memória com limites (ADR-08). Os limites em
`config/network.local.json` são hipóteses de dimensionamento a qualificar em ensaio.

## Entregáveis da disciplina

Código em repositório Git, relatório técnico em PDF (requisitos com foco em STR, diagramas,
algoritmos; modelo de sala ou IEEE 830) e apresentação de 10 a 20 min com demonstração.
Avaliação: protótipo 70 %, projeto 30 %.
