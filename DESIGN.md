# Supervisório M3

Abra a demonstração pelo **unifilar**. Em uma olhada, quem apresenta deve conseguir mostrar as três casas, a posição de cada chave e a corrente por fase. Se houver uma manobra, o mesmo quadro mostra o pedido e o estado que o M6 informou.

## Leitura do projeto

O M3 reúne quatro entradas. O M1 envia corrente RMS das unidades de medição (MUs). O M2 envia avisos de proteção e reconhece solicitações de parâmetros. O M5 envia alarmes geográficos e suas atualizações. O M6 informa a posição das chaves e responde aos comandos de abertura e fechamento. O coordenador Python consolida o estado, publica uma projeção para o M4 e atualiza a interface React por HTTP e WebSocket. A bancada documentada usa simuladores. [Arquitetura e roteiro](README.md) · [Requisitos do memorial](memorial/secoes/03_requisitos.tex)

A navegação lateral dá acesso às cinco áreas. O redesenho aproxima **chave, casa e corrente** no unifilar. A barra de estado mostra conexão, nó, sessão, revisão e hora local. Destino, protocolo e correlação do retorno ficam nos detalhes da chave.

## Linguagem visual

A referência é a análise de IBM/Carbon do Awesome DESIGN.md. Foram aproveitados os painéis planos, os cantos retos, a divisão por linhas finas e um acento de interação por tela. Do print do Módulo 5 vêm a barra de estado visível, os controles com rótulo direto e as tabelas simples. O unifilar e a leitura por fase são a identidade do M3. [Análise de IBM/Carbon no Awesome DESIGN.md](https://github.com/VoltAgent/awesome-design-md/blob/dd50aa80080529ed23ef8e5a908e3fbd298ce625/design-md/ibm/DESIGN.md)

| Elemento | Direção |
| --- | --- |
| Estrutura | Faixa de título compacta, navegação lateral, área de trabalho dividida por linhas de 1 px e rodapé de estado contínuo. |
| Superfícies | Fundo quente `#F7F6F0`, área de trabalho `#FFFEFA`, texto principal `#20271F` e divisórias `#C7CDBF`. |
| Acento | Oliva `#40583D` para navegação, foco de trabalho e seleção. As cores de proteção e qualidade têm rótulos próprios. |
| Tipografia | Segoe UI ou fonte do sistema. Use 24–28 px para o título da vista e 14–16 px para dados e controles. Use números tabulares para correntes, horários e tabelas. |
| Controles | Botões retangulares de 32–36 px de altura, rótulos em português e foco de teclado visível. Margens base de 16 a 24 px e cantos de 0 a 2 px. |
| Estado | Texto e símbolo para posições, qualidade, sincronização e proteção. Verde indica operação ou confirmação, âmbar indica dado antigo ou pendente e vermelho sinaliza rejeição, falha ou proteção ativa. |

Use fundos opacos, espaçamento e bordas para hierarquia. A identidade de desktop vem da navegação lateral, dos painéis encaixados e da barra de estado.

## Funções a preservar

| Vista | Apresentação proposta e funções existentes |
| --- | --- |
| Unifilar e comandos | Diagrama a partir do catálogo com barramento, chaves e cargas. Corrente por fase, qualidade e idade perto da casa. Selecionar uma chave abre o painel com origem do retorno do M6, destino, bloqueio e histórico. **Abrir…** e **Fechar…** levam à confirmação da ação e da chave. |
| Medições RMS | Navegação por casa ou MU, lista de filtros e gráficos por unidade. Preserve a descoberta automática, a janela de tempo, os dados de recepção e a seção de MUs sem vínculo. Diferencie as fases com cor, traço e legenda. |
| Mapa de eventos | Recorte de demonstração de Uberlândia, lista de alarmes ativos, foco por alarme, exibição de casas e agrupamento em grade. Preserve eventos canônicos, histórico de transições CEP, retomadas e os estados de sessão, geometria pendente e versão parcial. |
| Proteção e parâmetros | Avisos de proteção, recursos do M2 e formulário de parâmetros 100/11. Mostre o reconhecimento, a divergência e a ausência de confirmação na própria área da solicitação. |
| Diagnóstico | Recepção por endpoint, filas, rejeições, latência, recursos, saídas e diário. Mantenha o acesso a **Baixar evidência**. |

- **Comandos.** Mostre o andamento **Enviado → Aceito → Estado observado** e os estados de rejeição ou retorno ausente. A posição só muda na tela com o relato aplicável do M6. Identifique se o retorno é simulado, de software ou de sensor.
- **Dados e conexão.** Reserve `0,0 A` para uma medição de zero. Identifique ausência de amostra, perda de atualidade e retorno tardio. Ao perder a sincronização, sinalize a idade do último estado e torne os comandos indisponíveis até a recuperação.
- **Mapa.** Mostre a contagem por alarme, pois uma casa pode aparecer em mais de um. Preserve o contorno municipal local do IBGE e a camada opcional de ruas. A geometria dos estudos visuais é ilustrativa.

[Interface atual](frontend/src/App.jsx) · [Ciclo de comandos](frontend/src/components/Supervisao.jsx) · [Integração CEP](docs/INTEGRACAO_M5_CEP_v0_5.md)

## Direção escolhida

Foram estudadas três direções: **Explorador da rede**, **Mesa de operação** e **Mapa de ocorrências**. O **Explorador da rede** define a paleta, a navegação lateral e a leitura das medições. A **Mesa de operação** define a composição do Unifilar, com o diagrama à esquerda e o detalhe da chave à direita.

Para apresentar, selecione a Q3 no diagrama e acompanhe a abertura pela última solicitação. As três fases da Casa 3 chegam a zero na bancada simulada. Em Medições RMS, o gráfico individual marca no tempo a mudança de posição informada pelo M6 enquanto ela estiver na janela de exibição. O botão **Ver no unifilar** volta à mesma chave.
