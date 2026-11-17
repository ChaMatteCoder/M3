# Especificações de comunicação do Módulo 3

O contrato canônico está em Contrato_SCTR_JSON_v1_0.md.
Seu uso entre implementações é qualificado por interface e versão.
O perfil CEP M5–M3 possui enquadramento próprio, descrito em
Integracao_M5_CEP_v0_4.md e profiles/m5_cep_v0_4.json.

Especificação canônica: schemas/messages.schema.json.
Exemplos: examples/ e examples_external/.
Exemplos CEP: examples_cep/; mensagens lógicas completas representam o
estado remontado, não um datagrama de dezenas de quilobytes.

Executar na raiz do projeto:

    python contratos/tools/gerar_dados.py
    python contratos/tools/validar_contratos.py

Esses procedimentos geram e validam dados de especificação, sem iniciar rede.
A configuração local utiliza portas distintas e loopback. A integração LAN
exige configurar os destinos e o broadcast conforme o perfil correspondente.
As metas de recursos e desempenho são hipóteses a verificar no produto.
