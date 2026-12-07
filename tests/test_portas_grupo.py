"""Tabela de portas do grupo (decisão de 06/12/2026): cada módulo escuta na sua porta, de 5000 a 5006.

5000 M1 -> todos (broadcast) · 5002 entrada do M2 · 5003 entrada do M3 (inclusive o CEP do M5)
5004 entrada do M4 · 5006 entrada do M6. O M3 só abre para a rede a 5000 e a 5003.
"""
from __future__ import annotations

import json

import pytest

from conftest import ROOT
from backend.adapters.cep_ingress import is_cep_datagram
from backend.adapters.strict_json import wire
from simulators.cep_codec import alarm_message, houses_grid, manifest_message, split_parts


def load(name: str) -> dict:
    return json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["network.local.json", "network.rede.json"])
def test_configuracao_segue_a_tabela_do_grupo(name):
    net = load(name)
    assert net["m1_heitor"]["bind"] == {"host": "0.0.0.0", "port": 5000}       # M1 -> todos
    assert net["m3_udp_bind"] == {"host": "0.0.0.0", "port": 5003}             # entrada do M3
    assert net["m5_cep_bind"]["port"] == 5003                                # CEP do M5 também na 5003
    assert "bind" not in net.get("m6_tr06", {})                              # a 5002 é do M2, não do M3
    routes = net["routes"]
    assert [routes[r]["port"] for r in ("m2_local", "m3_local", "m4_local", "m6_local")] == [5002, 5003, 5004, 5006]
    assert routes["m3_cep_local"]["port"] == 5003 and routes["m6_tr06"]["port"] == 5006
    open_to_network = {net["m3_udp_bind"]["port"], net["m1_heitor"]["bind"]["port"]}
    open_to_network |= {ep["bind"]["port"] for ep in net["external_endpoints"]
                        if ep.get("enabled", True) and not ep["bind"]["host"].startswith("127.")}
    assert open_to_network == {5000, 5003}


def test_configuracao_da_rede_do_grupo_usa_broadcast_da_sub_rede():
    net = load("network.rede.json")
    assert net["broadcast_enabled"] is True and net["udp_shared_ports"] is True
    broadcast = net["rede"]["broadcast"]
    assert net["routes"]["m2_local"]["host"] == net["routes"]["m4_local"]["host"] == broadcast
    assert net["routes"]["m6_local"]["host"] == "127.0.0.1"                  # M6 simulado neste PC


def test_cep_e_separado_dos_demais_na_porta_do_m3():
    msg = alarm_message("sessao-portas", 1, 1, houses_grid(40, 1000, -18.92, -48.28))
    parts = [json.dumps(p, separators=(",", ":")).encode() for p in split_parts(msg)]
    assert len(parts) > 1 and all(is_cep_datagram(p) for p in parts)
    assert is_cep_datagram(json.dumps(manifest_message("sessao-portas", 2, [1])).encode())
    others = [
        {"URI": "200/3", "idMU": 3, "tipoEvento": "INICIO_CURTO_51", "descricao": "teste"},
        {"URI": "200/4", "idMU": 3, "codigoErro": "TIMEOUT_REDE_WDT", "estadoSistema": "E5 - Erro de rede"},
        {"URI": "100/11", "idMU": 3, "parametro": "pickup_F51", "valor": 15.0, "reconhecimento": True},
        {"URI": "99/2", "idMU": 3, "seq": 1, "rms_fase_a": 25.0, "pickup_ativo": True},
        {"tipo": "EST_CHAVE", "idChave": "CH-01", "estado": "ABERTA"},
        {"origem": "M4", "seq": 1, "total_eventos": 0, "condicoes": []},
        {"origem": "M5", "tipo": "TESTE", "para": "M3", "porta": 5003},
    ]
    assert not any(is_cep_datagram(json.dumps(o).encode()) for o in others)


def test_m1_99_2_durante_a_falta_e_aceito_nas_duas_portas(env):
    """Capturado na rede do grupo: o M1 publica 99/2 com pickup_ativo durante a falta."""
    m = {"URI": "99/2", "idMU": 3, "seq": 11489, "timestamp": 18728173, "rms_fase_a": 24.93,
         "rms_fase_b": 24.93, "rms_fase_c": 24.93, "pickup_ativo": True}
    env.coord.on_m1(wire(m), ("10.132.160.43", 50000))                       # porta 5000
    env.coord.on_main(wire(dict(m, idMU=2, seq=1)), ("10.132.160.43", 50000))  # porta 5003
    env.coord.process()
    assert env.coord.reject_codes == {}
    mu = env.coord.inventory.mus["g1-mu-003"]
    assert mu.channels["A"].last_v == 24.93 and mu.meta()["flags"]["pickup_ativo"] is True
    assert "g1-mu-002" in env.coord.inventory.mus
    env.coord.on_m1(wire(dict(m, URI="99/9")), ("10.132.160.43", 50000))
    assert env.coord.reject_codes == {"uri_desconhecida": 1}
