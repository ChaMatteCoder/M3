# Integração M2 ↔ M3

Guia para o M2 (proteção, Thiago) conversar com o supervisório M3. Resume o que o M3 já aceita hoje,
o que ele envia e o que ainda precisa ser combinado. Todos os exemplos abaixo foram testados contra o M3.

**Documento de requisitos:** [`docs/memorial/Memorial_Engenharia_Modulo3_v2_0.pdf`](memorial/Memorial_Engenharia_Modulo3_v2_0.pdf)
(MEM-M3-001 rev. 2.0). Partes que tocam o M2:

| Assunto | Onde no memorial |
|---|---|
| Avisos do M2 no M3 (M3-RI-03) | Requisitos do produto → Requisitos derivados de integração |
| Parametrização 100/11 (M3-RI-08) e ensaio VI-08 | Requisitos do produto → Parametrização de proteção por interface M2 |
| Mensagem canônica `protection` | Contratos de comunicação → Classes de mensagem |
| Recursos 200/3, 200/4 e 100/11 | Arquitetura → Compatibilidade das interfaces M1 e M2; Parametrização de proteção e alcance do retorno |
| Pontos em aberto (IC-01 e IC-06) | Plano executivo → Condições de integração a verificar |

Arquivos de apoio: perfil [`config/profiles/m2_uri_v0_1.json`](../config/profiles/m2_uri_v0_1.json), exemplos em
[`memorial/contratos/examples_peers/`](../memorial/contratos/examples_peers/) e um M2 de referência que funciona com o M3 em
[`simulators/m2_protecao.py`](../simulators/m2_protecao.py).

## 1. Endereços e formato

| Sentido | Destino | O que vai |
|---|---|---|
| M2 → M3 | IP do M3, **UDP 53003** | 200/3, 200/4, resposta 100/11 e, se quiser, `protection` canônico |
| M3 → M2 | IP do M2, **UDP 53002** | Pedido 100/11 |

- Um objeto JSON completo por datagrama, em UTF-8. Limite de 4096 bytes; procure ficar abaixo de 1200.
- O M3 recusa JSON truncado, chaves repetidas, `NaN`/`Infinity` e números fora de faixa. A recusa não afeta as mensagens seguintes e aparece na aba **Diagnóstico** com o motivo.
- Os pedidos 100/11 saem da porta 53003 do M3. Responder "ao remetente" (o endereço de origem do datagrama) funciona.
- A porta 53002 também recebe as medições do M1. O pedido do M3 se distingue pelo campo `"URI": "100/11"`.
- Portas e IPs são configuráveis em [`config/network.local.json`](../config/network.local.json) (`m3_udp_bind`, `routes.m2_local`).

## 2. `idMU`

O M3 usa nomes como `g1-mu-001`; o M2 usa um inteiro. O mapa fica em `config/network.local.json`:

```json
"m2": { "mu_ids": { "1": "g1-mu-001", "2": "g1-mu-002", "3": "g1-mu-003" } }
```

`idMU` precisa ser número JSON (`3`), não texto (`"3"`). Um `idMU` fora do mapa é aceito e mostrado como "sem vínculo".

## 3. O que o M3 aceita do M2

### 3.1 Evento de proteção — 200/3

```json
{"URI": "200/3", "idMU": 3, "timeStamping": "2026-10-31T20:00:00Z", "tipoEvento": "INICIO_EVENTO", "descricao": "ANSI 50 atuada"}
```

- Campos obrigatórios: `URI`, `idMU`, `timeStamping`, `tipoEvento`, `descricao`. `descricao` é texto; `tipoEvento` pode ser texto ou número.
- `timeStamping` é guardado como texto, sem conversão. Qualquer formato passa, mas ISO 8601 em UTC (como no exemplo) é o recomendado.
- **Hoje o 200/3 aparece no histórico da aba Proteção, mas não liga o TRIP** no unifilar nem no `supervisor_state` enviado ao M4.
  Falta o M2 informar quais valores de `tipoEvento` existem e o que cada um significa (ver seção 5). Com essa lista, o M3 passa a
  usar o 200/3 para o estado de proteção.

### 3.2 Diagnóstico — 200/4

```json
{"URI": "200/4", "idMU": 3, "timeStamping": "2026-10-31T20:00:01Z", "codigoErro": "TIMEOUT_REDE_WDT", "descricao": "Perda de visibilidade da MU", "estadoSistema": "E5"}
```

Campos obrigatórios: `URI`, `idMU`, `timeStamping`, `codigoErro`, `descricao`, `estadoSistema`. O M3 mostra o diagnóstico e não o
interpreta como posição de chave nem como estado de proteção.

### 3.3 Aviso de proteção no formato canônico (opcional, liga o TRIP hoje)

Enquanto o 200/3 não está mapeado, a forma que já liga o TRIP no M3 é a mensagem `protection` do contrato SCTR-JSON 1.0
([`memorial/contratos/Contrato_SCTR_JSON_v1_0.md`](../memorial/contratos/Contrato_SCTR_JSON_v1_0.md)):

```json
{
  "protocol": "sctr-json", "version": "1.0", "type": "protection",
  "message_id": "g1-m2-boot01-000001",
  "source": {"module": 2, "node_id": "g1-m2", "session_id": "boot01"},
  "sequence": 1, "sent_at": "2026-10-31T20:00:00Z",
  "data": {"mu_id": "g1-mu-003", "protection_id": "f50-g1-mu-003", "function": 50,
           "state": "trip", "observed_at": "2026-10-31T20:00:00Z"}
}
```

- `state`: `trip`, `normal` ou `unknown`. `function`: `50` ou `51`. `mu_id` usa o nome do M3.
- `sequence` cresce a cada mensagem. `session_id` muda quando o M2 reinicia; `message_id` é único dentro da sessão.
  O M3 descarta repetições e ignora avisos mais antigos que o último recebido.
- Campos a mais são recusados nesta versão do contrato.

O M3 mostra o TRIP, mas **não abre a chave** por conta própria. A posição só muda quando o M6 informa; a atuação automática
M2 → M6 não passa pelo supervisório.

## 4. Parametrização — 100/11

### 4.1 O que o M3 envia (uma vez, sem reenvio automático)

```json
{"URI": "100/11", "idMU": 3, "parametro": "pickup_F51", "valor": 15.0, "reconhecimento": false}
```

| `parametro` | Faixa aceita hoje no M3 | Situação |
|---|---|---|
| `pickup_F50` | 0,1 a 1000 A | faixa proposta pelo M3 |
| `pickup_F51` | 0,1 a 1000 A | faixa proposta pelo M3 |
| `dial_F51` | 0,01 a 10 | faixa proposta pelo M3 |
| `tipo_curva` | — | desabilitado: falta uma codificação numérica para `valor` |

O M3 permite só um pedido pendente por par MU/parâmetro.

### 4.2 Resposta esperada (convenção proposta pelo M3)

O mesmo objeto, com `reconhecimento: true` e `valor` igual ao valor aplicado, enviado ao M3 em até **1 s**:

```json
{"URI": "100/11", "idMU": 3, "parametro": "pickup_F51", "valor": 15.0, "reconhecimento": true}
```

| O que o M3 recebe | Como mostra |
|---|---|
| Mesmo `idMU`, `parametro` e `valor`, `reconhecimento: true` | **Reconhecido** |
| `valor` diferente do pedido | **Divergente** |
| Nada em 1 s | **Não confirmado** (o pedido não é cancelado) |
| Resposta depois de 1 s | Registrada como **tardia** |
| `reconhecimento: false` ou ausente | Ignorada |

## 5. O que precisa ser combinado (IC-01 e IC-06)

| # | Pergunta para o M2 | Por que o M3 precisa |
|---|---|---|
| 1 | Quais valores de `tipoEvento` existem no 200/3 e qual estado cada um representa? | Para o 200/3 ligar e desligar o TRIP |
| 2 | O 200/3 informa a função (50 ou 51)? Se não, cada `idMU` tem uma só proteção? | Para mostrar qual proteção atuou |
| 3 | As faixas de `pickup_F50`, `pickup_F51` e `dial_F51` estão certas? | Para o M3 recusar valores que o M2 não aceita |
| 4 | Como codificar `tipo_curva` como número (ex.: 1 = IEC NI, 2 = IEC MI…)? | Hoje esse parâmetro fica desabilitado |
| 5 | A resposta do 100/11 é como a 4.2? `reconhecimento: true` significa "aplicado" ou só "recebido"? | Para o M3 não mostrar como aplicado o que só foi recebido |
| 6 | O `timeStamping` vem em UTC (ISO 8601)? | Para registrar a origem temporal corretamente |
| 7 | O M2 envia ao M3 por unicast (IP:53003) ou por broadcast? | Configuração da rede do grupo |
| 8 | O 200/3 tem algum ID de evento ou sequência? | Sem isso o M3 não distingue repetição de evento novo |
| 9 | Se o M2 e o M3 mandarem comandos para a mesma chave do M6, qual vale? | A arbitragem é do M6 e precisa estar definida |

## 6. Como testar sem o resto do grupo

1. No computador com o repositório:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1
   .venv\Scripts\python.exe -m backend
   ```
   Interface em <http://127.0.0.1:8000/>. Para receber do M2 em outro computador, troque `m3_udp_bind.host` para o IP da
   placa de rede (ou `0.0.0.0`) e `routes.m2_local` para o IP do M2. A interface web continua só local.
2. Mande um evento de teste (Python):
   ```python
   import json, socket
   s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
   s.sendto(json.dumps({"URI": "200/3", "idMU": 3, "timeStamping": "2026-10-31T20:00:00Z",
                        "tipoEvento": "INICIO_EVENTO", "descricao": "teste"}).encode(), ("127.0.0.1", 53003))
   ```
   O evento aparece em **Proteção e parâmetros**. Se o M3 recusar, o motivo aparece em **Diagnóstico → Rejeições**.
3. Para testar o 100/11, deixe o M2 escutando a porta 53002 e envie um pedido pela aba **Proteção e parâmetros**.
4. O [`simulators/m2_protecao.py`](../simulators/m2_protecao.py) faz o papel do M2 inteiro (avisos, 200/3, 200/4 e respostas 100/11)
   e serve como exemplo de implementação.
