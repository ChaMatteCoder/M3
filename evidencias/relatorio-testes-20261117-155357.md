# Relatório de verificação automatizada — M3

- Data: 2026-11-17T15:54:07
- Sistema: Windows-11-10.0.26200-SP0 · CPU: AMD64 Family 23 Model 17 Stepping 0, AuthenticAMD · Python 3.13.17
- Bibliotecas: fastapi 0.163.1, uvicorn 0.54.0, websockets 16.1.1, pytest 9.2.0, jsonschema 4.26.0
- Resultado: 106 passaram, 0 falharam, 0 pulados
- Alcance: entradas sintéticas e simuladores controlados (feedback M6 simulado). Não comprova integração
  com os módulos reais dos colegas, atuação física nem capacidade em LAN; esses ensaios são registrados à parte.

| Caso | Requisito | Testes | Resultado |
|---|---|---:|---|
| VD-01 | M3-RF-01/02 inventário e gráfico por MU | 2 | passou |
| VD-02 | M3-RF-03/04 incorporação automática | 3 | passou |
| VD-03 | M3-RF-05/06 unifilar e últimos valores | 1 | passou |
| VD-04 | M3-RF-07 estado das chaves M6 | 3 | passou |
| VD-05 | M3-RF-08 comandos de abertura/fechamento | 4 | passou |
| VD-06 | M3-RF-09/10 mapa de eventos M5 | 1 | passou |
| VI-01 | M3-RI-01 catálogo e vínculos | 2 | passou |
| VI-02 | M3-RI-02 perfis e modelo comum | 3 | passou |
| VI-03 | M3-RI-03 avisos do M2 | 2 | passou |
| VI-04 | M3-RI-04 saída M4 | 1 | passou |
| VI-05 | M3-RI-05 andamento de comandos | 2 | passou |
| VI-06 | M3-RI-06 simuladores e rede entre processos | 3 | passou |
| VI-07 | M3-RI-07 ciclo CEP | 13 | passou |
| VI-08 | M3-RI-08 parametrização 100/11 | 2 | passou |
| VQ-01 | M3-RQ-01 entradas inválidas | 43 | passou |
| VQ-02 | M3-RQ-02 latência local | 2 | passou |
| VQ-03 | M3-RQ-03 recursos finitos | 12 | passou |
| VQ-04 | M3-RQ-04 estados distintos | 1 | passou |
| VQ-05 | M3-RQ-05 natureza RMS, unidade e tempo | 1 | passou |
| VQ-06 | M3-RQ-06 pacote reproduzível | 0 | não automatizado nesta campanha |
| outros | apoio | 5 | passou |

## Detalhe por teste

### VD-01
- `test_vd01_tres_mus_com_graficos_proprios` — passou (0.00 s)
- `test_vd01_zero_e_medicao_valida_e_falhas_nao_criam_ponto` — passou (0.00 s)

### VD-02
- `test_vd02_nova_mu_incorporada_automaticamente_uma_unica_vez` — passou (0.00 s)
- `test_vd02_reinicio_do_emissor_nao_cria_outra_mu` — passou (0.01 s)
- `test_vd02_capacidade_de_mus_e_explicita` — passou (0.00 s)

### VD-03
- `test_vd03_unifilar_recebe_ultimo_valor_do_ativo_vinculado` — passou (0.01 s)

### VD-04
- `test_vd04_estado_das_chaves_distingue_desconhecido_atual_e_desatualizado` — passou (0.01 s)
- `test_vd04_origem_sem_vinculo_e_estado_atrasado_nao_substituem` — passou (0.00 s)
- `test_vd04_trip_nao_e_posicao` — passou (0.00 s)

### VD-05
- `test_vd05_pacote_de_comando_corresponde_a_chave_e_acao` — passou (0.01 s)
- `test_vd05_clique_repetido_e_bloqueios_nao_transmitem` — passou (0.00 s)
- `test_vd05_sucesso_exige_estado_correlacionado_compativel` — passou (0.01 s)
- `test_vd05_rejeicao_perda_de_retorno_e_estado_divergente` — passou (0.00 s)

### VD-06
- `test_vd06_evento_destaca_todos_os_ativos_localizaveis` — passou (0.00 s)

### VI-01
- `test_vi01_erros_de_catalogo_sao_erros_de_configuracao` — passou (0.01 s)
- `test_maquina_de_estados_do_servico_e_falha_de_configuracao` — passou (0.01 s)

### VI-02
- `test_vi02_mesma_medicao_em_dois_perfis_resulta_no_mesmo_estado_normalizado` — passou (0.01 s)
- `test_vi02_perfil_m1_achatado_identidade_por_origem_e_contador_bruto` — passou (0.00 s)
- `test_vi02_alias_configurado_vincula_origem_m1_ao_catalogo` — passou (0.01 s)

### VI-03
- `test_vi03_avisos_m2_repetido_mudanca_e_silencio` — passou (0.01 s)
- `test_vi03_recursos_m2_por_uri_sem_inventar_trip` — passou (0.00 s)

### VI-04
- `test_vi04_projecao_m4_valida_e_coerente_com_o_estado` — passou (0.01 s)

### VI-05
- `test_vi05_retornos_tardios_e_fora_de_ordem` — passou (0.01 s)
- `test_vi05_posicao_compativel_sem_correlacao_declara_causalidade_nao_comprovada` — passou (0.00 s)

### VI-06
- `test_vi06_caminho_completo_de_comando_entre_processos` — passou (3.91 s)
- `test_vi06_medicoes_udp_descoberta_e_saida_m4` — passou (0.22 s)
- `test_vi06_cep_sem_ack_e_montagem_em_rede` — passou (0.40 s)

### VI-07
- `test_passo1_atualizacao_substitui_o_conjunto_sem_acumular` — passou (0.01 s)
- `test_passo2_repeticao_ordem_e_conflito_sem_ack_cep` — passou (0.01 s)
- `test_passo3_fim_por_retomada_e_por_parada_e_casa_em_dois_alarmes` — passou (0.01 s)
- `test_passo4_mil_casas_ordem_invertida_duplicatas_e_parte_ausente` — passou (0.05 s)
- `test_passo7_expiracao_preserva_estado_e_rejeita_versao_tardia` — passou (0.01 s)
- `test_passo5_entradas_invalidas_preservam_ultimo_estado` — passou (0.04 s)
- `test_passo6_reinicio_de_sessao_e_origens_independentes` — passou (0.01 s)
- `test_passo6_duas_origens_configuradas_nao_se_misturam` — passou (0.00 s)
- `test_passos_8_10_11_oraculo_de_manifesto_e_sequencia` — passou (0.01 s)
- `test_passo8_alarme_adicional_sobreposto_e_fixtures_do_memorial` — passou (0.01 s)
- `test_manifesto_admitido_depois_do_alarme_e_aplicado_depois` — passou (0.01 s)
- `test_detalhe_paginado_versionado_e_limites_de_bytes` — passou (0.04 s)
- `test_capacidade_de_alarmes_ativos_e_explicita` — passou (0.00 s)

### VI-08
- `test_vi08_parametrizacao_100_11_destino_campo_e_valor` — passou (0.00 s)
- `test_vi08_resposta_divergente_ausencia_e_retorno_tardio` — passou (0.00 s)

### VQ-01
- `test_fixtures_canonicas_validas[01_measurement.json]` — passou (0.00 s)
- `test_fixtures_canonicas_validas[02_protection.json]` — passou (0.01 s)
- `test_fixtures_canonicas_validas[03_geographic_event.json]` — passou (0.00 s)
- `test_fixtures_canonicas_validas[04_switch_state_initial.json]` — passou (0.00 s)
- `test_fixtures_canonicas_validas[05_command_open.json]` — passou (0.00 s)
- `test_fixtures_canonicas_validas[06_command_ack.json]` — passou (0.00 s)
- `test_fixtures_canonicas_validas[07_switch_state_after_command.json]` — passou (0.00 s)
- `test_fixtures_canonicas_validas[08_supervisor_state.json]` — passou (0.00 s)
- `test_fixtures_canonicas_validas[09_new_mu_without_clock.json]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[unsupported_version]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[numeric_version]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[unsupported_type]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[source_role_mismatch]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[timestamp_without_offset]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[invalid_calendar_date]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[unknown_offset]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[duplicate_channel]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[negative_rms]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[boolean_as_number]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[wrong_canonical_unit]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[instantaneous_as_rms]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[unknown_extra_field]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[extra_field_in_data]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[negative_sequence]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[missing_mu_id]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[empty_samples]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[four_samples]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[duplicate_affected_id]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[too_many_affected]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[toggle_not_supported]` — passou (0.00 s)
- `test_casos_negativos_rejeitados[rejected_ack_without_reason]` — passou (0.00 s)
- `test_sintaxe_invalida_rejeitada[{"a":1,"a":2}-chave_repetida]` — passou (0.00 s)
- `test_sintaxe_invalida_rejeitada[{"a":NaN}-numero_nao_finito]` — passou (0.00 s)
- `test_sintaxe_invalida_rejeitada[{"a":1e999}-numero_nao_finito]` — passou (0.00 s)
- `test_sintaxe_invalida_rejeitada[\xff-utf8_invalido]` — passou (0.00 s)
- `test_sintaxe_invalida_rejeitada[{"protocol":-json_invalido]` — passou (0.00 s)
- `test_sintaxe_invalida_rejeitada[raw5-tamanho_excedido]` — passou (0.00 s)
- `test_sintaxe_invalida_rejeitada[[1,2]-nao_objeto]` — passou (0.00 s)
- `test_sintaxe_invalida_rejeitada[{"a":[[[[[[[[[[[[[[[[[[[[]]]]]]]]]]]]]]]]]]]]}-profundidade_excedida]` — passou (0.00 s)
- `test_inteiro_como_float_integral_segue_o_schema` — passou (0.00 s)
- `test_fabrica_de_envelopes_gera_mensagens_validas` — passou (0.00 s)
- `test_vq01_entradas_invalidas_isoladas_e_validas_seguem` — passou (0.01 s)
- `test_vq01_mensagem_repetida_e_contada_como_duplicada` — passou (0.00 s)

### VQ-02
- `test_vq02_latencia_por_ack_no_mesmo_relogio_monotonico` — passou (0.00 s)
- `test_vq02_revisoes_anteriores_a_conexao_nao_entram_na_latencia` — passou (0.00 s)

### VQ-03
- `test_snapshot_inicial_delta_incremental_e_ack` — passou (0.12 s)
- `test_limite_de_dois_clientes` — passou (0.02 s)
- `test_comando_e_parametro_por_http` — passou (0.05 s)
- `test_origem_e_host_externos_sao_recusados` — passou (0.03 s)
- `test_cliente_lento_ressincroniza_em_vez_de_acumular` — passou (0.01 s)
- `test_delta_acima_do_limite_nao_e_truncado` — passou (0.00 s)
- `test_vq03_fila_de_telemetria_descarta_a_mais_antiga_e_sinaliza` — passou (0.05 s)
- `test_vq03_telemetria_velha_na_fila_e_descartada_com_contador` — passou (0.00 s)
- `test_vq03_filas_de_eventos_e_controle_rejeitam_com_diagnostico` — passou (0.01 s)
- `test_vq03_historico_limitado_a_janela_e_cadencia_urgente_projetada` — passou (0.30 s)
- `test_vq03_snapshots_cep_pendentes_tem_limite_e_perda_diagnosticada` — passou (0.01 s)
- `test_vq03_limites_de_retencao_de_comandos_e_eventos` — passou (0.01 s)

### VQ-04
- `test_vq04_estados_distintos_na_projecao_da_interface` — passou (0.00 s)

### VQ-05
- `test_vq05_conversao_declarada_e_grandeza_incompativel` — passou (0.00 s)

### outros
- `test_sem_perfil_e_formato_desconhecido_sao_diagnosticados` — passou (0.00 s)
- `test_tipos_validos_que_o_m3_nao_consome_sao_diagnosticados` — passou (0.00 s)
- `test_estatistica_de_latencia_percentis` — passou (0.00 s)
- `test_maximo_de_clientes_da_interface` — passou (0.00 s)
- `test_revisoes_snapshot_e_deltas_sao_coerentes` — passou (0.01 s)

