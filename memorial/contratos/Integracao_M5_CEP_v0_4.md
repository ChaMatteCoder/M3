# Perfil CEP M5 -> M3, revisão 0.4

## Transporte e enquadramento

JSON UTF-8 por UDP IPv4 broadcast na porta 53005, em LAN Ethernet cabeada
com switch. Mantêm-se tipos, campos, idSessao, numMsg e partes da interface.
Não há ACK_CEP, espera de confirmação ou retransmissão CEP.
Esta regra pertence à interface M5–M3; os contratos de comando M6 e de
instrumentação da interface local têm semântica independente.

Cada parte de ALARME_CEP ou ATUALIZACAO_CEP repete os metadados do alarme
e contém seu subconjunto correspondente de idsCasas e casas. A numeração
parte começa em 1. INICIO_SESSAO_CEP e FIM_ALARME_CEP usam parte=1 e
totalPartes=1. O alvo de 1.200 bytes inclui o JSON inteiro em UTF-8;
16 casas por parte é estimativa e não substitui a medição de bytes.

## Montagem e perdas

Decisão de projeto M3: prazo configurável de 1 segundo desde a primeira
parte válida observada para uma identidade, pelo relógio monotônico do receptor.
Partes repetidas não prorrogam o prazo. Somente versões completas e consistentes
são aplicadas. Partes de sessões/numMsg diferentes não são misturadas.

Ao vencer o prazo, descarta-se somente a montagem incompleta, registra-se o
diagnóstico e preserva-se o último estado completo. Não se apaga o alarme por
falta de partes nem se interpreta silêncio como retomada elétrica. Uma nova
versão completa pode substituir a anterior. Partes tardias não reabrem uma
versão expirada dentro da retenção limitada de identidades.

O timeout de montagem é um temporizador da aplicação, distinto do timeout de
leitura do socket e do limite de idade visual de um alarme.

## Buffer e carga

Solicitar SO_RCVBUF de 4 MiB (4.194.304 bytes) e verificar o valor efetivo por
getsockopt. O mínimo de projeto é 256 KiB (262.144 bytes). Registrar solicitação,
valor retornado, sistema e resultados de rajada; valor insuficiente é condição
de capacidade a tratar. Esses números não comprovam ausência de perda.

O buffer do socket pertence ao sistema operacional e não é o buffer de uma
chamada recvfrom nem o armazenamento de remontagem. Drenar o socket sem esperar
renderização. Usar filas limitadas e medir descarte, ocupação e custo de parsing.

No referencial de 63 partes com até 1.200 bytes, são 75.600 bytes de JSON por
alarme de mil casas, além de cabeçalhos e estruturas do sistema operacional.
Com 50/100 atualizações por segundo são 3.150/6.300 partes/s. Não somar os
300.000 pacotes a cada 10 s internos ao M5: essa carga não é enviada ao M3.
As rajadas adicionais de ALARME/FIM e a distribuição temporal das partes
integram a qualificação IC-03.

## Alarmes e ciclo de vida

Áreas com mais de mil casas são divididas em alarmes com idAlarme distintos.
Alarmes adicionais podem ter de 1 a 49 casas. Áreas podem ser adjacentes ou
sobrepostas; preservar cada ocorrência e seus vínculos. Encerrar uma ocorrência
não remove a participação da mesma casa em outra ainda ativa.

INICIO repetido da sessão ativa não apaga alarmes nem produz resposta.
Uma primeira mensagem completa, válida e vinculada ao produtor pode admitir a
sessão mesmo sem INICIO. Partes isoladas não substituem a sessão ativa.
Sessões substituídas são mantidas em registro limitado para rejeitar retorno
atrasado conhecido. UUIDs não ordenam sessões desconhecidas e a retenção não
comprova cronologia ilimitada, inclusive após reinício do receptor.

A cada 10 s configuráveis, M5 envia ATUALIZACAO_CEP completa para cada alarme
que não mudou no intervalo, com numMsg novo. Envia também SESSAO_CEP com
idSessao, numMsg, idsAlarmesAtivos e timestamp, inclusive com lista vazia.
SESSAO_CEP é um JSON de datagrama único; o exemplo acordado não exige parte
e totalPartes. O receptor verifica limite de 1400 bytes para esse controle;
as partes de alarmes continuam limitadas a 1200 bytes. Medir a MTU real.

numMsg é comparado dentro da sessão e o produtor deve capturar a lista ativa
coerentemente com sua versão. Manifesto antigo não substitui manifesto novo.
Uma ausência só encerra a ocorrência local quando sua última versão não é
mais nova que o manifesto. Uma mensagem anterior ao último manifesto não
reabre um ID ausente dele. IDs presentes sem geometria ficam pendentes de
estado completo, sem coordenadas inventadas. Encerramento por sincronização
não informa, por si só, a causa elétrica do término.

A periodicidade de 10 s não garante recuperação nesse prazo: perda do próximo
controle ou de uma parte do próximo estado pode adiar a convergência.
Após 25 s sem nova sincronização válida, parâmetro local de projeto, indicar
qualidade degradada e preservar o último estado. Silêncio não apaga alarmes.

regra=0 indica parada do M5; regra=2 indica encerramento por retomadas declaradas.
O valor em retomada parcial exige qualificação. qtdPacotes inclui pacotes de
queda repetidos e não é contagem de casas, partes ou perdas da LAN.

## Apresentação e comprovação

O recorte de demonstração permanece em config/area.demo.m3_m5.json.
Todos os alarmes são acessíveis em visão geral e detalhes versionados/paginados.
O receptor é dimensionado para 50 alarmes, com margem para 100; capacidade real
e recuperação de perdas são qualificadas por ensaio.

Exemplos e tools/analisar_integracao.py são artefatos de análise offline.
Não representam receptor UDP, mapa ou produto já implementados.
