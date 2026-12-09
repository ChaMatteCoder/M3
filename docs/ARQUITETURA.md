# Arquitetura do M3

A especificação completa está no memorial MEM-M3-001 rev. 2.0 ([PDF](memorial/Memorial_Engenharia_Modulo3_v2_0.pdf)) e
nas seções 4 a 6 do relatório técnico RT-M3-001 ([PDF](../relatorio/RT-M3-001_Relatorio_Tecnico_M3.pdf)). Esta página
resume a organização do código.

## Fluxo de dados

```
UDP 5003 (M2, M4, M6, CEP do M5) ─┬─ demais mensagens ───────────────────────────────┐
                                  └─ *_CEP → processo dedicado (parse e montagem) ─────┤
UDP 5000 (M1, broadcast) ──────────────────────────────────────────────────────────────┤
                                                                                       ▼
                      perfis e validação → filas por prioridade → coordenador (único dono do estado)
                                                                     │
                     saída UDP: M6 5006, M4 5004, M2 5002  ◄─────────┤
                     HTTP/WebSocket 127.0.0.1:8000 → interface React ◄┘
```

## Camadas

| Pasta | Responsabilidade |
|---|---|
| `backend/adapters/` | Tudo o que conhece formato externo: UDP, parser JSON estrito, envelope SCTR-JSON 1.0, perfis do M1, do M2, do M4 e do TR-06, montagem CEP, API HTTP/WebSocket. Não altera estado. |
| `backend/application/` | O coordenador: admissão nas filas, prazos, comandos, projeção ao M4, revisões para a tela e latência. |
| `backend/domain/` | Regras sem rede nem JSON: séries RMS e qualidade da MU, catálogo, chaves e ciclo do comando, proteção e 100/11, relatório do M4, ciclo dos alarmes CEP. |
| `frontend/src/` | Interface React. Aplica snapshot e deltas por número de revisão e confirma cada revisão depois de pintada (ACK). |
| `simulators/` | M1, M2, M4, M5 e M6 em processos separados, para ensaio sem os módulos reais. O M6 tem falhas injetáveis. |

## Execução

Um processo principal com um único laço `asyncio` e um processo separado para o CEP.

| Componente | Tipo | Função | Código |
|---|---|---|---|
| recepção UDP | callbacks do laço | `datagram_received` chama o tratador da porta, que só separa e conta | `backend/adapters/udp.py` |
| `m3-processador` | tarefa asyncio | drena as filas em lotes de até 256 itens, por prioridade | `backend/runtime.py` |
| `m3-temporizadores` | tarefa asyncio | `tick()` a cada 50 ms: prazos de comando e de 100/11, qualidade, recuperação, resumo ao M4 | `backend/runtime.py`, `coordinator.py` |
| `m3-lotes-ui` | tarefa asyncio | fecha uma revisão a cada 200 ms e envia o delta aos clientes | `backend/runtime.py` |
| `m3-adaptador-cep` | processo | recebe só os datagramas CEP, monta as mensagens e devolve versões completas ou parciais | `backend/adapters/cep_ingress.py` |
| `m3-leitor-cep` | thread | lê o pipe do processo CEP e agenda a entrega no laço | `backend/runtime.py` |

Prioridade das filas: controle (comandos, 100/11) antes de eventos (M2, M4), eventos antes do CEP, CEP antes da telemetria
(medições RMS). Cada fila tem capacidade fixa e política própria quando enche; todo descarte é contado.

## Decisões de arquitetura

| ADR | Decisão | Motivo |
|---|---|---|
| 01 | Backend local, interface no navegador | três vistas ricas (gráficos, unifilar, mapa) sem motor web embutido |
| 02 | Um único worker | estado e conexões coerentes em memória, sem travas |
| 03 | JSON canônico e perfis por emissor | cada colega escolheu os próprios campos; os perfis isolam o domínio dessas diferenças |
| 04 | UDP configurável | compatível com o broadcast do grupo; perda e reordenação tratadas por sequência e deduplicação |
| 05 | Comandos absolutos com correlação | "abrir" e "fechar", nunca "inverter"; cada comando é seguido até o estado observado |
| 06 | Catálogo versionado separado das mensagens | a medição traz só o ID da MU; MU nova é descoberta mesmo sem vínculo |
| 07 | Mapa e interface locais | a demonstração não depende de internet |
| 08 | Retenção em memória com limites | histórico e séries com teto fixo; evidências vão para arquivo |
| 09 | CEP em processo dedicado (ativada em 17/11) | num processo único, 100 alarmes simultâneos perdiam cerca de 30 % dos datagramas por falta de CPU |

## Decisões tomadas durante a implementação

- **Perfil CEP 0.5 (02/12/2026, combinado com o M5).** Até 20.000 casas por alarme; montagem encerrada por inatividade
  (1 s sem parte nova, no máximo 5 s); versões incompletas aplicadas como parciais, sem remover casas. Registro em
  [INTEGRACAO_M5_CEP_v0_5.md](INTEGRACAO_M5_CEP_v0_5.md).
- **Ordem de aplicação do CEP igual à ordem de admissão.** Um manifesto que chegava depois de um alarme completo era
  aplicado antes dele, e o alarme ficava sem geometria até a sincronização seguinte. O defeito apareceu no ensaio em rede
  e hoje é coberto por teste.
- **Latência por cliente** conta só as revisões publicadas depois da conexão. O snapshot inicial mediria o tempo de abrir
  a aba, e não o caminho de atualização.
- **Perfil do M2 v0.2 (05/12/2026).** O 100/11 volta como o mesmo objeto com `reconhecimento: true`; faixas de pickup e
  dial validadas antes do envio, com a regra `pickup_F50 > pickup_F51`; `INICIO_CURTO_50/51` ligam o TRIP e
  `FIM_EVENTO` desliga; com TRIP ligado, o M3 recusa FECHAR. Detalhes em [INTEGRACAO_M2.md](INTEGRACAO_M2.md).
- **Base cartográfica:** contorno municipal de Uberlândia pela API de malhas do IBGE, salvo em `config/geo/` com SHA-256 e
  proveniência. Ruas do OpenStreetMap são uma camada opcional, desligada por padrão.

## O coordenador

`backend/application/coordinator.py` tem cerca de 1.200 linhas. O tamanho vem da decisão de ter um único dono do estado
(ADR-02): tudo o que altera MUs, chaves, comandos, alarmes e contadores passa por ele, dentro do laço `asyncio`, e por isso
não há travas no código. As regras de cada assunto ficam em `backend/domain/`; o coordenador decide a ordem e o momento
de aplicá-las. O arquivo está dividido por seções:

| Linhas (aprox.) | Seção |
|---|---|
| 44–99 | diário e estatística de latência |
| 256–350 | estado do serviço, rejeições e admissão nas filas |
| 351–550 | entradas por porta e perfil, CEP |
| 551–707 | processamento por prioridade e temporizadores |
| 708–756 | saída ao M4 |
| 757–916 | solicitações da interface (comandos, origem do M6, 100/11) |
| 917–1090 | projeção para a interface: snapshot e deltas |
| 1091–1183 | clientes WebSocket, ACK e diagnóstico |

Separar essas seções em módulos (entradas, comandos, projeção) sem quebrar o dono único é um trabalho futuro registrado
no relatório técnico.
