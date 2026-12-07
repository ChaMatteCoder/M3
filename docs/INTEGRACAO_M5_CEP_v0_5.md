# Perfil CEP 0.5 (M5 → M3): registro de mudança de interface

Registro feito conforme o controle de mudanças do memorial MEM-M3-001 (Plano executivo → Controle de mudanças):
origem, motivação, elementos afetados, impacto em dimensionamento e ensaios de regressão. Substitui o perfil 0.4
descrito em [`memorial/contratos/Integracao_M5_CEP_v0_4.md`](../memorial/contratos/Integracao_M5_CEP_v0_4.md) nos pontos
abaixo; o resto do perfil 0.4 continua valendo.

| Item | Valor |
|---|---|
| Origem | Pedido do M5 (Gabriel) e acordo bilateral M5–M3 em 02/12/2026 |
| Perfil | [`config/profiles/m5_cep_v0_5.json`](../config/profiles/m5_cep_v0_5.json) |
| Requisito afetado | M3-RI-07 (ciclo CEP): passa a admitir versão parcial, marcada como tal |
| Casos de verificação | VI-07 (novos testes em `tests/test_vi07_cep_v05.py`), VI-06 (broadcast em rede), VQ-03 (carga) |

## 1. Motivação

Com o limite de 1.000 casas por alarme, um evento de 10 mil casas virava dezenas de alarmes empilhados no mesmo lugar
do mapa. Com 20.000 casas, o mesmo evento é um alarme só.

## 2. O que mudou

| Item | Perfil 0.4 | Perfil 0.5 |
|---|---|---|
| Casas por alarme | 1.000 | **20.000** |
| Partes por mensagem | até 128 | **até 2.048** (medido: 1.136 partes para 18.533 casas) |
| Bytes lógicos por mensagem | 128 KiB | **2,5 MiB** |
| Prazo de montagem | 1 s desde a primeira parte | **1 s sem parte nova, no máximo 5 s** |
| Versão incompleta | descartada | **aplicada como parcial** (seção 3) |
| Versão nova chegando com a anterior aberta | — | a anterior é encerrada e aplicada como parcial |
| Recepção no M3 | `127.0.0.1:53005` | **`0.0.0.0:5003`**, a porta do M3 na tabela do grupo de 06/12/2026 (recebe broadcast; os tipos `*_CEP` são separados e seguem para o processo dedicado) |
| Envio do M5 | — | teto de 2.000 partes/s; partes de uma mensagem sempre em sequência |
| `codEvento` | 1 = queda | 1 = queda; **2 = atualização causada por retomada** (com `regra: 2`) |

O formato das mensagens não mudou.

### Por que aceitar versão parcial

A chance de uma versão chegar inteira é (1 − perda)<sup>partes</sup>. Com 1.180 partes, uma perda de 0,1% por datagrama
deixa só 31% das versões completas, e com 1% praticamente nenhuma. Descartar a versão inteira por uma parte faria um alarme
grande quase nunca aparecer ou atualizar.

## 3. Regra da versão parcial no M3

1. A montagem termina após 1 s sem parte nova, após 5 s no total, ou quando começa uma versão mais nova do mesmo alarme.
2. Se faltaram partes, as casas recebidas são aplicadas, e o alarme aparece como **"incompleto: k de N partes"**.
3. As casas da versão anterior que não vieram ficam **"não confirmadas"** (contorno tracejado no mapa). Uma parte que não
   chegou não prova que as casas dela saíram do alarme.
4. As casas não confirmadas saem com a próxima versão completa, ou depois de 25 s sem confirmação em versões parciais
   seguintes.
5. O estado periódico do M5 (a cada 10 s) completa o que faltou.
6. Cada versão incompleta gera degradação visível ("partes ausentes") e um registro no diário.

Continua valendo: sem ACK e sem retransmissão CEP; numMsg mais antigo não regride o alarme; manifesto `SESSAO_CEP`
como marca de sequência; FIM com regra 0 não indica retomada elétrica.

## 4. Proteções de recurso no M3

| Limite | Valor | Ao exceder |
|---|---|---|
| Bytes em montagens abertas (todas) | 32 MiB | parte recusada e contada; a versão termina parcial |
| Montagens simultâneas | 256 | nova montagem recusada e contada |
| Vínculos casa–alarme ativos por produtor | 300.000 (cadastro do gerador do M5; medido: 115 MiB de backend com 300.000 casas) | versão recusada (`capacidade_casas`) e degradação |
| Alarmes ativos | 100 | inalterado |
| Marcadores individuais no mapa | 5.000 | alarmes grandes aparecem agrupados em grade de ~55 m |

## 5. Ensaios

**Testes automatizados:** 118 testes passam. Os do perfil 0.5 cobrem:
- alarme de 20.000 casas completo;
- primeira versão incompleta;
- parcial sem remover casas antigas;
- retenção de 25 s;
- montagem que chega lenta até o limite de 5 s;
- versão nova encerrando a anterior;
- os dois tetos de recurso;
- `regra 2 / codEvento 2`;
- recepção por broadcast em `255.255.255.255`.

**Carga** (`scripts/ensaio_carga.py`, 60 s, loopback, mesma máquina com o gerador): 2 alarmes × 20.000 casas a 0,85 atualização/s
cada, no teto do M5, com 8 MUs a 20 Hz ao mesmo tempo.

| Perda injetada | Partes recebidas | Versões completas | Versões parciais | Versões perdidas | p95 local | Memória |
|---|---|---|---|---|---|---|
| 0 | 1.980/s | 95 | 0 | 0 | 189 ms | 77 MiB |
| 0,1% | 1.947/s | 24 | 69 | **0** | 171 ms | 80 MiB |

Os 24 de 93 completos (26%) batem com a previsão de (0,999)<sup>1.180</sup> ≈ 31%. Os dois alarmes ficaram visíveis o tempo
todo, com 40.000 casas.

O primeiro ensaio com perda mostrou um defeito, corrigido antes deste registro. Ele está guardado em
`evidencias/historico_cep05/`: as versões encerradas por uma versão mais nova eram descartadas em vez de aplicadas como
parciais.

## 6. Pendências

- A divisão das casas em partes é estável entre versões? Com ordem estável, daria para completar uma parte perdida com a da
  versão anterior.
- Ensaio na LAN, com o M5 em outro computador e broadcast real.
- No Windows, ao iniciar o M3 pela primeira vez com recepção em `0.0.0.0`, o firewall pede permissão para o Python. Libere
  para **rede privada**.
