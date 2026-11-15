# Contrato de comunicação SCTR-JSON 1.0

Especificação do Módulo 3 para desenvolvimento e qualificação de interoperabilidade.
JSON é o formato de intercâmbio definido para o sistema. Campos, tipos, portas e
políticas deste contrato constituem a interface canônica de referência; sua
adoção externa requer validação bilateral por interface e versão.

O perfil CEP M5–M3 tem enquadramento independente e acordo bilateral,
descrito em Integracao_M5_CEP_v0_4.md e profiles/m5_cep_v0_4.json.
Esse produtor não precisa adotar o envelope canônico.

Especificação formal: schemas/messages.schema.json (JSON Schema 2020-12).
Exemplos: examples/. Datas e valores são sintéticos.

## 1. O que cada módulo troca

| `type` | Origem | Destino relacionado | Significado |
|---|---|---|---|
| `measurement` | M1 | M2, M3, M4 | Medições RMS de uma MU, com um a três canais |
| `protection` | M2 | M3, M4, M6 | Estado de uma função 50/51 associada a uma MU |
| `geographic_event` | M5 | M3 | Alarme/evento e IDs de todos os ativos afetados |
| `switch_state` | M6 | M3 | Posição informada de uma chave |
| `command` | M2 ou M3 | M6 | Solicitação explícita para abrir ou fechar uma chave |
| `command_ack` | M6 | Emissor do comando | Aceite, rejeição ou reconhecimento de repetição |
| `supervisor_state` | M3 | M4 | Estado consolidado de um ativo para consultas |

O contrato de `geographic_event` trata da saída do detector M5 para o M3. Não
define o protocolo interno entre gerador M5b e detector M5a, nem implementa as
regras dos módulos M2/M4/M5 dentro do M3.

## 2. Parte comum de todas as mensagens

Todas usam os campos `protocol`, `version`, `type`, `message_id`, `source`,
`sequence`, `sent_at` e `data`. O objeto `source` contém `module`, `node_id` e
`session_id`.

| Campo | Regra da proposta |
|---|---|
| `protocol` | Sempre `"sctr-json"` |
| `version` | Sempre string `"1.0"` nesta proposta |
| `type` | Um dos sete tipos da tabela anterior |
| `message_id` | Identificador único da mensagem dentro da origem/sessão; até 96 caracteres |
| `source.module` | Número do módulo emissor |
| `source.node_id` | ID estável da instância emissora; recomendamos prefixo do grupo, como `g1-mu-001` |
| `source.session_id` | Muda quando o emissor reinicia; não muda a cada pacote |
| `sequence` | Inteiro crescente por origem/sessão, entre 0 e 2147483647; nova sessão antes de reutilizar a sequência |
| `sent_at` | Horário com fuso, ou `null` se o emissor não o conhece |
| `data` | Conteúdo específico do tipo de mensagem |

Não precisa gerar UUID: `node-sessao-sequencia` é uma estratégia possível para
`message_id`. Prefixos de grupo nos IDs ajudam a evitar colisões em testes entre
grupos. IDs e o campo `source` são identificação lógica, não autenticação.

## 3. Primeiro exemplo: MU envia suas correntes RMS

```json
{
  "protocol": "sctr-json",
  "version": "1.0",
  "type": "measurement",
  "message_id": "g1-mu-001-boot01-000001",
  "source": {
    "module": 1,
    "node_id": "g1-mu-001",
    "session_id": "boot01"
  },
  "sequence": 1,
  "sent_at": "2026-10-27T21:00:00Z",
  "data": {
    "mu_id": "g1-mu-001",
    "measured_at": "2026-10-27T21:00:00Z",
    "samples": [
      {"channel": "A", "quantity": "current_rms", "value": 12.3, "unit": "A"},
      {"channel": "B", "quantity": "current_rms", "value": 11.9, "unit": "A"},
      {"channel": "C", "quantity": "current_rms", "value": 12.1, "unit": "A"}
    ]
  }
}
```

Um pacote corresponde a uma MU e pode trazer até três fases. Se só houver uma
fase, enviar somente essa fase. Não repetir um canal no mesmo pacote. O valor é
numérico, finito, não negativo e expresso em amperes RMS no contrato canônico.
Outra unidade ou estrutura pode ter um perfil de conversão explícito no M3.
Isso não transforma valor instantâneo em RMS.

Uma MU nova é descoberta pela primeira mensagem válida, sem um pacote extra de
cadastro. Seu gráfico pode nascer antes de existir uma associação ao unifilar.
A ligação MU–ativo–chave–posição vem do catálogo de configuração.

## 4. Conteúdo de `data` para cada tipo

| Tipo | Campos obrigatórios dentro de `data` |
|---|---|
| `measurement` | `mu_id`, `measured_at`, `samples` |
| `protection` | `mu_id`, `protection_id`, `function` (50 ou 51), `state` (`trip`, `normal`, `unknown`), `observed_at` |
| `geographic_event` | `event_id`, `event_code`, `occurred_at`, `affected_asset_ids` (1 a 16 IDs distintos) |
| `switch_state` | `switch_id`, `position` (`open`, `closed`, `unknown`), `observed_at`, `feedback`, `command_id` |
| `command` | `command_id`, `switch_id`, `action` (`open` ou `close`) |
| `command_ack` | `command_id`, `switch_id`, `status` (`accepted`, `rejected`, `duplicate`), `reason` |
| `supervisor_state` | `asset_id`, `mu_id`, `switch_id`, `position`, `state_quality`, `protection_state`, `last_command_id`, `last_command_status`, `topology_revision`, `updated_at` |

Regras complementares:

- `event_code` classifica o tipo; `event_id` identifica uma ocorrência/alarme.
  Reenviar o mesmo alarme preserva `event_id`; outro alarme recebe outro ID,
  mesmo que tenha o mesmo código. O código 101 dos exemplos é somente proposta
  de demonstração, a registrar no catálogo de tipos.
- `affected_asset_ids` deve listar todos os ativos afetados. Suas posições podem
  vir do catálogo, sem repetir latitude/longitude em todo pacote.
- `feedback` informa `software`, `contact_sensor` ou `simulated`. Uma variável
  de software não comprova por si só a posição mecânica do contato.
- `switch_state.command_id` é `null` quando a mudança não é correlacionada a um
  comando conhecido. O M3 mostra o estado observado sem atribuir causalidade.
- `command_ack.reason` pode ser `null` em aceite/repetição, mas deve explicar uma
  rejeição. `accepted` não equivale a contato fisicamente na posição solicitada.
- `supervisor_state.state_quality`: `good`, `stale` ou `unknown`.
  `last_command_status`: `none`, `sent`, `accepted`, `state_observed`, `rejected`
  ou `unconfirmed`. Campos ID sem vínculo e horários desconhecidos usam `null`
  onde o schema permite; não inventar `0` ou um horário fictício.

## 5. Comando e retorno

Exemplo do conteúdo de um comando M3 → M6:

```json
{
  "command_id": "g1-m3-boot01-cmd001",
  "switch_id": "g1-q-001",
  "action": "open"
}
```

Esse objeto é o `data` do envelope completo. O M6 retorna `command_ack` com o
mesmo `command_id` e publica `switch_state`. O exemplo completo está em
`examples/05_command_open.json`; aceite e estado correspondente em `06_*` e
`07_*`.

Ações são absolutas: `open` e `close`; não usamos `toggle`. Uma repetição técnica
da mesma solicitação mantém `command_id`; uma nova solicitação tem outro ID.
Se houver retransmissão, o envelope tem novo `message_id`/`sequence`, mas o M6
deve reconhecer o comando já visto e repetir sua resposta sem reaplicar a ação.
Conteúdo diferente com o mesmo `command_id` é conflito.

A proposta inicial do M3 usa **zero retransmissões automáticas**, uma solicitação
pendente por chave e espera local de até 1 s por aceite e 2 s por estado,
contados do envio. São parâmetros propostos, não limites comprovados do M6.
Após o limite, o resultado é `unconfirmed`. Um timeout do M3 **não cancela** um
datagrama que já saiu nem impede uma atuação tardia. O estado deve continuar
sendo observado; confirmação tardia é registrada como tal.

Uma janela candidata de cache de comandos de 60 s não garante unicidade para
sempre. Expiração remota confiável e arbitragem entre M2/M3 precisam de regra
explícita no M6; não são obtidas apenas por colocar um timestamp no JSON.
O projeto deve ensaiar perda, repetição, reordenação e conflito de comandos.

## 6. Como enviar: proposta separada do JSON já combinado

Proposta inicial: UTF-8, um JSON completo por datagrama UDP. HTTP/WebSocket
entre a interface e o servidor M3 é comunicação interna do supervisório.
O navegador não abre um socket UDP para conversar diretamente com as MUs.

| Consumidor | Porta UDP candidata |
|---|---:|
| M2 | 53002 |
| M3 | 53003 |
| M4 | 53004 |
| M6 | 53006 |

As portas são parâmetros configuráveis da interface de referência. Não colocar
IP fixo nos pacotes: destinos ficam na configuração de cada emissor.

Uma mensagem com vários consumidores pode ser copiada para a lista de destinos,
mantendo o mesmo conteúdo e `message_id`. Assim M1 pode enviar ao M2/M3/M4;
M2 ao M3/M4/M6; M3 publica estado ao M4 e comandos ao M6; M5 envia alarmes ao M3.
O retorno de um comando vai para a porta do seu emissor, que pode ser M2 ou M3.

Nos testes locais, cada consumidor usa sua porta em `127.0.0.1`. Na LAN, os
avisos de proteção do M2 podem ser enviados por broadcast dirigido às portas
de cada consumidor, conforme escopo da aula e configuração da rede. O M6 também
precisa mapear aviso de trip da MU para a chave correspondente. Não dependemos
de vários programas ocuparem a mesma porta UDP no mesmo computador.

UDP pode perder, repetir ou reordenar mensagens. O contrato detecta alguns
efeitos e permite confirmação de aplicação; não garante entrega nem exactly-once.
Se o grupo escolher outro transporte, o envelope pode ser preservado, com um
novo adaptador e regras próprias de enquadramento.

## 7. Tempo, tamanho e tratamento de dados

- JSON em UTF-8; sem chaves repetidas, `NaN`, `Infinity`, scripts ou expressões.
- Horários aceitam `Z` ou offset explícito, como `-03:00`; `null` significa
  desconhecido. Neste perfil: segundos 00–59, até seis casas fracionárias e
  offset conhecido. Leap seconds e `-00:00` não são aceitos. O M3 registra o
  tempo de recepção e informa quando o usa como referência.
- Horários de computadores diferentes não provam latência sem sincronização e
  erro conhecidos. A medição de resposta local usa relógio monotônico no M3.
- Profundidade máxima candidata: 16. Entrada UDP máxima: 4096 bytes. Alvo de
  transmissão: até 1200 bytes, condicionado à MTU do caminho. O teto do parser
  não é garantia contra fragmentação da rede.
- Posição e proteção são estados diferentes. Silêncio não significa zero,
  normalização de alarme, chave aberta ou comando bem-sucedido.
- Mensagens atrasadas e repetidas não devem regredir silenciosamente o estado.
  A política usa origem/sessão e sequência por entidade/tipo; lacunas são
  diagnosticadas. Uma sessão nova não cria outra MU com a mesma identidade.
- O exemplo 09 prova apenas que uma MU válida pode ser especificada sem estar
  no catálogo e sem relógio próprio; a descoberta do produto será testada depois.

## 8. Como validar e evoluir

```sh
python -m pip install "jsonschema>=4.18,<5"
python tools/validar_contratos.py
```

O script valida as fixtures, casos negativos e vínculos estáticos. Não envia
pacotes nem comprova a aplicação. `format: date-time` não é assumido como
validação suficiente: datas e offsets também são checados explicitamente.

Campos adicionais são rejeitados nesta versão canônica. Mudança de nomes,
significados, enums ou estrutura exige outra versão de contrato e um perfil
explicitamente aceito pelos consumidores. Um formato externo documentado pode
ser adaptado sem mudar a estrutura interna do M3. O rascunho antigo do memorial
v0.1 não é este protocolo: este envelope tem `protocol: sctr-json` e `version`.

Para fechar com o grupo, precisamos concordar com: nomes e tipos dos campos;
IDs e vínculos; unidades; códigos de eventos; transporte/destinos; estados,
retorno e arbitragem do M6. Até lá, cada proposta pode ser usada nos simuladores.
