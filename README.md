# M3 — Supervisório

Módulo 3 do sistema distribuído de proteção, supervisão e análise de eventos da disciplina Sistemas Computacionais em
Tempo Real (FEELT/UFU, 2026/2, Prof. Alan Petrônio Pinheiro).

Autor: Matheus da Silva Fernandes. Grupo: Heitor (M1, merging unit), Thiago (M2, proteção), Anderson (M4, filtragem de
eventos) e Gabriel (M5, CEP geográfico).

O M3 é o supervisório do sistema. Recebe por UDP as correntes RMS das MUs (M1), os avisos e alarmes de proteção (M2), o
relatório de eventos (M4), os alarmes georreferenciados (M5) e o estado das chaves (M6). Apresenta tudo numa interface
web: gráfico por MU, unifilar com comandos, proteção e parâmetros, eventos do M4 e mapa de alarmes. Devolve três saídas:
comandos de chave ao M6, ajustes de proteção (100/11) ao M2 e o estado consolidado ao M4.

## Documentos

| Documento | Conteúdo |
|---|---|
| [Relatório técnico RT-M3-001](relatorio/RT-M3-001_Relatorio_Tecnico_M3.pdf) | planejamento, arquitetura, máquinas de estado, verificação, ensaios e limitações, com os trechos de código comentados |
| [Memorial MEM-M3-001 rev. 2.0](docs/memorial/Memorial_Engenharia_Modulo3_v2_0.pdf) | requisitos, decisões de arquitetura, contratos e plano de verificação, escritos antes do código (fontes em [`memorial/`](memorial/)) |
| [Arquitetura](docs/ARQUITETURA.md) | camadas, processos e tarefas, decisões |
| [Rede do grupo](docs/REDE_DO_GRUPO.md) | tabela de portas, escuta tolerante, configurações |
| [Verificação e ensaios](docs/VERIFICACAO.md) | testes, ensaios de carga e ensaios com os módulos do grupo |
| [Roteiro de demonstração](docs/DEMONSTRACAO.md) | o que mostrar em cada aba, com os simuladores |
| [Interface](docs/INTERFACE.md) | princípios e linguagem visual |
| Integração | [M2](docs/INTEGRACAO_M2.md), [M5 (perfil CEP 0.5)](docs/INTEGRACAO_M5_CEP_v0_5.md), [M6 (TR-06)](docs/INTEGRACAO_M6_TR06.md), [recursos URI](docs/IPSO_URI_M3.md) |
| [Referências](docs/REFERENCIAS.md) | fontes consultadas |

## Situação da versão 0.1.0

| Módulo | Ensaio | Resultado | Evidência |
|---|---|---|---|
| M1 | real, no switch do grupo (07/12 e 08/12) | 3 MUs descobertas sem configuração; 153.774 medições na apresentação | [`apresentacao-20261208.json`](evidencias/apresentacao-20261208.json) |
| M2 | real (07/12 e 08/12) | trips 50 e 51 exibidos; 100/11 reconhecido pelo M2 em 4,3 e 6,3 ms | [`ensaio-switch-20261207.json`](evidencias/ensaio-switch-20261207.json) |
| M4 | real (07/12 e 08/12) | 5.865 relatórios recebidos e 15.089 estados publicados na apresentação | [`apresentacao-20261208.json`](evidencias/apresentacao-20261208.json) |
| M5 | real (07/12 e 08/12) | 15.029 partes CEP, 470 versões, nenhuma expirada na apresentação | [`apresentacao-20261208.json`](evidencias/apresentacao-20261208.json) |
| M6 | simulado no PC do M3 | ciclo de comando completo, com falhas injetáveis | [Verificação, seção 4](docs/VERIFICACAO.md#4-m6-simulado) |

Na apresentação de 08/12, o M3 ficou 86 minutos no ar e recebeu 190.296 datagramas, sem descarte por fila cheia. A
latência entre a recepção e a tela, medida pelo ACK do navegador, teve p95 de 223 ms em 153.774 amostras; a meta do
memorial é 500 ms. A campanha automatizada tem 190 testes, todos aprovados
([relatório](evidencias/relatorio-testes-20261208-193638.md)).

O M6 foi simulado porque o atuador disponível (TR-06, ESP32) usa Wi-Fi, e o switch da apresentação era uma rede cabeada
isolada. Pendências: o ensaio de 30 minutos do VQ-02, um M6 físico e duas correções do lado do M2 e do M4 (NC-02 e NC-03
no documento do grupo). A lista completa está em [Verificação e ensaios](docs/VERIFICACAO.md#5-pendências).

## Como executar

Requisitos: Python 3.10 ou mais novo (ensaiado com 3.12) e um navegador. A interface já vem compilada em
`frontend/dist`; o Node.js só é necessário para recompilá-la.

**Linux**

```bash
git clone https://github.com/ChaMatteCoder/M3.git && cd M3
bash scripts/instalar.sh     # ambiente virtual e dependências fixadas
bash scripts/demo.sh         # backend e simuladores de M1, M2, M4, M5 e M6
bash scripts/parar.sh        # encerra tudo
```

**Windows (PowerShell)**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1
powershell -ExecutionPolicy Bypass -File scripts\demo.ps1
powershell -ExecutionPolicy Bypass -File scripts\parar.ps1
```

A interface abre em <http://127.0.0.1:8000/>. Na rede do grupo, com os módulos reais e só o M6 simulado:
`bash scripts/demo.sh --rede --broadcast 192.168.0.255` (ver [Rede do grupo](docs/REDE_DO_GRUPO.md)). Instalação
detalhada no Ubuntu: [docs/UBUNTU.md](docs/UBUNTU.md).

Testes: `bash scripts/testes.sh` (ou `scripts\testes.ps1`). O relatório sai em `evidencias/relatorio-testes-<data>.md`.

## Organização do repositório

| Pasta | Conteúdo |
|---|---|
| `backend/` | supervisório em Python/asyncio: `adapters/` (UDP, formatos, API), `application/` (coordenador), `domain/` (regras) |
| `frontend/` | interface React, com ECharts e Leaflet |
| `simulators/` | M1, M2, M4, M5 e M6 simulados, cada um em processo próprio |
| `config/` | configurações de rede, catálogo de MUs e chaves, perfis de cada colega, contorno municipal do IBGE |
| `tests/` | testes automatizados (pytest), organizados pelos casos de verificação do memorial |
| `scripts/` | instalação, demonstração, testes e ensaio de carga, para Linux e Windows |
| `evidencias/` | resultados exportados dos testes e dos ensaios ([índice](evidencias/README.md)) |
| `memorial/` | fontes LaTeX do memorial, contratos e JSON Schemas |
| `relatorio/` | fontes LaTeX do relatório técnico |
| `docs/` | documentação de apoio |
