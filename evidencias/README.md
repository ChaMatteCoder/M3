# Evidências

Arquivos gerados pelo próprio M3 (botão *Baixar evidência* na aba Diagnóstico, ou `GET /api/evidence`) e pelos scripts de
verificação. Os números do relatório técnico e de [docs/VERIFICACAO.md](../docs/VERIFICACAO.md) saem destes arquivos; o
apêndice C do relatório traz o prefixo do SHA-256 de cada um.

| Arquivo | Conteúdo |
|---|---|
| `apresentacao-20261208.json` | apresentação de 08/12 no switch do grupo: contadores por porta, latência, diário, rejeições e sockets |
| `apresentacao-20261208-snapshot.json` | estado ao fim da apresentação: registro do M2 em milissegundos, relatório do M4, MUs e chaves |
| `ensaio-switch-20261207.json` | ensaio de 07/12 no switch: recepção por porta, trips, 100/11, degradações do CEP |
| `ensaio-switch-20261207-m4.json` | sessão de 07/12 com o M4 corrigido |
| `relatorio-testes-*.md` | campanhas de testes automatizados (a mais recente é a de 08/12, com 190 testes) |
| `ensaio_carga-*.json` | ensaios de carga com `scripts/ensaio_carga.py` |
| `historico_antes_adr09/` | ensaios de carga de 17/11, antes do processo CEP dedicado |
| `historico_cep05/` | ensaio de 02/12 (2 alarmes × 20.000 casas, 0,1 % de perda), guardado como histórico do perfil CEP 0.5 |

Ficam fora do git os registros dos simuladores (`demo/*.log`) e os XML do pytest (`testes-*.xml`).
