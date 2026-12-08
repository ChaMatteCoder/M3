# Supervisório do Módulo 3 (M3)

Implementação do produto especificado no memorial de engenharia **MEM-M3-001 rev. 2.0**: fontes LaTeX, contratos e
scripts em [`memorial/`](memorial/); PDF compilado, ZIP original e referências da disciplina em [`docs/`](docs/).
O supervisório recebe correntes RMS por MU, avisos de proteção, estados de chaves e alarmes geográficos,
apresenta gráficos por MU, unifilar, estados e comandos M6 e o mapa de alarmes CEP, publica estado ao M4 e mostra
os eventos acumulados que o M4 relata (aba **Eventos M4**).

> **Alcance desta versão (0.1.0):** os seis itens do escopo, os oito requisitos de integração e os de qualidade
> estão implementados e verificados contra **simuladores controlados** em processos separados. A integração com os
> módulos reais dos colegas (M1 Heitor, M2 Thiago, M4 Anderson, M5 Gabriel) e com um M6 físico **não foi ensaiada**:
> continua dependendo das condições IC-01 a IC-06 do memorial.

## Execução rápida (Windows)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1   # .venv + dependências fixadas + build da interface
powershell -ExecutionPolicy Bypass -File scripts\demo.ps1       # backend + M1, M2, M4, M5 e M6 simulados; abre o navegador
powershell -ExecutionPolicy Bypass -File scripts\parar.ps1      # encerra a demonstração
powershell -ExecutionPolicy Bypass -File scripts\testes.ps1     # campanha automatizada + relatório em evidencias\
```

Interface: <http://127.0.0.1:8000/> (somente loopback). Só o backend, sem simuladores: `.venv\Scripts\python.exe -m backend`.

## Execução rápida (Ubuntu)

```bash
bash scripts/instalar.sh   # .venv + dependências fixadas (a interface já vem compilada)
bash scripts/demo.sh       # backend + M1, M2, M4, M5 e M6 simulados; abre o navegador
bash scripts/demo.sh --rede  # rede do grupo (ZeroTier): M1, M2, M4 e M5 reais, só o M6 simulado
bash scripts/parar.sh      # encerra a demonstração
bash scripts/testes.sh     # campanha automatizada + relatório em evidencias/
```

Pacotes, download do repositório privado e rede do grupo: [`docs/UBUNTU.md`](docs/UBUNTU.md).

### Portas do grupo (decididas em 06/12/2026)

Cada módulo escuta na sua porta; quem envia manda para a porta de quem recebe.

| Porta | Quem escuta | O que chega |
|---|---|---|
| 5000 | todos (M2, M3, M4) | medições do M1, 99/1 e 99/2, em broadcast |
| 5001 | M1 | 100/10 do M2 |
| 5002 | M2 | 100/11 do M3 |
| 5003 | **M3** | 200/3 e 200/4 do M2, resposta do 100/11, CEP do M5, estado das chaves do M6, relatório do M4 |
| 5004 | M4 | estado publicado pelo M3, 200/3 do M2 |
| 5005 | M5 | — |
| 5006 | M6 (simulado pelo M3) | comandos do M3, 200/1 e 200/2 do M2 |

Pela tabela, o M3 recebe na 5000 e na 5003. Os datagramas CEP (tipos `*_CEP`) são separados na 5003 sem parsing e seguem
para o processo dedicado (ADR-09).

**Escuta tolerante (só na rede do grupo).** No ensaio de 06/12/2026 na ZeroTier, os colegas publicaram por broadcast na
própria porta (relatório do M4 na 5004, medições do M1 na 5001 e na 5002), e nada chegou à 5000 nem à 5003. Por isso o M3
também ouve a 5001, a 5002, a 5004 e a 5005 (`escuta_tolerante` em `network.rede.json`) e trata o que chega nelas como na
5003. Três cuidados mantêm a contagem auditável:
- o eco dos próprios broadcasts do M3 (estado ao M4, 100/11 ao M2) é descartado antes da contagem;
- a mesma mensagem chegando por duas portas (mesmo IP e mesmos bytes em até 1 s) é tratada uma vez e contada como duplicada;
- uma porta ocupada por outro programa neste PC fica de fora sem degradar o serviço.

No Diagnóstico, cada porta aparece como `tolerante:<porta>`, e o diário registra o primeiro IP visto em cada uma. A 5006 fica
de fora porque é do M6 simulado neste PC. Configurações: [`config/network.local.json`](config/network.local.json) (tudo no mesmo
PC, para a demo e os testes) e [`config/network.rede.json`](config/network.rede.json) (rede do grupo, saídas para M2 e M4 em
broadcast `10.132.160.255`, portas compartilhadas, M6 simulado escutando `0.0.0.0:5006`).

Ferramentas instaladas nesta máquina: Python 3.13.17 (usuário), Node.js 26.13.1 LTS em `%LOCALAPPDATA%\Programs\nodejs`
(zip oficial com SHA-256 conferido) e Git 2.56. Versões exatas das bibliotecas: [`requirements.lock.txt`](requirements.lock.txt)
e [`frontend/package-lock.json`](frontend/package-lock.json).

### Roteiro de demonstração

| Item do escopo | O que fazer na interface |
|---|---|
| ESC-01/02 gráficos por MU e descoberta | Aba **Medições RMS**. Com a demo no ar, rode `.venv\Scripts\python.exe -m simulators.m1_mu --ids g2-mu-099 --invalida-primeiro`: a MU nova aparece sozinha, com "vínculo pendente". |
| ESC-03 unifilar | Aba **Unifilar e comandos**: valores por fase junto de cada casa, qualidade e idade. |
| ESC-04/05 estados e comandos M6 | Clique numa chave → *Abrir…* → confirmar. Andamento: Enviado → Aceito → Estado observado (latências em ms). A corrente da carga vai a 0 A (modelo da bancada simulada). |
| M6 no formato TR-06 | `scripts\demo.ps1 -M6TR06`: Q1 vira um atuador TR-06. `pickup_F51 = 5` A na `g1-mu-001` → TRIP → Q1 aberta e **🔒 BLOQUEADA**; FECHAR é recusado até o fim da falta. |
| M6 externo | Aba **Unifilar**, cartão **Origem do M6**: informe o IP do atuador TR-06 de outro grupo, escolha *M6 externo* nas chaves que ele comanda e confirme. Sem reiniciar; as outras chaves seguem no simulador. Detalhes em [`docs/INTEGRACAO_M6_TR06.md`](docs/INTEGRACAO_M6_TR06.md). |
| Proteção M2 | Aba **Proteção**: `pickup_F51 = 25` para `g1-mu-003` → 100/11 reconhecido → em ~1,5 s 200/3 `INICIO_CURTO_51` liga o TRIP e o 200/1 faz o M6 simulado abrir Q3; *Fechar* Q3 fica recusado pelo M3 até o `FIM_EVENTO`. `pickup_F50 = 20` depois disso é barrado pela regra `pickup_F50 > pickup_F51`. |
| ESC-06 mapa CEP | Aba **Mapa de eventos**: alarmes de 50 casas, 1000 casas (63 partes) e 2 casas sobrepostas, e um evento que cresce até 18.533 casas (1.159 partes) e aparece agrupado em grade; retomadas parciais a cada 15 s, manifesto `SESSAO_CEP` a cada 10 s. |
| Falhas do M6 | `.venv\Scripts\python.exe -m simulators.m6_chaves --falha sem_ack` (ou `rejeitar`, `sem_estado`, `tardio`, `divergente`, `mudo`) no lugar do M6 da demo. |
| Diagnóstico | Aba **Diagnóstico**: balanço de recepção por endpoint, filas, rejeições por código, latência por ACK, memória, sockets; botão *Baixar evidência*. |

## Arquitetura (conforme o memorial)

```
UDP 5003 (SCTR-JSON, M2 por URI, EST_CHAVE, M1) ─┬─ demais ───────┐
                                                 └─ *_CEP → [processo dedicado: parse + montagem] ─(versões)─┐
UDP 5000 (M1 Heitor, broadcast) · 53013 (perfil em mA, loopback) ──┤→ perfis/validação → Coordenador (único dono do estado) → saída UDP: M6 5006, M4 5004, M2 5002
                                                                                         └→ API local HTTP/WebSocket 8000 → interface React
```

| Pasta | Conteúdo |
|---|---|
| `backend/domain` | Inventário/séries RMS, catálogo, chaves e comandos, proteção, eventos, parametrização 100/11, ciclo CEP |
| `backend/application` | Coordenador: filas limitadas por classe, contabilidade auditável, projeção M4, snapshot/deltas por revisão, latência por ACK |
| `backend/adapters` | JSON estrito, contrato SCTR-JSON 1.0, perfis M1/M2/mA, perfil CEP 0.5, adaptador CEP dedicado, UDP, API |
| `frontend/` | React 18 + ECharts (um gráfico por MU) + Leaflet (Canvas), servida pronta em `frontend/dist` |
| `simulators/` | M1 (canônico, Heitor, mA), M2 (proteção, 200/3, 200/4, 100/11, TRIP 101/1), M4 (validador e relatório de eventos), M5 (CEP demo e carga), M6 canônico (falhas injetáveis) e M6 no formato TR-06 |
| `config/` | Rede/limites, catálogo `demo-1`, área M3–M5, perfis, contorno municipal do IBGE com proveniência |
| `tests/` | 187 testes por requisito (domínio, API/WebSocket e rede entre processos) |
| `scripts/` | Instalação, build, demo, testes, relatório, ensaio de carga e perfil de CPU do CEP |

## Verificação e evidências

`scripts\testes.ps1` (Windows) ou `bash scripts/testes.sh` (Linux) gera `evidencias/relatorio-testes-*.md` com a matriz
VD/VI/VQ. Última execução (07/12/2026, Ubuntu, `evidencias/relatorio-testes-20261207-154805.md`):
**187 testes, 0 falhas**, cobrindo VD-01..06, VI-01..08 e VQ-01..05 (VQ-06 é verificado por inspeção deste pacote).
O ensaio VI-06 sobe o backend e o M6 simulado como processos reais e conclui o ciclo
comando → aceite → estado correlacionado por UDP, além de montar 1000 casas recebidas em ordem invertida sem enviar ACK ao M5.

### Prova antecipada de carga (`scripts/ensaio_carga.py`, 60 s de medição, loopback, mesma máquina)

AMD Ryzen 3 PRO 2200G (4 núcleos), 8 GB, Windows 11. Cliente WebSocket sintético (sem renderização de navegador).

| Cenário | Entrada no M3 | Latência local p50 / p95 / máx. | Versões CEP | Memória do backend |
|---|---|---|---|---|
| H8 + CEP 50 alarmes × 1000 casas | 163 msg/s + **3169 partes/s** | 106 / 191 / 231 ms | 3460 completas, **0 expiradas** em todo o ensaio, 0 rejeições | 74 MiB |
| H8 + CEP 100 alarmes (margem) | 164 msg/s + **6450 partes/s** | 104 / 201 / 233 ms | janela de 60 s: 6073 completas, **131 expiradas (2,1%)** | 89 MiB |
| H8 + CEP 2 × 20.000 casas (perfil 0.5, teto do M5) | 164 msg/s + **1980 partes/s** | 103 / 189 / 203 ms | 95 completas, 0 perdidas | 77 MiB |
| idem, com 0,1% de perda injetada | 164 msg/s + 1947 partes/s | 106 / 171 / 377 ms | 24 completas + 69 parciais, **0 perdidas** | 80 MiB |

Na margem de 100 alarmes, o gerador M5 (também em Python, ~60 Mbit/s de JSON) disputa os mesmos 4 núcleos.
Por isso, essa perda caracteriza o conjunto todo nesta máquina, e não só o M3. Com o M5 em outro computador, o ensaio
precisa ser repetido na LAN (IC-03). As expirações aparecem como degradação na interface e preservam o último estado completo.
Arquivos: `evidencias/ensaio_carga-*.json`.

Navegador real (aba aberta durante a demo): p95 de 204 ms, 201/201 revisões confirmadas. A meta do memorial é p95 ≤ 500 ms.
O ensaio de 30 min do VQ-02 ainda não foi executado; para isso, rode `scripts/ensaio_carga.py --duracao 1800 --alarmes 0`.

## Decisões tomadas na implementação

- **ADR-09 ativada (adaptador CEP em processo dedicado).** Num único processo, a margem de 100 alarmes perdia cerca de 30%
  dos datagramas no sistema operacional, por falta de CPU. O perfil mostrou ~106 µs por parte depois de duas otimizações
  (verificação de profundidade e finitude em uma passada; caminho rápido para coordenadas).
  Uma thread de dreno foi testada e descartada, porque a disputa do GIL piorava a recepção.
  Os resultados anteriores estão em `evidencias/historico_antes_adr09/`. Para operar sem o processo dedicado:
  `"m5_cep_isolation": "local"`.
- **Perfil CEP 0.5 (02/12/2026, acordado com o M5).** Até 20.000 casas por alarme, montagem por inatividade
  (1 s sem parte nova, máximo 5 s), versões incompletas aplicadas como parciais sem remover casas, recepção em `0.0.0.0`
  para broadcast. Registro da mudança: [`docs/INTEGRACAO_M5_CEP_v0_5.md`](docs/INTEGRACAO_M5_CEP_v0_5.md).
- **Ordem de aplicação CEP = ordem de admissão.** Um manifesto recebido depois de um alarme completo era aplicado antes dele.
  Isso deixava o alarme sem geometria até a sincronização seguinte. Encontrado no ensaio de rede, corrigido e coberto por teste.
- **Latência por cliente** conta só as revisões publicadas depois da conexão. O snapshot inicial mediria o tempo até a aba
  abrir, não o caminho de atualização.
- **Base cartográfica:** contorno municipal de Uberlândia (IBGE, API de malhas v3), salvo localmente com SHA-256 e proveniência.
  Ruas do OpenStreetMap são uma camada opcional, desligada por padrão.
- **Combinado com o M2 (05/12/2026, perfil `m2_uri_v0_2`):** retorno 100/11 = mesmo objeto com `reconhecimento: true`
  (valor aplicado); faixas de pickup/dial (0,1 a 1000 A; 0,01 a 10) com a regra `pickup_F50 > pickup_F51`; `tipo_curva`
  0 NI, 1 MI, 2 EI, 3 LI; `INICIO_CURTO_50/51` ligam o TRIP e `FIM_EVENTO` desliga; o M3 recusa FECHAR com TRIP ligado;
  mapa `idMU` 1..3 → `g1-mu-001..003` e `DJ-01..03` → Q1..Q3.

## Pendências para a integração real

Guia específico para o M2: [`docs/INTEGRACAO_M2.md`](docs/INTEGRACAO_M2.md). M6 no formato TR-06:
[`docs/INTEGRACAO_M6_TR06.md`](docs/INTEGRACAO_M6_TR06.md). Tabela de recursos URI: [`docs/IPSO_URI_M3.md`](docs/IPSO_URI_M3.md). Perfil CEP 0.5 com o M5:
[`docs/INTEGRACAO_M5_CEP_v0_5.md`](docs/INTEGRACAO_M5_CEP_v0_5.md).

| Condição | O que falta |
|---|---|
| IC-01 M1/M2 | Capturar amostras reais; configurar `m1_heitor.origins` (origem de rede → MU) e o `event_value_map` do 200/3 |
| IC-02 M4 | Relatório do M4 recebido na 5003 e mostrado na aba Eventos M4, com os dois gráficos pedidos no enunciado: acumulado no tempo (total e por condição, em degraus, com corte no reinício do M4) e barras por dispositivo, em vermelho onde há condição atendida agora; aviso de "M4 sem comunicação" após 1,5 s sem relatório (formato capturado na rede em 06/12/2026: `origem`, `seq`, `total_eventos`, `por_ied`, `condicoes`; `timestamp_ms` opcional desde o ensaio de 07/12). Falta confirmar com o Anderson que o IED usa a numeração idMU e o formato dos itens de `ieds_ativos`; do lado dele, ler o `supervisor_state` |
| IC-03/04 M5 | Ensaiar com o M5 do Gabriel na LAN (broadcast na 5003), medir rajadas reais e identificar o produtor em `m5_cep_producers` |
| IC-05 M6 | Contrato de retorno, idempotência e arbitragem com o dispositivo real; posição física ≠ feedback de software |
| IC-06 M2 | Faixas, codificação de curva e semântica do reconhecimento 100/11 |
| VQ-02 | Ensaio H8 de 30 min com navegador e registro do ambiente |

As entradas UDP do M3 (5003, que também recebe o CEP, e 5000 do M1) escutam em `0.0.0.0`; na primeira execução o
firewall do Windows pede permissão (libere para rede privada). Na rede do grupo, use `config/network.rede.json`
(`demo --rede`); para outra sub-rede, troque o broadcast em `routes`. O HTTP continua em loopback.
