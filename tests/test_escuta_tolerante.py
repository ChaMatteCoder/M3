"""VI-06: escuta tolerante na rede do grupo.

No ensaio de 06/12/2026 na ZeroTier, os colegas publicaram por broadcast nas próprias portas (relatório do M4 na
5004, medições do M1 na 5001), e nada chegou à 5000 nem à 5003 do M3. Com a escuta tolerante, o M3 também ouve as
portas dos outros módulos e trata o que chega como na 5003, sem contar o eco dos próprios envios e sem tratar duas
vezes a mesma mensagem que chega por duas portas.
"""
from __future__ import annotations

import asyncio
import copy
import socket
import time

import pytest

from backend.adapters.strict_json import wire
from backend.adapters.udp import CrossPortDedup
from backend.application.coordinator import Coordinator
from backend.runtime import Runtime
from backend.settings import load_settings

BASE = 54200
M1_MSG = {"URI": "99/1", "idMU": 1, "seq": 10, "timestamp": 18274635, "rms_fase_a": 12.04,
          "rms_fase_b": 12.04, "rms_fase_c": 12.04, "pickup_ativo": False}
M4_REPORT = {"origem": "M4", "seq": 1, "timestamp_ms": 1796597839830, "total_eventos": 0, "por_ied": {},
             "condicoes": []}


def free(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def test_copia_por_outra_porta_e_duplicada_e_a_mesma_porta_nao():
    d = CrossPortDedup(1.0, capacity=3)
    assert not d.duplicate("10.0.0.1", b"a", "principal", 0.0)
    assert d.duplicate("10.0.0.1", b"a", "tolerante:5004", 0.1)          # mesma mensagem, outra porta
    assert not d.duplicate("10.0.0.1", b"a", "principal", 0.2)           # repetição na mesma porta segue
    assert not d.duplicate("10.0.0.2", b"a", "tolerante:5004", 0.3)      # outro remetente
    assert not d.duplicate("10.0.0.1", b"a", "tolerante:5004", 1.5)      # fora da janela
    for i in range(10):
        d.duplicate("10.0.0.9", bytes([i]), "principal", 2.0)
    assert len(d) <= 3                                                  # memória limitada


def test_endpoint_informado_recebe_a_contagem(env):
    env.coord.on_main(wire(M1_MSG), ("10.132.160.142", 57509), endpoint="tolerante:5001")
    env.coord.cross_port_duplicate("tolerante:5001")
    env.coord.process()
    ep = env.coord.rx["tolerante:5001"]
    assert ep == {"rx": 2, "rejeitado": 0, "duplicado": 1, "admitido": 1, "descartado_antes": 0}
    assert "g1-mu-001" in env.coord.inventory.mus
    assert all(env.coord.diagnostics()["balanco_rx_fecha"].values())


def test_sem_escuta_tolerante_a_recepcao_nao_muda():
    settings = load_settings(session_id="boot01")
    assert not settings.network["escuta_tolerante"]["enabled"]           # ensaio local: desligada
    runtime = Runtime(settings, Coordinator(settings, sender=lambda route, payload: None), open_sockets=False)
    handler = object()
    assert runtime._guard("principal", handler) is handler
    rede = load_settings(settings.config_dir / "network.rede.json", session_id="boot01")
    tol = rede.network["escuta_tolerante"]
    assert tol["enabled"] and 5003 not in tol["portas"] and 5006 not in tol["portas"]


def test_escuta_tolerante_entre_sockets_reais():
    ports = [BASE + i for i in range(6)]
    if not all(free(p) for p in ports):
        pytest.skip("portas de ensaio ocupadas")
    settings = load_settings(session_id="boot01")
    settings.network = net = copy.deepcopy(settings.network)
    net.update(m3_udp_bind={"host": "127.0.0.1", "port": BASE + 3}, m5_cep_bind={"host": "127.0.0.1", "port": BASE + 3},
               m5_cep_isolation="local", udp_shared_ports=True, broadcast_enabled=False)
    net["m1_heitor"]["bind"] = {"host": "127.0.0.1", "port": BASE}
    net["m6_tr06"]["enabled"] = False
    net["escuta_tolerante"] = {"enabled": True, "portas": [BASE + 1, BASE + 2, BASE + 3, BASE + 4, BASE + 5],
                               "janela_duplicata_ms": 1000}
    settings.external_profiles = []
    net["routes"] = {name: {"host": "127.0.0.1", "port": BASE + 9} for name in net["routes"]}
    net["routes"]["m4_local"] = {"host": "127.0.0.1", "port": BASE + 4}     # estado do M3 volta à própria escuta

    async def run():
        busy = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)          # outro programa com a porta exclusiva
        busy.bind(("127.0.0.1", BASE + 2))
        coord = Coordinator(settings)
        runtime = Runtime(settings, coord)
        await runtime.start()
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            tx.sendto(wire(M1_MSG), ("127.0.0.1", BASE + 1))             # M1 na própria porta
            tx.sendto(wire(M4_REPORT), ("127.0.0.1", BASE + 4))          # relatório do M4 na própria porta
            again = wire(dict(M1_MSG, seq=11))
            tx.sendto(again, ("127.0.0.1", BASE + 3))                    # mesma mensagem na 5003 e na 5005
            tx.sendto(again, ("127.0.0.1", BASE + 5))
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline and coord.sockets[f"tolerante:{BASE + 4}"]["eco_proprio"] == 0:
                await asyncio.sleep(0.1)
            await asyncio.sleep(0.2)
            return coord
        finally:
            tx.close()
            await runtime.stop()
            busy.close()

    coord = asyncio.run(run())
    rx = coord.rx
    t1, t4, t5 = (f"tolerante:{BASE + i}" for i in (1, 4, 5))
    assert rx[t1]["rx"] == rx[t1]["admitido"] == 1
    assert rx[t4]["rx"] == rx[t4]["admitido"] == 1                     # o eco do estado do M3 não entra na conta
    assert coord.sockets[t4]["eco_proprio"] >= 1 and coord.sockets[t4]["opcional"] is True
    assert rx["principal"]["admitido"] + rx[t5]["admitido"] == 1        # uma cópia tratada, a outra duplicada
    assert rx["principal"]["duplicado"] + rx[t5]["duplicado"] == 1
    assert f"tolerante:{BASE + 3}" not in coord.sockets                  # porta principal não é aberta de novo
    assert coord.sockets[f"tolerante:{BASE + 2}"]["ok"] is False          # porta ocupada: fica de fora
    assert not any("tolerante" in cause for cause in coord.degradations)  # sem degradar o serviço
    assert "g1-mu-001" in coord.inventory.mus and sum(coord.reject_codes.values()) == 0
    assert [f["host"] for f in coord.m4report.view()] == ["127.0.0.1"]     # relatório do M4 recebido pela 5004
    texts = [e["texto"] for e in coord.journal.tail(200)]
    assert any(f"127.0.0.1 enviando para a porta {BASE + 1}" in t for t in texts)
    assert all(coord.diagnostics()["balanco_rx_fecha"].values())
