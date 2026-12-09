# Verificação e ensaios

Os números desta página vêm dos arquivos em [`evidencias/`](../evidencias/), exportados pelo próprio M3 (botão *Baixar
evidência*, `GET /api/evidence`) ou gravados pelos scripts de verificação. A análise completa está nas seções 8 a 10 do
relatório técnico ([PDF](../relatorio/RT-M3-001_Relatorio_Tecnico_M3.pdf)).

## 1. Testes automatizados

```bash
bash scripts/testes.sh          # Linux
scripts\testes.ps1              # Windows
```

O script roda o pytest e grava `evidencias/relatorio-testes-<data>.md`, com os testes agrupados pelos casos de
verificação do memorial: VD (escopo), VI (integração) e VQ (qualidade).

| Data | Testes | Resultado | Arquivo |
|---|---:|---|---|
| 17/11/2026 | 106 | 0 falhas | `relatorio-testes-20261117-155357.md` |
| 06/12/2026 | 160 | 0 falhas | `relatorio-testes-20261206-213306.md` |
| 06/12/2026 | 183 | 0 falhas | `relatorio-testes-20261206-220849.md` |
| 07/12/2026 | 187 | 0 falhas | `relatorio-testes-20261207-154805.md` |
| 08/12/2026 | 190 | 0 falhas | `relatorio-testes-20261208-193638.md` |

A campanha de 08/12 (Ubuntu, Python 3.12.14) levou 11,8 s. Os testes de rede sobem o backend e os simuladores como
processos reais e trocam datagramas UDP por loopback. Por exemplo, o VI-06 conclui o ciclo comando → aceite → estado
correlacionado com o M6 simulado e monta 1.000 casas recebidas em ordem invertida. O VQ-06 (pacote reproduzível) é
verificado por inspeção.

## 2. Ensaios de carga

`scripts/ensaio_carga.py` gera telemetria do M1 (perfil H8) e alarmes CEP, mede a latência até um cliente WebSocket
sintético (sem renderização) e grava `evidencias/ensaio_carga-<data>.json`. Medição de 60 s, tudo no mesmo computador.

| Cenário | Partes CEP/s | Latência p50 / p95 / máx. | Memória | CEP |
|---|---:|---|---:|---|
| 50 alarmes × 1.000 casas (Windows) | 3.169 | 106 / 191 / 231 ms | 74,4 MiB | 3.460 versões completas, 0 expiradas |
| 100 alarmes × 1.000 casas (Windows) | 6.450 | 104 / 201 / 233 ms | 88,6 MiB | 6.073 completas, 131 expiradas (2,1 %) |
| 2 alarmes × 20.000 casas (Windows) | 1.980 | 103 / 189 / 203 ms | 76,6 MiB | 95 completas, 0 expiradas |
| idem, com 0,1 % de perda injetada | 1.947 | 106 / 171 / 377 ms | 80,2 MiB | 24 completas e 69 parciais, 0 expiradas |
| 50 alarmes × 1.000 casas, porta 5003 (Linux) | 3.169 | 103 / 155 / 203 ms | 66,8 MiB | 1.509 completas, 0 expiradas |

Máquinas: AMD Ryzen 3 PRO 2200G, 4 núcleos, 8 GB (Windows 11); Intel Core i3-1215U, 8 CPUs lógicas (Ubuntu, notebook da
apresentação). No cenário de 100 alarmes, o gerador do M5, também em Python, disputa os mesmos núcleos; as expirações
caracterizam o conjunto nessa máquina, e não só o M3. Os ensaios anteriores ao processo CEP dedicado estão em
`evidencias/historico_antes_adr09/`.

```bash
.venv/bin/python scripts/ensaio_carga.py --alarmes 50 --casas 1000
.venv/bin/python scripts/ensaio_carga.py --alarmes 2 --casas 20000 --perda 0.001
```

## 3. Ensaios com os módulos do grupo

| Data | Rede | Resultado principal | Evidência |
|---|---|---|---|
| 06/12 | ZeroTier, 10.132.160.0/24 | Nada chegava à 5000 nem à 5003: cada colega publicava na própria porta. Originou a [escuta tolerante](REDE_DO_GRUPO.md#escuta-tolerante). | sem arquivo; registro no commit `a70ccad` |
| 07/12 | switch do grupo, 192.168.0.0/24 | Recepção dos quatro módulos; cinco trips do M2; 100/11 reconhecido pelo M2 real em 4,3 e 6,3 ms; três problemas de integração identificados. | `ensaio-switch-20261207.json`, `ensaio-switch-20261207-m4.json` |
| 08/12 | switch do grupo (apresentação) | 86 min sem degradação; 190.296 datagramas, nenhum descarte; três trips reais. | `apresentacao-20261208.json`, `apresentacao-20261208-snapshot.json` |

### 07/12: problemas encontrados

O diagnóstico do M3 apontou, com código de rejeição e IP de origem, três problemas nos outros módulos:

1. O M2 mandava 200/1 e 200/2 para a 5002, e não para a 5006 do M6 (NC-02 no documento do grupo). O M6 simulado não
   recebeu ordem de abertura.
2. O relatório do M4 não trazia `timestamp_ms` (478 rejeições). O campo passou a ser opcional no perfil do M4, e na
   sessão seguinte, com o M4 corrigido, os 648 relatórios recebidos foram todos aceitos.
3. Partes CEP acima de 1.200 B (218 rejeições por `tamanho_excedido`). As mensagens afetadas viraram 47 versões parciais,
   e o serviço foi a DEGRADADO e voltou a OPERACIONAL 14 vezes, sempre com causa registrada.

Numa sessão curta com o M4, a latência recepção → tela teve p95 de 9,2 s. A causa não foi confirmada (a hipótese é a aba
do navegador em segundo plano) e está registrada como limitação.

### 08/12: apresentação

| Origem | Recebidos | Rejeitados | Observação |
|---|---:|---:|---|
| M1 (porta 5001, tolerante) | 153.774 | 0 | 3 MUs, incorporadas sem configuração |
| M6 simulado (5003) | 15.441 | 0 | estados das chaves |
| M5, CEP (5003) | 15.179 | 0 | 15.029 partes, 470 versões, 0 parciais, 0 expiradas |
| M4 (porta 5004, tolerante) | 5.865 | 0 | 12 eventos no total ao fim da sessão |
| M2 (porta 5002, tolerante) | 37 | 6 | as 6 rejeições são 200/1 e 200/2 enviados ao M3 por engano (NC-02) |

- Latência recepção → tela, medida pelo ACK do navegador: p50 de 133 ms, p95 de 223 ms, p99 de 277 ms, com 153.774
  amostras. A meta do memorial é p95 ≤ 500 ms.
- Fila de telemetria com ocupação máxima de 1 item, contra capacidade de 512. Memória do backend: 68,0 MiB.
- O M3 publicou 15.089 `supervisor_state` ao M4, sem falha de envio.
- Os contadores UDP do kernel (`/proc/net/snmp`) ficaram com `InErrors = 0` e `RcvbufErrors = 0`.

## 4. M6 simulado

O grupo não tem responsável pelo M6. O atuador TR-06 de outro grupo usa ESP32 com Wi-Fi, e o switch da apresentação era
uma rede cabeada isolada. Por isso, nos ensaios, o M6 é o simulador `simulators/m6_chaves.py`, rodando no PC do M3. Ele
publica o estado das chaves e responde a comandos, com falhas injetáveis (`rejeitar`, `sem_ack`, `sem_estado`, `tardio`,
`divergente`, `mudo`). Na demonstração local, um comando *Fechar Q1* foi aceito em 21 ms e teve o estado observado em
306 ms.

O que isso prova é o lado do M3: o ciclo do comando, os prazos, a conciliação do estado e o comportamento diante de cada
falha. O comportamento de um atuador físico ainda não foi ensaiado. O perfil TR-06 está implementado e testado contra um
simulador no mesmo formato ([INTEGRACAO_M6_TR06.md](INTEGRACAO_M6_TR06.md)).

## 5. Pendências

| Item | Situação |
|---|---|
| VQ-02, ensaio de 30 min | não executado em bancada; a sessão de 86 min da apresentação é evidência parcial, sem carga controlada. Comando: `scripts/ensaio_carga.py --duracao 1800 --alarmes 0` |
| M6 físico (TR-06) | depende de ponto de acesso Wi-Fi ligado ao switch |
| NC-02 (M2) | ordens 200/1 e 200/2 devem ir à 5006; o M3 já as recusa e mostra a origem |
| NC-03 (M4) | o M4 ainda não consome o `supervisor_state` publicado pelo M3 |
| NC-06 | causa da latência alta na sessão de 07/12 não confirmada |
