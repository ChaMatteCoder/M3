# Recursos de comunicação do M3 (tabela IPSO/URI)

A disciplina adota um padrão de objetos e recursos identificados por URI (`objeto/recurso`). Esta tabela reúne tudo o que o
M3 envia e recebe, com o código URI quando já existe acordo, e marca o que ainda precisa de código combinado com o grupo.
A porta é a padrão de [`config/network.local.json`](../config/network.local.json) e pode ser configurada.

| Objeto / recurso | Nome no JSON | Sentido | Porta | Situação | Onde está especificado |
|---|---|---|---|---|---|
| 100/11 | `URI: "100/11"` | M3 → M2 (pedido) e M2 → M3 (reconhecimento) | 53002 / 53003 | combinado com o M2; faixas e codificação de curva em aberto | [INTEGRACAO_M2.md](INTEGRACAO_M2.md) |
| 200/3 | `URI: "200/3"` | M2 → M3 | 53003 | campos combinados; valores de `tipoEvento` em aberto | [INTEGRACAO_M2.md](INTEGRACAO_M2.md) |
| 200/4 | `URI: "200/4"` | M2 → M3 | 53003 | combinado | [INTEGRACAO_M2.md](INTEGRACAO_M2.md) |
| 103/2 | `tipo: "CMD_CHAVE"` | M3 → M6 | 5006 | formato TR-06 | [INTEGRACAO_M6_TR06.md](INTEGRACAO_M6_TR06.md) |
| 103/1 | `tipo: "EST_CHAVE"` | M6 → M3 | 5002 (broadcast) | formato TR-06 | [INTEGRACAO_M6_TR06.md](INTEGRACAO_M6_TR06.md) |
| 101/1 | `tipo: "TRIP"` | M2 → M6 | 5006 | o M3 não consome; usado só no simulador M2 | TR-06 |
| — | `ALARME_CEP`, `ATUALIZACAO_CEP`, `FIM_ALARME_CEP`, `INICIO_SESSAO_CEP`, `SESSAO_CEP` | M5 → M3 | 53005 (broadcast) | perfil CEP 0.5 combinado com o M5; sem código URI | [INTEGRACAO_M5_CEP_v0_5.md](INTEGRACAO_M5_CEP_v0_5.md) |
| — | JSON achatado `rms_fase_a/b/c` | M1 → M3 | 53001 ou 53003 | perfil do M1 (Heitor); sem código URI | `config/profiles/m1_heitor_rms_v0_1.json` |
| — | `type: "measurement"` | M1 → M3 | 53003 | contrato canônico SCTR-JSON 1.0 | `memorial/contratos/Contrato_SCTR_JSON_v1_0.md` |
| — | `type: "protection"` | M2 → M3 | 53003 | contrato canônico | idem |
| — | `type: "geographic_event"` | M5 → M3 | 53003 | contrato canônico (até 16 ativos) | idem |
| — | `type: "command"`, `"command_ack"`, `"switch_state"` | M3 ↔ M6 | 53006 / 53003 | contrato canônico (M6 simulado) | idem |
| — | `type: "supervisor_state"` | M3 → M4 | 53004 | contrato canônico; **código URI a combinar com o M4** | idem |

## Observações

- O mesmo dado pode chegar por dois formatos, por exemplo uma medição pelo perfil do M1 ou pelo contrato canônico. O M3
  converte os dois para o mesmo modelo interno, e a escolha do formato é feita pela porta ou por um campo discriminador
  declarado (`protocol`, `URI` ou `tipo`). O M3 nunca tenta adivinhar o formato.
- O memorial do M3 trata JSON como formato comum e documenta perfis por módulo. Os códigos 99/1 e 99/2 citados pelo M2
  como formato esperado do M1 não aparecem no JSON do Heitor, e essa diferença está registrada no memorial (IC-01).
- Para fechar a tabela falta combinar: o código do `supervisor_state` com o M4, os valores de `tipoEvento` do 200/3 com o
  M2 e o formato final do M6 da bancada (TR-06 ou contrato canônico).
