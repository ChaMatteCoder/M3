# Integração M3 ↔ M6 no formato TR-06

O grupo não tem responsável pelo M6, e o memorial do M3 o trata como interface externa. Esta integração permite ao M3
comandar um atuador que siga o reporte técnico **TR-06** (atuador ESP32 da disciplina, de outro grupo). O TR-06 usa os
recursos URI 103/1 e 103/2. As chaves que não estiverem mapeadas para esse formato continuam no contrato canônico
SCTR-JSON 1.0, e os dois convivem no mesmo M3.

## 1. Mensagens

| URI | Tipo | Sentido | Porta |
|---|---|---|---|
| 103/2 | `CMD_CHAVE` | M3 → M6 | UDP 5006 no IP do atuador (rota `m6_tr06`; o simulado usa 127.0.0.2) |
| 103/1 | `EST_CHAVE` | M6 → M3 | UDP 5003 (porta do M3 na tabela do grupo de 06/12/2026), unicast ou broadcast. O M3 não escuta mais a 5002, que é do M2 |
| 101/1 | `TRIP` | M2 → M6 | O M3 não consome; o efeito aparece no `EST_CHAVE` (`bloqueadaTrip`) |

```json
{"tipo": "CMD_CHAVE", "origem": "MODULO3", "idChave": "CH-01", "acao": "FECHAR", "idRequisicao": 340156001, "timestampMs": 123450}
{"tipo": "EST_CHAVE", "idChave": "CH-01", "estado": "FECHADA", "bloqueadaTrip": false, "idRequisicao": 340156001, "timestampMs": 123456}
```

## 2. Como o M3 interpreta o TR-06

| Situação no TR-06 | O que o M3 mostra |
|---|---|
| `EST_CHAVE` com o `idRequisicao` do comando pendente e estado compatível | **Estado observado**, aceite "eco do estado (TR-06)" e latência |
| FECHAR respondido com `ABERTA` e `bloqueadaTrip: true` | **Rejeitado**: "recusado pelo M6: chave bloqueada por proteção (TRIP ativo)" |
| `bloqueadaTrip: true` em qualquer estado recebido | Chave com **🔒 BLOQUEADA (TRIP)** no unifilar, aviso no painel e registro no diário |
| Estado periódico (1 s) repetindo o último `idRequisicao` | Atualiza a posição, sem atribuir a mudança a um comando já concluído |
| Resposta imediata perdida | O próximo estado periódico (até 1 s) confirma, se o comando ainda estiver pendente |
| Nenhum estado em 1 s / 2 s | **Não confirmado**, sem reenvio (política do memorial) |
| `timestampMs` volta mais de 3 s | Reinício da placa: o M3 abre nova sessão para essa chave |
| Campos desconhecidos | Ignorados, como manda o TR-06 |

O estado do TR-06 é uma variável do firmware, sem contato auxiliar, e o M3 o identifica como feedback **software**. O M3
não desbloqueia a chave. O bloqueio só termina com o fim da falta (TRIP FIM do M2) ou com o reset local no atuador.

**Sobre reenvio:** o M3 do outro grupo reenvia até 3 vezes a cada 100 ms. O nosso não reenvia, e a decisão está no
memorial: o datagrama pode ter chegado e só a resposta se perdido. O bloqueio do TR-06 tornaria um reenvio seguro, mas
isso fica como opção a combinar.

## 3. Configuração

Em [`config/network.local.json`](../config/network.local.json):

```json
"routes": { "m6_tr06": { "host": "<IP fixo do atuador>", "port": 5006 } },
"m6_tr06": { "enabled": true,
             "switches": { "g1-q-001": "CH-01" }, "hosts": [] }
```

`switches` liga cada chave do catálogo ao `idChave` do atuador. `hosts` pode restringir de quais IPs o M3 aceita
`EST_CHAVE`. Sem editar o arquivo: `python -m backend --m6-tr06 g1-q-001=CH-01`.

### M6 externo escolhido na interface

Na aba **Unifilar**, o cartão **Origem do M6** troca, sem reiniciar o backend, cada chave entre a configuração de
partida (na demonstração, o simulador neste PC) e um **M6 externo** no formato TR-06:

1. informe o IP do atuador e a porta (5006 pela tabela do grupo);
2. em cada chave que ele comanda, escolha *M6 externo* e o `idChave` (ex.: `CH-01`);
3. *Aplicar…* e confirme.

Regras da troca:
- tudo é validado antes (IPv4, porta, `idChave` único entre todas as chaves TR-06) e nada muda se algo falhar;
- é recusada enquanto houver comando em andamento;
- a chave trocada volta a "desconhecida" até o novo M6 relatar, e nenhum comando é enviado na troca;
- com *Aceitar estados só deste IP*, um `EST_CHAVE` do mesmo `idChave` vindo de outro IP (o simulador, por exemplo) é
  rejeitado com o código `origem_sem_vinculo`, visível no Diagnóstico. Se o M6 responde de outro IP, desmarque o filtro;
- o TRIP 101/1 vai do M2 direto ao M6, sem passar pelo M3: o M2 também precisa do IP do atuador.

A escolha vale até o backend reiniciar. Para já partir com o M6 externo, preencha `m6_externo` em
`config/network.local.json` ou `config/network.rede.json`:

```json
"m6_externo": { "host": "10.132.160.50", "port": 5006, "filtrar_origem": true,
                "switches": { "g1-q-001": "CH-01" } }
```

API equivalente: `GET /api/m6` e `POST /api/m6` com `{"host", "porta", "filtrar_origem", "chaves"}`.

## 4. Demonstração e ensaios

```powershell
powershell -ExecutionPolicy Bypass -File scripts\demo.ps1 -M6TR06
```

A chave Q1 passa a ser um atuador TR-06 simulado (`simulators/m6_tr06.py`), com a mesma máquina de estados do TR-06.
Em **Proteção e parâmetros**, `pickup_F51 = 5` A na `g1-mu-001` faz o M2 simulado enviar TRIP 101/1 ao atuador. A Q1
abre e fica bloqueada, e um FECHAR nesse momento é recusado: pelo próprio M3, que vê o TRIP ligado pelo 200/3, e pelo
atuador, enquanto estiver bloqueado. A corrente cai a 0 A e, depois da retenção de 3 s do M2 simulado, o FIM_EVENTO
desliga o TRIP no M3 e o TRIP FIM libera a chave, que continua aberta.

**Ensaios automatizados:**
- `tests/test_vi05_m6_tr06.py` cobre o formato do comando, a confirmação pelo eco, a recusa por bloqueio, o estado
  periódico com ID antigo, o eco perdido, a falta de resposta, entradas inválidas, a ordem e o reinício da placa, e a
  saída M4.
- `tests/test_rede_processos.py::test_vi05_atuador_tr06_em_rede_com_bloqueio_por_trip` faz o mesmo ciclo entre
  processos, com o estado chegando por broadcast.

**Limite:** é um atuador simulado conforme o documento. O ensaio com o hardware real (ESP32 em Wi-Fi) não foi feito.
