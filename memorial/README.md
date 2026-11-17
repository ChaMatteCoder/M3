# Memorial de engenharia do Módulo 3

MEM-M3-001 — revisão 2.0 — 31/10/2026.
Autor: Matheus da Silva Fernandes.

## Conteúdo

Projeto de engenharia de um supervisório com gráficos RMS por MU, descoberta
dinâmica, unifilar, estados e comandos M6 e mapa de alarmes CEP.
Inclui requisitos, arquitetura, contratos, dimensionamento e plano de verificação.
O software do produto e seus ensaios integram a etapa de implementação.

## Compilar no Overleaf

Importar este ZIP como Upload Project, selecionar main.tex e usar pdfLaTeX.
Manter as pastas e compilar até resolver sumário e referências.
Não são necessários Biber, shell-escape ou execução de Python para compilar:
os valores de dimensionamento já acompanham os fontes.

## Reproduzir análises e verificações estáticas

    python -m pip install "jsonschema>=4.18,<5"
    python contratos/tools/gerar_dados.py
    python contratos/tools/validar_contratos.py
    python tools/calcular.py
    python tools/analisar_integracao.py
    python tools/verificar_integracao_final.py
    latexmk -pdf -interaction=nonstopmode -halt-on-error main.tex

Os scripts validam especificações e exemplos e reproduzem as contas.
Não iniciam o supervisório, a rede UDP ou um atuador.

## Organização

- secoes/: texto técnico do memorial.
- contratos/: schemas, exemplos, perfis, configurações e validação estática.
- calculos/: parâmetros, resultados, registro de integração e verificação documental.
- tools/: dimensionamento RMS e análise CEP reproduzíveis.

## Integração e capacidade

JSON é a base de intercâmbio. O perfil CEP M5–M3 mantém a estrutura de mensagens e utiliza entrega sem ACK; o contrato
canônico define a interface de referência para fontes controladas. Os formatos
externos M1/M2 possuem seus próprios perfis, sem obrigar os produtores a
adotar o envelope interno.
CEP: até 50 alarmes no cenário informado e margem de projeto para 100;
até 1.000 casas/alarme e uma atualização/s por alarme.
Os valores de 3.150/6.300 partes/s usam a referência de 63 partes por atualização.
Bytes reais, taxas e capacidade devem ser qualificados experimentalmente.

Há 24 requisitos e 20 casos de verificação de produto planejados.
As 33 checagens estáticas canônicas e as análises offline CEP possuem alcance
documental, distinto dos ensaios do produto. As condições IC-01 a IC-06
organizam a qualificação das interfaces externas.

## Perfil CEP 0.4

LAN cabeada com switch, UDP broadcast na porta 53005, sem ACK CEP ou reenvios.
Prazo de montagem M3 de 1 s desde a primeira parte válida. Solicitação de
SO_RCVBUF de 4 MiB; mínimo efetivo de projeto de 256 KiB, a verificar no Windows.
A expiração preserva o último estado completo; não encerra alarmes.
Alarmes adicionais podem ter menos de 50 casas e regiões sobrepostas.
Estados completos e manifestos SESSAO_CEP a cada 10 s permitem
ressincronização quando recebidos. Ausências e versões usam marcas de sequência;
10 s não é garantia de recuperação sob perdas sucessivas. Sem sincronização por
25 s, a qualidade degrada sem apagar alarmes pelo silêncio. A telemetria de 30000 pacotes/s interna
ao M5 não integra o tráfego de entrada do M3.

## Modelos de comportamento e perfis dos colegas

As figuras são vetoriais e editáveis em diagramas/ (TikZ). Incluem relações
entre módulos, estados de serviço, MU, comando, montagem CEP, alarme e UI,
e fluxo de recepção. A lista de figuras é gerada automaticamente.
Os perfis M1/M2 mapeiam os formatos dos documentos fornecidos em 31/10/2026.
O contador M1 não é presumido UTC; os recursos 200/3 e 200/4 são tratados
separadamente. A solicitação M3–M2 100/11 possui validação e indicação de
reconhecimento, sem equivaler à prova de aplicação do parâmetro.
As condições técnicas não definidas pelo produtor ficam explícitas em IC-01/06.
