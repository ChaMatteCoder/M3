"""Simuladores determinísticos dos papéis externos (M3-RI-06).

Cada simulador é um PROCESSO separado que fala com o M3 somente por UDP, pelos
mesmos contratos das integrações reais. Evidência obtida com eles comprova a
lógica do M3 contra um oráculo controlado; não comprova interoperabilidade com
os módulos reais nem atuação física (feedback sempre identificado como simulado).
"""
