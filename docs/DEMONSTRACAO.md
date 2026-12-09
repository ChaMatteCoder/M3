# Roteiro de demonstração

Com a demonstração local no ar (`bash scripts/demo.sh` no Linux, `scripts\demo.ps1` no Windows), a interface abre em
<http://127.0.0.1:8000/>. Todos os módulos externos são simulados, cada um no seu processo. Nos comandos abaixo, `python`
é o interpretador do ambiente virtual: `.venv/bin/python` no Linux e `.venv\Scripts\python.exe` no Windows.

| Item do escopo | O que fazer |
|---|---|
| ESC-01/02, gráficos por MU e descoberta | Aba **Medições RMS**. Rode `python -m simulators.m1_mu --ids g2-mu-099 --invalida-primeiro`: a MU nova aparece sozinha, com "vínculo pendente". |
| ESC-03, unifilar | Aba **Unifilar e comandos**: corrente por fase junto de cada casa, com qualidade e idade da medição. |
| ESC-04/05, estados e comandos do M6 | Clique numa chave → *Abrir…* → confirmar. O cartão mostra Enviado → Aceito → Estado observado, com as latências em ms. A corrente da carga vai a 0 A no modelo da bancada simulada. |
| M6 no formato TR-06 | `demo.sh --m6-tr06` (ou `demo.ps1 -M6TR06`): a chave Q1 passa a ser um atuador TR-06. Com `pickup_F51 = 5` A na `g1-mu-001`, o M2 simulado dá TRIP, Q1 abre e fica bloqueada; FECHAR é recusado até o fim da falta. |
| M6 externo | Aba **Unifilar**, cartão **Origem do M6**: informe o IP de um atuador TR-06, escolha *M6 externo* nas chaves que ele comanda e confirme. Não é preciso reiniciar. Ver [INTEGRACAO_M6_TR06.md](INTEGRACAO_M6_TR06.md). |
| Proteção do M2 | Aba **Proteção**: `pickup_F51 = 25` para `g1-mu-003` → 100/11 reconhecido → em cerca de 1,5 s o 200/3 `INICIO_CURTO_51` liga o TRIP, e o 200/1 faz o M6 simulado abrir Q3. FECHAR Q3 fica recusado até o `FIM_EVENTO`. Um `pickup_F50 = 20` depois disso é barrado pela regra `pickup_F50 > pickup_F51`. |
| ESC-06, mapa CEP | Aba **Mapa de eventos**: alarmes de 50 e de 1.000 casas, dois alarmes sobrepostos e um evento que cresce até 18.533 casas, desenhado em grade. Retomadas parciais a cada 15 s e manifesto `SESSAO_CEP` a cada 10 s. |
| Eventos do M4 | Aba **Eventos M4**: total acumulado no tempo, por condição, e barras por dispositivo. Após 1,5 s sem relatório, aparece "M4 sem comunicação". |
| Falhas do M6 | `python -m simulators.m6_chaves --falha sem_ack` no lugar do M6 da demonstração. Outros modos: `rejeitar`, `sem_estado`, `tardio`, `divergente`, `mudo`. |
| Diagnóstico | Aba **Diagnóstico**: recepção por porta, filas, rejeições por código, latência por ACK, memória e sockets. O botão *Baixar evidência* exporta tudo em JSON. |

Opções do `demo.sh`: `--rede`, `--broadcast <endereço>`, `--sem-cep`, `--sem-m1`, `--sem-m2`, `--sem-m4`, `--m6-tr06`,
`--mus <n>`, `--hz <n>`, `--sem-navegador`. Os registros de cada simulador ficam em `evidencias/demo/` (fora do git).
