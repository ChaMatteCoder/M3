# Rede do grupo

## Tabela de portas

Tabela decidida pelo grupo em 06/12/2026. Cada módulo escuta na própria porta, e quem envia manda para a porta de quem
recebe.

| Porta | Quem escuta | O que chega |
|---|---|---|
| 5000 | todos (M2, M3, M4) | medições do M1, 99/1 e 99/2, em broadcast |
| 5001 | M1 | 100/10 do M2 |
| 5002 | M2 | 100/11 do M3 |
| 5003 | M3 | 200/3 e 200/4 do M2, resposta do 100/11, CEP do M5, estado das chaves do M6, relatório do M4 |
| 5004 | M4 | estado publicado pelo M3, 200/3 do M2 |
| 5005 | M5 | — |
| 5006 | M6 (simulado no PC do M3) | comandos do M3, 200/1 e 200/2 do M2 |

O M3 recebe na 5000 e na 5003. Na 5003, os datagramas CEP (tipos `*_CEP`) são separados por um teste de bytes, sem parse,
e seguem para o processo dedicado ao CEP (ADR-09). O HTTP e o WebSocket da interface ficam só em `127.0.0.1:8000`.

## Escuta tolerante

No ensaio de 06/12/2026, pela ZeroTier, parte dos colegas publicava na própria porta: o relatório do M4 saía na 5004, e
as medições do M1, na 5001 e na 5002. Nada chegava à 5000 nem à 5003. O documento técnico do grupo (DT-SCTR-01) registra a
divergência como NC-01.

Para não depender da correção dos outros programas, o M3 passou a ouvir também a 5001, a 5002, a 5004 e a 5005, e trata o
que chega nelas como se tivesse chegado à 5003. A opção fica em `escuta_tolerante`, só em `config/network.rede.json`. Três
regras mantêm a contagem auditável:

- o eco dos broadcasts do próprio M3 (estado ao M4, 100/11 ao M2) é descartado antes da contagem;
- a mesma mensagem recebida por duas portas (mesmo IP e mesmos bytes em até 1 s) é tratada uma vez e contada como
  duplicada;
- uma porta já ocupada por outro programa no mesmo PC fica de fora, sem degradar o serviço.

No Diagnóstico, cada uma aparece como `tolerante:<porta>`, e o diário registra o primeiro IP visto em cada porta. A 5006
fica de fora porque é a do M6 simulado. Implementação: `backend/runtime.py` (`_guard`) e `backend/adapters/udp.py`
(`duplicate`). Testes com sockets reais: `tests/test_escuta_tolerante.py`.

## Configurações

| Arquivo | Uso |
|---|---|
| `config/network.local.json` | tudo no mesmo PC: demonstração com simuladores e testes |
| `config/network.rede.json` | rede do grupo: M1, M2, M4 e M5 reais, M6 simulado escutando `0.0.0.0:5006`, saídas para o M2 e o M4 em broadcast `10.132.160.255` (ZeroTier) |
| `config/network.rede.gerada.json` | gerado por `demo.sh --rede --broadcast <endereço>` para outra sub-rede; fica fora do git |

No switch do grupo (07/12 e 08/12), a sub-rede foi 192.168.0.0/24:

```bash
bash scripts/demo.sh --rede --broadcast 192.168.0.255
```

Antes de subir, convém desligar a Wi-Fi do PC do M3. Assim só a placa do cabo alcança as portas, e os broadcasts não saem
pela interface errada.

`udp_shared_ports: true` permite que outro módulo no mesmo computador também escute a 5000. Um broadcast chega a todos os
programas na porta; um unicast chega a um só.

## Firewall

- **Windows:** na primeira execução, o firewall pede permissão para as entradas UDP. Libere para rede privada.
- **Ubuntu:** o `ufw` vem desligado. Se estiver ligado: `sudo ufw allow 5000:5006/udp`. A 5000 e a 5003 vêm da tabela; a
  5001, a 5002, a 5004 e a 5005 são da escuta tolerante; a 5006 é do M6 simulado.
