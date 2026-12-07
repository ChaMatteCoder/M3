# Integração M2 ↔ M3

Guia para o M2 (proteção, Thiago) conversar com o supervisório M3. Registra o que foi combinado em 05/12/2026, a partir das
respostas do M2 às perguntas deste guia. Todos os exemplos abaixo foram testados contra o M3.

**Documento de requisitos:** [`docs/memorial/Memorial_Engenharia_Modulo3_v2_0.pdf`](memorial/Memorial_Engenharia_Modulo3_v2_0.pdf)
(MEM-M3-001 rev. 2.0). Partes que tocam o M2:

| Assunto | Onde no memorial |
|---|---|
| Avisos do M2 no M3 (M3-RI-03) | Requisitos do produto → Requisitos derivados de integração |
| Parametrização 100/11 (M3-RI-08) e ensaio VI-08 | Requisitos do produto → Parametrização de proteção por interface M2 |
| Mensagem canônica `protection` | Contratos de comunicação → Classes de mensagem |
| Recursos 200/3, 200/4 e 100/11 | Arquitetura → Compatibilidade das interfaces M1 e M2; Parametrização de proteção e alcance do retorno |
| Pontos em aberto (IC-01 e IC-06) | Plano executivo → Condições de integração a verificar |

Arquivos de apoio: perfil [`config/profiles/m2_uri_v0_2.json`](../config/profiles/m2_uri_v0_2.json), exemplos em
[`memorial/contratos/examples_peers/`](../memorial/contratos/examples_peers/) e um M2 de referência que funciona com o M3 em
[`simulators/m2_protecao.py`](../simulators/m2_protecao.py).

## 1. Endereços e formato

Tabela de portas do grupo (06/12/2026): cada módulo escuta na sua porta, e quem envia manda para a porta de quem recebe.

| Sentido | Destino | O que vai |
|---|---|---|
| M1 → M2 | Broadcast da sub-rede, UDP 5000 | 99/1 e 99/2 |
| M2 → M3 | IP do M3 ou broadcast, **UDP 5003** | 200/3, 200/4 e resposta do 100/11 |
| M3 → M2 | Broadcast da sub-rede, **UDP 5002** | Pedido 100/11 (sai da porta 5003 do M3) |
| M2 → M6 simulado pelo M3 | IP do M3 ou broadcast, **UDP 5006** | 200/1 e 200/2 |
| M2 → M4 | Broadcast da sub-rede, UDP 5004 | 200/3 (o M4 também precisa ver o trip) |
| M2 → M1 | IP de origem da MU, UDP 5001 | 100/10 |

- Um objeto JSON completo por datagrama, em UTF-8. Limite de 4096 bytes; procure ficar abaixo de 1200.
- O M3 recusa JSON truncado, chaves repetidas, `NaN`/`Infinity` e números fora de faixa. A recusa não afeta as mensagens seguintes e aparece na aba **Diagnóstico** com o motivo.
- A porta 5002 é a entrada do M2: o M3 não escuta nela. Eventos 200/x mandados à 5002 não chegam ao supervisório.
- A resposta do 100/11 pode ir ao endereço de origem do pedido (porta 5003 do M3) ou à 5003 por broadcast.
- No M3, as portas e IPs ficam em [`config/network.rede.json`](../config/network.rede.json) (rede do grupo) e
  [`config/network.local.json`](../config/network.local.json) (tudo no mesmo PC): `m3_udp_bind`, `routes.m2_local`.

## 2. `idMU` e disjuntores

O M3 usa nomes como `g1-mu-001`; o M2 usa um inteiro. Os mapas ficam em `config/network.local.json`:

```json
"m2": { "mu_ids": { "1": "g1-mu-001", "2": "g1-mu-002", "3": "g1-mu-003" } },
"m6_disjuntores_m2": {
  "disjuntores": { "DJ-01": "g1-q-001", "DJ-02": "g1-q-002", "DJ-03": "g1-q-003" },
  "montante": { "id": "DJ-MONTANTE", "chaves": ["g1-q-001", "g1-q-002", "g1-q-003"] }
}
```

`idMU` precisa ser número JSON (`3`), não texto (`"3"`). Um `idMU` fora do mapa é aceito e mostrado como "sem vínculo", sem
mudar estado de proteção. O disjuntor da MU é `"DJ-"` seguido do `idMU` com dois dígitos, e há um único disjuntor a montante.

## 3. O que o M3 aceita do M2

### 3.1 Evento de proteção — 200/3

```json
{"URI": "200/3", "idMU": 3, "timeStamping": "2026-12-05T14:03:22.123Z", "tipoEvento": "INICIO_CURTO_51", "descricao": "ANSI 51 atuada na fase A, 240,50 A"}
```

| `tipoEvento` | Quando o M2 envia | No M3 |
|---|---|---|
| `INICIO_CURTO_50` | Trip pela função 50 (E3) | Liga o TRIP da MU (ANSI 50) |
| `INICIO_CURTO_51` | Trip pela função 51 (E3) | Liga o TRIP da MU (ANSI 51) |
| `FIM_EVENTO` | Corrente extinta depois do trip (E4 → E1) ou da falha de disjuntor (E6 → E1) | Desliga o TRIP e encerra o alarme `FALHA_MECANICA_50BF` |
| `MU_RESTABELECIDA` | A MU voltou depois do timeout (E5 → E1) | Encerra o alarme `TIMEOUT_REDE_WDT` |
| `MU_REMOVIDA` | O M2 encerrou a MU depois de 10 s sem pacotes | Encerra o alarme `TIMEOUT_REDE_WDT` |

- Campos obrigatórios: `URI`, `idMU`, `timeStamping`, `tipoEvento`, `descricao`. A `descricao` é texto livre para o operador.
- O TRIP aparece no unifilar, na aba **Proteção** e no `supervisor_state` enviado ao M4. Trip não é posição de chave: a posição
  só muda quando o M6 informa.
- Cada 200/3 sai uma vez. Sem ID de evento, um 200/3 com `timeStamping` anterior ao último aplicado é registrado, mas não volta
  o estado (chegada fora de ordem).
- Um `tipoEvento` fora da tabela é guardado no histórico e não muda o estado.

### 3.2 Falha — 200/4

```json
{"URI": "200/4", "idMU": 3, "timeStamping": "2026-12-05T14:03:22.423Z", "codigoErro": "TIMEOUT_REDE_WDT", "descricao": "MU 3 sem pacotes há 300 ms", "estadoSistema": "E5 - Erro de rede"}
```

| `codigoErro` | Quando o M2 envia | No M3 |
|---|---|---|
| `TIMEOUT_REDE_WDT` | A MU ficou 300 ms sem pacotes (E5) | Abre um alarme até `MU_RESTABELECIDA` ou `MU_REMOVIDA` |
| `FALHA_MECANICA_50BF` | A corrente não caiu até 100 ms depois do trip (E6) | Abre um alarme até o `FIM_EVENTO` |

O `estadoSistema` é só exibido, então o texto pode ser o nome do estado do M2 ("E5 - Erro de rede"). O M3 não interpreta o 200/4
como posição de chave nem como estado de proteção.

### 3.3 Mensagem canônica `protection`

O M2 não envia; o TRIP vem do 200/3. O M3 continua aceitando a mensagem do contrato SCTR-JSON 1.0
([`memorial/contratos/Contrato_SCTR_JSON_v1_0.md`](../memorial/contratos/Contrato_SCTR_JSON_v1_0.md)) para os ensaios do memorial.

## 4. Quem manda na chave

O trip da proteção prevalece. O M2 só manda abrir (`comando` 1); fechar não faz parte do M2.

- **200/1** (disjuntor da MU) e **200/2** (retaguarda, quando o disjuntor da MU não abriu em 100 ms) vão para o M6 simulado pelo
  M3, na porta 5006. O M6 abre em menos de 10 ms e não responde ao M2, que confere a abertura pela queda da corrente.
- O M6 não recebe o `FIM_EVENTO`. Por isso **quem recusa o FECHAR é o M3**: enquanto o TRIP de uma MU estiver ligado, o pedido de
  fechar a chave daquela MU é bloqueado antes de sair, com o motivo `trip_protecao_ativo`. Abrir continua liberado.

```json
{"URI":"200/1","idMU":3,"idAtivo":"DJ-03","timeStamping":"2026-12-05T14:03:22.123Z","funcaoAtuada":"F51","correnteTrip":240.50,"comando":1}
{"URI":"200/2","idMU":3,"idAtivo":"DJ-MONTANTE","timeStamping":"2026-12-05T14:03:22.223Z","motivoFalha":"Disjuntor DJ-03 não abriu em 100 ms","comando":1}
```

No unifilar de demonstração não existe um disjuntor geral, então o `DJ-MONTANTE` abre Q1, Q2 e Q3, o que corta o barramento.

## 5. Parametrização — 100/11

### 5.1 O que o M3 envia (uma vez, sem reenvio automático)

```json
{"URI": "100/11", "idMU": 3, "parametro": "pickup_F51", "valor": 15.0, "reconhecimento": false}
```

| `parametro` | Unidade | Faixa no M3 | Regra do M2 |
|---|---|---|---|
| `pickup_F50` | A (RMS) | 0,1 a 1000 A | Maior que o `pickup_F51` em vigor |
| `pickup_F51` | A (RMS) | 0,1 a 1000 A | Maior que zero e menor que o `pickup_F50` em vigor |
| `dial_F51` | — | 0,01 a 10 | Maior que zero |
| `tipo_curva` | código | 0, 1, 2 ou 3 | 0 = IEC Normal Inversa, 1 = Muito Inversa, 2 = Extremamente Inversa, 3 = Inversa Longa |

- O `tipo_curva` vai como número inteiro (`2`).
- O M3 permite só um pedido pendente por par MU/parâmetro.
- A regra entre os pickups é conferida com o valor em vigor na MU. Quando o M3 já conhece o outro valor (por uma resposta do M2),
  ele bloqueia o pedido antes de enviar. Quando não conhece, envia e o M2 decide. Para subir os dois, mande primeiro o
  `pickup_F50`; para descer, primeiro o `pickup_F51`.
- Um 100/11 para uma MU que o M2 ainda não conhece é descartado. O M3 mostra **Não confirmado** e o operador reenvia depois.

### 5.2 Resposta

O M2 aplica o parâmetro e devolve o mesmo objeto com `reconhecimento: true`, bem antes de 1 s. `reconhecimento: true` quer
dizer **aplicado**: o valor já está em uso na proteção da MU. Um valor recusado não recebe resposta.

```json
{"URI": "100/11", "idMU": 3, "parametro": "pickup_F51", "valor": 15.0, "reconhecimento": true}
```

| O que o M3 recebe | Como mostra |
|---|---|
| Mesmo `idMU`, `parametro` e `valor`, `reconhecimento: true` | **Reconhecido** |
| `valor` diferente do pedido | **Divergente** |
| Nada em 1 s (valor recusado, MU desconhecida ou pacote perdido) | **Não confirmado** (o pedido não é cancelado) |
| Resposta depois de 1 s | Registrada como **tardia** |
| `reconhecimento: false` ou ausente | Ignorada |

O M2 ignora qualquer 100/11 recebido com `reconhecimento: true`.

## 6. Decisões de 05/12/2026

| # | Assunto | Decisão |
|---|---|---|
| 1 e 2 | Valores de `tipoEvento` e função | `INICIO_CURTO_50` e `INICIO_CURTO_51` ligam o TRIP, `FIM_EVENTO` desliga; a função vem no próprio valor |
| 3 | Faixas | As do M3, mais a regra `pickup_F50` > `pickup_F51` |
| 4 | `tipo_curva` | 0 NI, 1 MI, 2 EI, 3 LI, inteiro em `valor` |
| 5 | `reconhecimento: true` | Aplicado |
| 6 | `timeStamping` | ISO 8601 em UTC com milissegundos |
| 7 | Transporte | Porta 5003 do M3 (unicast ou broadcast; tabela do grupo de 06/12/2026) |
| 8 | ID de evento | Não há; `idMU` + `timeStamping` distinguem os eventos |
| 9 | Arbitragem | O trip prevalece; o M3 recusa o FECHAR enquanto o TRIP da MU estiver ligado |
| 10 | Porta 5002 (entrada do M2) | Só o 100/11 |
| 11 | `protection` canônica | O M2 não envia |
| 12 | 200/1 e 200/2 | Porta 5006, `DJ-01`..`DJ-03` e um único `DJ-MONTANTE`, `comando` 1, sem confirmação |
| 13 | Avisos de MU | O M2 envia `MU_RESTABELECIDA` e `MU_REMOVIDA`; os dois encerram o alarme de timeout |
| 14 | 100/11 para MU desconhecida | Opção 2: o M2 descarta |

**Resolvido em 06/12/2026:** o M3 recebe as medições do M1 na 5000 (99/1 e 99/2), junto com o M2 e o M4. Com o M2 e o M3
no mesmo computador, os dois precisam abrir a porta compartilhada (`udp_shared_ports: true`, já ligado em `network.rede.json`).

## 7. Como testar

Na rede do grupo, suba o M3 com `bash scripts/demo.sh --rede` (ou `.venv\Scripts\python.exe -m backend --config config/network.rede.json`).
Os dois módulos também podem ser testados no mesmo computador, com o M2 mandando para 127.0.0.1.

1. No computador com o repositório:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1
   .venv\Scripts\python.exe -m backend
   ```
   Interface em <http://127.0.0.1:8000/>. Com `config/network.rede.json`, o 100/11 sai em broadcast para a 5002 da sub-rede
   (o `m3_udp_bind` já escuta em `0.0.0.0:5003`). A interface web continua só local.
2. Mande um evento de teste (Python):
   ```python
   import json, socket
   s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
   s.sendto(json.dumps({"URI": "200/3", "idMU": 3, "timeStamping": "2026-12-05T14:03:22.123Z",
                        "tipoEvento": "INICIO_CURTO_50", "descricao": "teste"}).encode(), ("127.0.0.1", 5003))
   ```
   O TRIP aparece na Casa 3 do unifilar e na aba **Proteção**. Se o M3 recusar, o motivo aparece em **Diagnóstico → Rejeições**.
3. Para testar o 100/11, deixe o M2 escutando a porta 5002 e envie um pedido pela aba **Proteção**.
4. O [`simulators/m2_protecao.py`](../simulators/m2_protecao.py) faz o papel do M2 inteiro (50/51 com curva IEC, 200/1, 200/2,
   200/3, 200/4 e respostas 100/11) e serve como exemplo de implementação.

| Cenário | Resultado esperado no M3 |
|---|---|
| Curto acima do `pickup_F50` | 200/3 `INICIO_CURTO_50`, TRIP ligado e 200/1 no M6 simulado |
| Sobrecorrente entre os pickups até a curva atuar | 200/3 `INICIO_CURTO_51`, TRIP ligado e 200/1 no M6 simulado |
| Corrente extinta depois do trip | 200/3 `FIM_EVENTO` e TRIP desligado |
| Corrente não cai depois do trip | 200/4 `FALHA_MECANICA_50BF` e 200/2 no M6 simulado |
| MU para de mandar pacotes | 200/4 `TIMEOUT_REDE_WDT` |
| 100/11 válido de cada parâmetro | Reconhecido em menos de 1 s |
| 100/11 com `pickup_F51` acima do `pickup_F50` | Bloqueado no M3 (valor em vigor conhecido) ou Não confirmado |

Para provocar o 50BF com os simuladores, faça o M6 simulado não abrir a Q3 (porta de controle 53016):
`{"controle":"falha","modo":"sem_estado","chave":"g1-q-003"}`.
