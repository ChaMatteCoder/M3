# Referências do projeto

Só entram aqui fontes efetivamente consultadas. Cada item diz onde foi lido e quando.

## 1. Disciplina (site do professor, lido em 14/11/2026)

Página da disciplina: https://alan.eng.br/grad/str/index.htm — "Sistemas Computacionais em
Tempo Real", Prof. Alan Petrônio Pinheiro, FEELT/UFU, Engenharia de Computação.

| Documento | O que foi usado |
|---|---|
| [Sugestões de trabalhos de STR](https://alan.eng.br/grad/str/sugestao_trabalho_str.pdf) (v1.0, 2023) | Definição do Módulo 3 (interface gráfica em tempo real, séries históricas por IED, eventos dos módulos 2, 4 e 5; "se possível" seguir a ISA-101), entregáveis e quadro de avaliação |
| [Cronograma](https://alan.eng.br/grad/str/cronograma.pdf) (v1.2, 6/mar/2024) | Bibliografia da disciplina e seções de leitura |

Bibliografia indicada no cronograma (o documento grafa "Runges" no item 2 e informa
"3ª edição, 2012" para ele; conferir a edição no exemplar antes de citar no relatório):

1. Laplante, P.; Ovaska, S. *Real-time systems design and analysis – tools for the practitioner*. Wiley, 4ª ed., 2012. Seções indicadas: 1.1, 1.2, 2.1.1, 3.1, 3.2, 3.3.4, 3.3.7, 4.1, 4.4, 4.5, 4.7, 5.1–5.2.2, 5.4, 5.7.
2. Rauber, T.; Rünger, G. *Parallel programming for multicore and cluster systems*. Springer.
3. Schmidt, B. et al. *Parallel programming concepts and practice*. Morgan Kaufmann, 2018.
4. Dubois, M. *Parallel Computer Organization and Design*. Cambridge, 2018.

Não lidos nesta etapa (disponíveis na mesma página): slides dos capítulos 1 a 6, práticas 1 a 3,
lista de atividades e `modelo_requisitos.zip`. O texto das normas ISA-101 e IEEE 830 também
não foi consultado; a interface apenas segue a orientação geral do enunciado.

## 2. Memorial MEM-M3-001 rev. 2.0 (31/10/2026)

Fonte dos requisitos (M3-RF/RI/RQ), casos de verificação (VD/VI/VQ), decisões (ADR-01 a 08),
limites e contratos. A lista completa de referências está na seção "Referências" do
[memorial](memorial/Memorial_Engenharia_Modulo3_v2_0.pdf). As usadas diretamente no código desta base:

| Tema | Fonte oficial |
|---|---|
| WebSocket no backend | FastAPI, *WebSockets* — https://fastapi.tiangolo.com/advanced/websockets/ |
| Um único worker com estado em memória | FastAPI, *Deployments Concepts* — https://fastapi.tiangolo.com/deployment/concepts/ |
| Recepção de datagramas | Python, *asyncio: Transports and Protocols* — https://docs.python.org/3.12/library/asyncio-protocol.html |
| Relógio para idades e expiração | Python, *time.monotonic* — https://docs.python.org/3.12/library/time.html#time.monotonic |
| Formato JSON | IETF RFC 8259 — https://www.rfc-editor.org/info/rfc8259/ |
| Validação de mensagens | JSON Schema, Draft 2020-12 — https://json-schema.org/draft/2020-12 |
| Horários | IETF RFC 3339 — https://www.rfc-editor.org/info/rfc3339/ |
| Uso de UDP (perda, ordem, tamanho) | IETF RFC 8085 — https://www.rfc-editor.org/info/rfc8085/ |
| Atualização dinâmica de gráficos | Apache ECharts, *Dynamic Data* — https://echarts.apache.org/handbook/en/how-to/data/dynamic-data/ |

Para as próximas etapas o memorial já indica: Leaflet/GeoJSON e RFC 7946 (mapa), API de malhas
do IBGE (base cartográfica), `SO_RCVBUF` no Windows (perfil CEP).

## 3. Versões do primeiro build (14/11/2026)

Python 3.14.7 · FastAPI 0.163.0 · Uvicorn 0.54.0 · jsonschema 4.26.0 · pytest 9.2.0 ·
Node 24.21.0 · React 19.3 · ECharts 6.1 · Vite 8.3 · TypeScript 7.0.
Versões exatas e transitivas: `requirements.lock.txt` e `frontend/package-lock.json`.
O memorial cita a documentação do Python 3.12; o build usa 3.14, e as APIs utilizadas
(`asyncio`, `time.monotonic`, `json`) foram exercitadas pelos testes nessa versão.
Licenças das dependências ainda não foram registradas.
