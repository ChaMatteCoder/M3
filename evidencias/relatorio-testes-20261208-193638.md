# Relatório de verificação automatizada — M3

- Data: 2026-12-08T19:36:51
- Sistema: Linux-7.0.0-44-generic-x86_64-desconhecido-with-glibc2.43 · CPU: desconhecido · Python 3.12.14
- Bibliotecas: fastapi 0.163.1, uvicorn 0.54.0, websockets 16.1.1, pytest 9.2.0, jsonschema 4.26.0
- Resultado: 190 passaram, 0 falharam, 0 pulados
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
| VI-02 | M3-RI-02 perfis e modelo comum | 6 | passou |
| VI-03 | M3-RI-03 avisos do M2 | 2 | passou |
| VI-04 | M3-RI-04 saída M4 | 1 | passou |
| VI-05 | M3-RI-05 andamento de comandos | 26 | passou |
| VI-06 | M3-RI-06 simuladores e rede entre processos | 8 | passou |
| VI-07 | M3-RI-07 ciclo CEP | 14 | passou |
| VI-08 | M3-RI-08 parametrização 100/11 | 3 | passou |
| VQ-01 | M3-RQ-01 entradas inválidas | 51 | passou |
| VQ-02 | M3-RQ-02 latência local | 2 | passou |
| VQ-03 | M3-RQ-03 recursos finitos | 12 | passou |
| VQ-04 | M3-RQ-04 estados distintos | 1 | passou |
| VQ-05 | M3-RQ-05 natureza RMS, unidade e tempo | 1 | passou |
| VQ-06 | M3-RQ-06 pacote reproduzível | 0 | não automatizado nesta campanha |
| outros | apoio | 47 | passou |

## Detalhe por teste

### VD-01
- `test_vd01_tres_mus_com_graficos_proprios` — passou (0.01 s)
- `test_vd01_zero_e_medicao_valida_e_falhas_nao_criam_ponto` — passou (0.00 s)

### VD-02
- `test_vd02_nova_mu_incorporada_automaticamente_uma_unica_vez` — passou (0.00 s)
- `test_vd02_reinicio_do_emissor_nao_cria_outra_mu` — passou (0.00 s)
- `test_vd02_capacidade_de_mus_e_explicita` — passou (0.00 s)

### VD-03
- `test_vd03_unifilar_recebe_ultimo_valor_do_ativo_vinculado` — passou (0.00 s)

### VD-04
- `test_vd04_estado_das_chaves_distingue_desconhecido_atual_e_desatualizado` — passou (0.00 s)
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
- `test_vi01_erros_de_catalogo_sao_erros_de_configuracao` — passou (0.00 s)
- `test_maquina_de_estados_do_servico_e_falha_de_configuracao` — passou (0.00 s)

### VI-02
- `test_vi02_mesma_medicao_em_dois_perfis_resulta_no_mesmo_estado_normalizado` — passou (0.01 s)
- `test_vi02_perfil_m1_achatado_identidade_por_origem_e_contador_bruto` — passou (0.00 s)
- `test_vi02_alias_configurado_vincula_origem_m1_ao_catalogo` — passou (0.00 s)
- `test_vi02_m1_v02_identifica_mu_pelo_idmu_nas_duas_portas` — passou (0.00 s)
- `test_vi02_m1_v02_idmu_fora_do_mapa_e_campos_invalidos` — passou (0.00 s)
- `test_vi02_m1_v02_seq_so_para_diagnostico` — passou (0.00 s)

### VI-03
- `test_vi03_avisos_m2_repetido_mudanca_e_silencio` — passou (0.00 s)
- `test_vi03_recursos_m2_por_uri_sem_inventar_trip` — passou (0.00 s)

### VI-04
- `test_vi04_projecao_m4_valida_e_coerente_com_o_estado` — passou (0.01 s)

### VI-05
- `test_na_partida_todas_as_chaves_seguem_o_simulador_local` — passou (0.00 s)
- `test_chave_no_m6_externo_recebe_cmd_chave_no_ip_informado` — passou (0.00 s)
- `test_filtro_de_origem_recusa_o_mesmo_idchave_vindo_de_outro_ip` — passou (0.00 s)
- `test_sem_filtro_aceita_o_estado_de_qualquer_ip` — passou (0.00 s)
- `test_voltar_para_a_partida_restaura_o_simulador_e_lembra_o_ip` — passou (0.00 s)
- `test_entrada_invalida_nao_muda_nenhuma_chave[10.0.0.300-5006-chaves0-host_invalido]` — passou (0.00 s)
- `test_entrada_invalida_nao_muda_nenhuma_chave[-5006-chaves1-host_invalido]` — passou (0.00 s)
- `test_entrada_invalida_nao_muda_nenhuma_chave[0.0.0.0-5006-chaves2-host_invalido]` — passou (0.00 s)
- `test_entrada_invalida_nao_muda_nenhuma_chave[10.0.0.5-0-chaves3-porta_invalida]` — passou (0.00 s)
- `test_entrada_invalida_nao_muda_nenhuma_chave[10.0.0.5-70000-chaves4-porta_invalida]` — passou (0.00 s)
- `test_entrada_invalida_nao_muda_nenhuma_chave[10.0.0.5-abc-chaves5-porta_invalida]` — passou (0.00 s)
- `test_entrada_invalida_nao_muda_nenhuma_chave[10.0.0.5-5006-chaves6-chave_sem_vinculo]` — passou (0.00 s)
- `test_entrada_invalida_nao_muda_nenhuma_chave[10.0.0.5-5006-chaves7-id_externo_invalido]` — passou (0.00 s)
- `test_entrada_invalida_nao_muda_nenhuma_chave[10.0.0.5-5006-chaves8-id_externo_invalido]` — passou (0.00 s)
- `test_entrada_invalida_nao_muda_nenhuma_chave[10.0.0.5-5006-chaves9-id_externo_repetido]` — passou (0.00 s)
- `test_porta_em_texto_numerico_e_aceita` — passou (0.00 s)
- `test_troca_recusada_com_comando_em_andamento` — passou (0.00 s)
- `test_idchave_do_atuador_de_partida_nao_se_repete_no_externo` — passou (0.00 s)
- `test_configuracao_pode_partir_com_m6_externo` — passou (0.00 s)
- `test_configuracao_de_m6_externo_invalida_vira_problema_de_configuracao` — passou (0.04 s)
- `test_gateway_troca_o_destino_em_operacao` — passou (0.00 s)
- `test_api_troca_a_origem_e_recusa_entrada_invalida` — passou (0.04 s)
- `test_vi05_atuador_tr06_em_rede_com_bloqueio_por_trip` — passou (0.06 s)
- `test_vi05_m6_externo_escolhido_em_operacao` — passou (0.47 s)
- `test_vi05_retornos_tardios_e_fora_de_ordem` — passou (0.00 s)
- `test_vi05_posicao_compativel_sem_correlacao_declara_causalidade_nao_comprovada` — passou (0.00 s)

### VI-06
- `test_copia_por_outra_porta_e_duplicada_e_a_mesma_porta_nao` — passou (0.00 s)
- `test_endpoint_informado_recebe_a_contagem` — passou (0.00 s)
- `test_sem_escuta_tolerante_a_recepcao_nao_muda` — passou (0.00 s)
- `test_escuta_tolerante_entre_sockets_reais` — passou (0.31 s)
- `test_vi06_caminho_completo_de_comando_entre_processos` — passou (2.25 s)
- `test_vi06_medicoes_udp_descoberta_e_saida_m4` — passou (0.21 s)
- `test_vi06_cep_sem_ack_e_montagem_em_rede` — passou (0.40 s)
- `test_porta_compartilhada_recebe_o_mesmo_broadcast` — passou (0.30 s)

### VI-07
- `test_vi07_cep_recebido_por_broadcast` — passou (0.06 s)
- `test_passo1_atualizacao_substitui_o_conjunto_sem_acumular` — passou (0.01 s)
- `test_passo2_repeticao_ordem_e_conflito_sem_ack_cep` — passou (0.01 s)
- `test_passo3_fim_por_retomada_e_por_parada_e_casa_em_dois_alarmes` — passou (0.00 s)
- `test_passo4_mil_casas_ordem_invertida_duplicatas_e_parte_ausente` — passou (0.04 s)
- `test_passo7_expiracao_preserva_estado_e_rejeita_versao_tardia` — passou (0.01 s)
- `test_passo5_entradas_invalidas_preservam_ultimo_estado` — passou (0.59 s)
- `test_passo6_reinicio_de_sessao_e_origens_independentes` — passou (0.00 s)
- `test_passo6_duas_origens_configuradas_nao_se_misturam` — passou (0.00 s)
- `test_passos_8_10_11_oraculo_de_manifesto_e_sequencia` — passou (0.00 s)
- `test_passo8_alarme_adicional_sobreposto_e_fixtures_do_memorial` — passou (0.01 s)
- `test_manifesto_admitido_depois_do_alarme_e_aplicado_depois` — passou (0.00 s)
- `test_detalhe_paginado_versionado_e_limites_de_bytes` — passou (0.03 s)
- `test_capacidade_de_alarmes_ativos_e_explicita` — passou (0.00 s)

### VI-08
- `test_vi08_destino_desligado_nao_derruba_recepcao_e_resposta_ao_remetente` — passou (0.32 s)
- `test_vi08_parametrizacao_100_11_destino_campo_e_valor` — passou (0.00 s)
- `test_vi08_resposta_divergente_ausencia_e_retorno_tardio` — passou (0.00 s)

### VQ-01
- `test_fixtures_canonicas_validas[01_measurement.json]` — passou (0.00 s)
- `test_fixtures_canonicas_validas[02_protection.json]` — passou (0.00 s)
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
- `test_casos_negativos_rejeitados[extra_field_in_data]` — passou (0.01 s)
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
- `test_relatorio_malformado_e_rejeitado_sem_mudar_o_estado[bad0-campo_invalido]` — passou (0.00 s)
- `test_relatorio_malformado_e_rejeitado_sem_mudar_o_estado[bad1-campo_invalido]` — passou (0.01 s)
- `test_relatorio_malformado_e_rejeitado_sem_mudar_o_estado[bad2-campo_invalido]` — passou (0.00 s)
- `test_relatorio_malformado_e_rejeitado_sem_mudar_o_estado[bad3-campo_invalido]` — passou (0.00 s)
- `test_relatorio_malformado_e_rejeitado_sem_mudar_o_estado[bad4-campo_invalido]` — passou (0.00 s)
- `test_relatorio_malformado_e_rejeitado_sem_mudar_o_estado[bad5-campo_invalido]` — passou (0.00 s)
- `test_relatorio_malformado_e_rejeitado_sem_mudar_o_estado[bad6-campo_invalido]` — passou (0.00 s)
- `test_entradas_invalidas_e_porta_principal` — passou (0.00 s)
- `test_vq01_entradas_invalidas_isoladas_e_validas_seguem` — passou (0.00 s)
- `test_vq01_mensagem_repetida_e_contada_como_duplicada` — passou (0.00 s)

### VQ-02
- `test_vq02_latencia_por_ack_no_mesmo_relogio_monotonico` — passou (0.00 s)
- `test_vq02_revisoes_anteriores_a_conexao_nao_entram_na_latencia` — passou (0.00 s)

### VQ-03
- `test_snapshot_inicial_delta_incremental_e_ack` — passou (0.08 s)
- `test_limite_de_dois_clientes` — passou (0.03 s)
- `test_comando_e_parametro_por_http` — passou (0.06 s)
- `test_origem_e_host_externos_sao_recusados` — passou (0.04 s)
- `test_cliente_lento_ressincroniza_em_vez_de_acumular` — passou (0.01 s)
- `test_delta_acima_do_limite_nao_e_truncado` — passou (0.00 s)
- `test_vq03_fila_de_telemetria_descarta_a_mais_antiga_e_sinaliza` — passou (0.03 s)
- `test_vq03_telemetria_velha_na_fila_e_descartada_com_contador` — passou (0.00 s)
- `test_vq03_filas_de_eventos_e_controle_rejeitam_com_diagnostico` — passou (0.01 s)
- `test_vq03_historico_limitado_a_janela_e_cadencia_urgente_projetada` — passou (0.19 s)
- `test_vq03_snapshots_cep_pendentes_tem_limite_e_perda_diagnosticada` — passou (0.01 s)
- `test_vq03_limites_de_retencao_de_comandos_e_eventos` — passou (0.01 s)

### VQ-04
- `test_vq04_estados_distintos_na_projecao_da_interface` — passou (0.00 s)

### VQ-05
- `test_vq05_conversao_declarada_e_grandeza_incompativel` — passou (0.00 s)

### outros
- `test_200_3_liga_e_desliga_o_trip_com_a_funcao` — passou (0.00 s)
- `test_rotulo_desconhecido_e_idmu_sem_vinculo_nao_inventam_estado` — passou (0.00 s)
- `test_fechar_recusado_enquanto_o_trip_estiver_ligado` — passou (0.00 s)
- `test_alarmes_200_4_abertos_e_encerrados_pelos_avisos_combinados` — passou (0.00 s)
- `test_tipo_curva_liberado_com_codigos_inteiros` — passou (0.00 s)
- `test_regra_pickup_50_maior_que_51_com_valores_em_vigor` — passou (0.00 s)
- `test_simulador_m6_abre_disjuntores_do_200_1_e_do_200_2` — passou (0.02 s)
- `test_simulador_m2_regras_e_curva` — passou (0.00 s)
- `test_relatorio_capturado_e_aceito_e_mapeado_para_as_mus` — passou (0.00 s)
- `test_relatorio_vazio_tambem_e_aceito` — passou (0.00 s)
- `test_relatorio_sem_timestamp_ms_e_aceito` — passou (0.00 s)
- `test_eventos_novos_e_ativacoes_vao_para_o_historico` — passou (0.00 s)
- `test_repetido_fora_de_ordem_lacuna_e_reinicio` — passou (0.00 s)
- `test_condicoes_que_entram_e_saem` — passou (0.00 s)
- `test_campo_ausente_e_rejeitado` — passou (0.00 s)
- `test_relatorio_vai_para_a_interface_no_snapshot_e_no_delta` — passou (0.00 s)
- `test_relatorio_do_m4_nao_e_confundido_com_cep` — passou (0.00 s)
- `test_serie_do_acumulado_so_ganha_ponto_quando_algum_contador_muda` — passou (0.00 s)
- `test_seq_voltando_a_zero_e_reinicio_mesmo_logo_apos_a_partida` — passou (0.00 s)
- `test_configuracao_segue_a_tabela_do_grupo[network.local.json]` — passou (0.00 s)
- `test_configuracao_segue_a_tabela_do_grupo[network.rede.json]` — passou (0.00 s)
- `test_configuracao_da_rede_do_grupo_usa_broadcast_da_sub_rede` — passou (0.00 s)
- `test_cep_e_separado_dos_demais_na_porta_do_m3` — passou (0.00 s)
- `test_m1_99_2_durante_a_falta_e_aceito_nas_duas_portas` — passou (0.00 s)
- `test_comando_sai_no_formato_tr06_so_para_a_chave_mapeada` — passou (0.00 s)
- `test_eco_do_idrequisicao_confirma_o_comando` — passou (0.00 s)
- `test_fechar_em_bloqueio_por_trip_e_recusa` — passou (0.00 s)
- `test_heartbeat_com_id_antigo_nao_correlaciona` — passou (0.00 s)
- `test_eco_perdido_heartbeat_seguinte_confirma` — passou (0.00 s)
- `test_sem_resposta_fica_nao_confirmado_sem_reenvio` — passou (0.00 s)
- `test_ordem_e_reinicio_da_placa` — passou (0.00 s)
- `test_projecao_m4_usa_estado_do_tr06` — passou (0.00 s)
- `test_perfil_05_carregado_com_limites_do_m5` — passou (0.00 s)
- `test_alarme_de_20000_casas_completo` — passou (0.53 s)
- `test_primeira_versao_incompleta_aparece_parcial_apos_1s_de_inatividade` — passou (1.23 s)
- `test_parcial_nao_remove_casas_da_versao_anterior` — passou (0.91 s)
- `test_retomada_parcial_so_remove_com_versao_completa_ou_retencao` — passou (0.38 s)
- `test_parte_lenta_mantem_montagem_viva_ate_5s` — passou (0.03 s)
- `test_versao_mais_nova_encerra_montagem_antiga` — passou (0.15 s)
- `test_teto_global_de_vinculos_casa_alarme` — passou (0.88 s)
- `test_teto_de_bytes_em_montagem` — passou (0.09 s)
- `test_regra_2_cod_2_atualizacao_por_retomada` — passou (0.01 s)
- `test_sem_perfil_e_formato_desconhecido_sao_diagnosticados` — passou (0.00 s)
- `test_tipos_validos_que_o_m3_nao_consome_sao_diagnosticados` — passou (0.00 s)
- `test_estatistica_de_latencia_percentis` — passou (0.00 s)
- `test_maximo_de_clientes_da_interface` — passou (0.00 s)
- `test_revisoes_snapshot_e_deltas_sao_coerentes` — passou (0.01 s)

