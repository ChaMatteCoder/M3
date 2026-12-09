# Recursos de comunicação do M3 (tabela IPSO/URI)

A disciplina adota um padrão de objetos e recursos identificados por URI (`objeto/recurso`). Esta tabela reúne tudo o que o
M3 envia e recebe, com o código URI quando já existe acordo, e marca o que ainda precisa de código combinado com o grupo.
A porta é a padrão de [`config/network.local.json`](../config/network.local.json) e pode ser configurada.

| Objeto / recurso | Nome no JSON | Sentido | Porta | Situação | Onde está especificado |
|---|---|---|---|---|---|
| 100/11 | `URI: "100/11"` | M3 → M2 (pedido) e M2 → M3 (reconhecimento) | 5002 / 5003 | combinado com o M2 em 05/12/2026 (faixas, regra dos pickups e `tipo_curva` 0 a 3) | [INTEGRACAO_M2.md](INTEGRACAO_M2.md) |
| 200/3 | `URI: "200/3"` | M2 → M3 | 5003 | combinado em 05/12/2026; `INICIO_CURTO_50/51` ligam o TRIP, `FIM_EVENTO` desliga | [INTEGRACAO_M2.md](INTEGRACAO_M2.md) |
| 200/4 | `URI: "200/4"` | M2 → M3 | 5003 | combinado; abre alarme por MU | [INTEGRACAO_M2.md](INTEGRACAO_M2.md) |
| 200/1 | `URI: "200/1"`, `idAtivo: "DJ-xx"`, `comando: 1` | M2 → M6 simulado pelo M3 | 5006 | combinado em 05/12/2026 | [INTEGRACAO_M2.md](INTEGRACAO_M2.md) |
| 200/2 | `URI: "200/2"`, `idAtivo: "DJ-MONTANTE"`, `comando: 1` | M2 → M6 simulado pelo M3 | 5006 | combinado em 05/12/2026 | [INTEGRACAO_M2.md](INTEGRACAO_M2.md) |
| 103/2 | `tipo: "CMD_CHAVE"` | M3 → M6 | 5006 | formato TR-06 | [INTEGRACAO_M6_TR06.md](INTEGRACAO_M6_TR06.md) |
| 103/1 | `tipo: "EST_CHAVE"` | M6 → M3 | 5003 | formato TR-06 | [INTEGRACAO_M6_TR06.md](INTEGRACAO_M6_TR06.md) |
| 101/1 | `tipo: "TRIP"` | M2 → M6 | 5006 | o M3 não consome; usado só no simulador M2 | TR-06 |
| — | `ALARME_CEP`, `ATUALIZACAO_CEP`, `FIM_ALARME_CEP`, `INICIO_SESSAO_CEP`, `SESSAO_CEP` | M5 → M3 | 5003 (broadcast) | perfil CEP 0.5 combinado com o M5; sem código URI | [INTEGRACAO_M5_CEP_v0_5.md](INTEGRACAO_M5_CEP_v0_5.md) |
| 99/1 | `URI: "99/1"`, `idMU`, `seq`, `timestamp`, `rms_fase_a/b/c`, `pickup_ativo` | M1 → M2, M3, M4 (broadcast) | 5000 (também aceito na 5003) | combinado entre M1 e M2 em 04/12/2026; 99/2 com o mesmo formato, publicado durante a falta (`pickup_ativo: true`); `seq` só para diagnóstico | `config/profiles/m1_heitor_rms_v0_2.json` |
| — | JSON achatado sem `URI` nem `idMU` (versão anterior do M1) | M1 → M3 | 5000 ou 5003 | ainda aceito; MU identificada pela origem de rede | `config/profiles/m1_heitor_rms_v0_1.json` |
| — | `type: "measurement"` | M1 → M3 | 5003 | contrato canônico SCTR-JSON 1.0 | `memorial/contratos/Contrato_SCTR_JSON_v1_0.md` |
| — | `type: "protection"` | M2 → M3 | 5003 | contrato canônico | idem |
| — | `type: "geographic_event"` | M5 → M3 | 5003 | contrato canônico (até 16 ativos) | idem |
| — | `type: "command"`, `"command_ack"`, `"switch_state"` | M3 ↔ M6 | 5006 / 5003 | contrato canônico (M6 simulado) | idem |
| — | `type: "supervisor_state"` | M3 → M4 | 5004 | contrato canônico; **código URI a combinar com o M4** | idem |
| — | `origem: "M4"`, `seq`, `timestamp_ms`, `total_eventos`, `por_ied`, `condicoes[]` (`id`, `expressao`, `total`, `por_ied`, `ieds_ativos`) | M4 → M3 | 5003 | relatório de eventos acumulados, a cada ~500 ms; formato capturado na rede em 06/12/2026; IED = idMU | `backend/adapters/profiles.py` (`M4ReportProfile`) |

## Observações

- O mesmo dado pode chegar por dois formatos, por exemplo uma medição pelo perfil do M1 ou pelo contrato canônico. O M3
  converte os dois para o mesmo modelo interno, e a escolha do formato é feita pela porta ou por um campo discriminador
  declarado (`protocol`, `URI` ou `tipo`). O M3 nunca tenta adivinhar o formato.
- O M1 passou a usar `URI: "99/1"` e `idMU` (com a mesma numeração do M2), o que fecha a diferença registrada no memorial
  (IC-01). O `idMU` é ligado às MUs do catálogo por `m1_heitor.mu_ids` em `config/network.local.json`.
- Para fechar a tabela falta combinar: o código do `supervisor_state` com o M4, o formato final do M6 da bancada (TR-06 ou
  contrato canônico). As portas seguem a tabela do grupo de 06/12/2026 (porta de quem recebe, 5000 a 5006; ver [REDE_DO_GRUPO.md](REDE_DO_GRUPO.md)).
