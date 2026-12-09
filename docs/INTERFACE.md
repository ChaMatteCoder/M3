# Interface do operador

A interface é uma aplicação React servida pelo próprio backend (`frontend/dist`), só em `127.0.0.1:8000`. O enunciado
pede, "se possível", a orientação da ISA-101 para IHM. O texto da norma não foi consultado; a interface segue a
orientação geral: o normal aparece discreto, e a cor forte fica reservada para o que pede atenção. A seção 7 do relatório
técnico discute as escolhas.

## Princípios

- **Estado nunca só por cor.** Posição, qualidade, sincronização e proteção aparecem com texto e ícone, além da cor.
  Verde indica operação normal ou confirmação; âmbar, dado antigo ou pendente; vermelho, rejeição, falha ou proteção
  ativa.
- **Posição, qualidade e comando são coisas diferentes.** A posição da chave só muda na tela com um estado informado pelo
  M6. O pedido do operador aparece à parte, com o andamento Enviado → Aceito → Estado observado.
- **A tela diz de onde vem o dado.** O retorno do M6 é identificado como simulado, de software ou de sensor. `0,0 A` é
  reservado para uma medição de zero; ausência de amostra e dado desatualizado têm indicação própria.
- **Sem sincronização, sem comando.** Se o canal com o backend cai, a tela mostra a idade do último estado e desabilita os
  comandos até ressincronizar.

## Linguagem visual

A referência visual é o IBM Carbon Design System: painéis planos, cantos retos, divisão por linhas finas e um único
acento de interação por tela. Do protótipo de tela do M5 vieram a barra de estado sempre visível e os controles com rótulo
direto.

| Elemento | Escolha |
|---|---|
| Estrutura | faixa de título compacta, navegação lateral, área de trabalho dividida por linhas de 1 px e barra de estado no rodapé (conexão, nó, sessão, revisão e hora) |
| Cores | fundo `#F7F6F0`, área de trabalho `#FFFEFA`, texto `#20271F`, divisórias `#C7CDBF`, acento oliva `#40583D` (`frontend/src/styles.css`) |
| Tipografia | fonte do sistema; números tabulares em correntes, horários e tabelas |
| Ícones | SVG próprios (`frontend/src/icons.jsx`), para não depender das fontes instaladas no computador |
| Modo apresentação | tema claro, letras maiores e contraste reforçado para projetor (`frontend/src/apresentacao.js`) |

## Vistas

| Vista | Conteúdo |
|---|---|
| Unifilar e comandos | diagrama gerado do catálogo, com barramento, chaves e cargas; corrente por fase, qualidade e idade junto de cada casa. Selecionar uma chave abre o cartão com a origem do retorno do M6, o destino, o bloqueio por trip e o histórico; *Abrir…* e *Fechar…* pedem confirmação. |
| Medições RMS | um gráfico por MU (ECharts), com descoberta automática, janela de tempo e a lista de MUs sem vínculo no catálogo. |
| Proteção e parâmetros | avisos e alarmes do M2 e formulário 100/11, com reconhecimento, divergência ou ausência de confirmação na própria solicitação. |
| Eventos M4 | indicadores, total acumulado no tempo por condição e barras por dispositivo, em vermelho onde a condição está ativa. |
| Mapa de eventos | contorno de Uberlândia (IBGE), alarmes CEP desenhados em Canvas (Leaflet), contagem por alarme, agrupamento em grade, estados de sessão e versão parcial. |
| Diagnóstico | recepção por porta, filas, rejeições, latência, memória, sockets, saídas e diário; botão *Baixar evidência*. |

Código: [`App.jsx`](../frontend/src/App.jsx), componentes em [`frontend/src/components/`](../frontend/src/components/).
