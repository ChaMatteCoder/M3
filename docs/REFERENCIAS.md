# Referências do projeto

Só entram aqui fontes efetivamente consultadas. A lista formatada está na seção de referências do relatório técnico.

## 1. Disciplina

Página da disciplina: <https://alan.eng.br/grad/str/index.htm>. Sistemas Computacionais em Tempo Real, Prof. Alan Petrônio
Pinheiro, FEELT/UFU. Consultada em 14/11/2026.

| Documento | O que foi usado |
|---|---|
| [Sugestões de trabalhos de STR](https://alan.eng.br/grad/str/sugestao_trabalho_str.pdf) (v1.0, 2023) | definição do Módulo 3 (interface gráfica em tempo real, séries históricas por IED, eventos dos módulos 2, 4 e 5, orientação da ISA-101 "se possível"), entregáveis e quadro de avaliação |
| [Cronograma](https://alan.eng.br/grad/str/cronograma.pdf) (v1.2) | bibliografia e seções de leitura |

Bibliografia da disciplina usada no projeto:

- LAPLANTE, P. A.; OVASKA, S. J. *Real-Time Systems Design and Analysis: tools for the practitioner*. 4. ed. Wiley-IEEE
  Press, 2012. Seções 1.1, 1.2 e 3.1 a 3.3 (fundamentos de sistemas de tempo real, núcleos e escalonamento).

O texto das normas ISA-101 e IEEE 830 não foi consultado; a interface segue apenas a orientação geral do enunciado.

## 2. Documentos do grupo

| Documento | Uso |
|---|---|
| MEM-M3-001 rev. 2.0, memorial de engenharia do M3 (31/10/2026), [PDF](memorial/Memorial_Engenharia_Modulo3_v2_0.pdf) | requisitos (M3-RF, M3-RI, M3-RQ), casos de verificação (VD, VI, VQ), ADR-01 a 09, contratos |
| DT-SCTR-01 rev. 1.0, documento técnico de arquitetura e interfaces do sistema (08/12/2026, responsável Anderson, M4) | máquinas de estado dos módulos e não conformidades NC-01 a NC-12 |
| Reporte técnico TR-06, atuador de chave em ESP32 (outro grupo da disciplina) | formato `CMD_CHAVE` e `EST_CHAVE` (URI 103/1, 103/2 e 101/1) |

## 3. Normas e documentação técnica

| Tema | Fonte |
|---|---|
| WebSocket no backend | FastAPI, *WebSockets*: <https://fastapi.tiangolo.com/advanced/websockets/> |
| Um único worker com estado em memória | FastAPI, *Deployments Concepts*: <https://fastapi.tiangolo.com/deployment/concepts/> |
| Recepção de datagramas | Python, *asyncio: Transports and Protocols*: <https://docs.python.org/3.12/library/asyncio-protocol.html> |
| Relógio para prazos e idades | Python, *time.monotonic*: <https://docs.python.org/3.12/library/time.html#time.monotonic> |
| Formato JSON | IETF RFC 8259: <https://www.rfc-editor.org/info/rfc8259> |
| Validação de mensagens | JSON Schema, Draft 2020-12: <https://json-schema.org/draft/2020-12> |
| Horários | IETF RFC 3339: <https://www.rfc-editor.org/info/rfc3339> |
| Uso de UDP (perda, ordem, tamanho) | IETF RFC 8085: <https://www.rfc-editor.org/info/rfc8085> |
| Geometria do mapa | IETF RFC 7946 (GeoJSON): <https://www.rfc-editor.org/info/rfc7946> |
| Gráficos com atualização contínua | Apache ECharts, *Dynamic Data*: <https://echarts.apache.org/handbook/en/how-to/data/dynamic-data/> |
| Mapa | Leaflet: <https://leafletjs.com/> |
| Contorno municipal | IBGE, API de malhas geográficas v3: <https://servicodados.ibge.gov.br/api/docs/malhas?versao=3> (cópia local em `config/geo/`, com proveniência) |
| Linguagem visual da interface | IBM Carbon Design System: <https://carbondesignsystem.com/> |

## 4. Versões em uso (0.1.0)

Python 3.12 (Ubuntu) e 3.13 (Windows) · FastAPI 0.163.1 · Uvicorn 0.54.0 · websockets 16.1.1 · pytest 9.2.0 ·
jsonschema 4.26.0 · React 18.3.1 · ECharts 5.5.1 · Leaflet 1.9.4 · Vite 5.4.11.

Versões exatas e transitivas: [`requirements.lock.txt`](../requirements.lock.txt) e
[`frontend/package-lock.json`](../frontend/package-lock.json). O primeiro build (14/11/2026) usava React 19, ECharts 6 e
Vite 8; na versão de 17/11 a interface passou para as versões acima.
