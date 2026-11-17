"""Supervisório do Módulo 3 (MEM-M3-001 rev. 2.0) — backend.

Organização (memorial, seção de arquitetura):
  domain/       modelos e regras, sem rede e sem relógio global
  application/  coordenador: único dono das mutações do estado
  adapters/     UDP, perfis de mensagem, API HTTP/WebSocket e projeção M4
"""

__version__ = "0.1.0"
