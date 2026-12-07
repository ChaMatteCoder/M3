"""VI-06 / VD-05 em rede — caminho completo entre PROCESSOS por UDP e HTTP (M3-RI-06).

Sobe o backend e o simulador M6 como processos separados, em portas alternativas
(+100) para não colidir com uma demonstração em execução. O teste faz o papel das
MUs, do M5 e do consumidor M4. Um teste de domínio que chama funções internamente
não substitui este ensaio (memorial, bancada de simulação M6).
"""
from __future__ import annotations

import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from conftest import ROOT, measurement
from simulators.cep_codec import alarm_message, houses_grid, manifest_message, split_parts

OFFSET = 100
PY = sys.executable


def free(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    ports = [5000, 5002, 5003, 5004, 5006, 53013, 53016, 53026]          # tabela do grupo + controles locais
    if not all(free(p + OFFSET) for p in ports):
        pytest.skip("portas de ensaio (+100) ocupadas")
    cfg_dir = tmp_path_factory.mktemp("cfg")
    for item in (ROOT / "config").iterdir():
        if item.is_dir():
            shutil.copytree(item, cfg_dir / item.name)
        else:
            shutil.copy(item, cfg_dir / item.name)
    net = json.loads((cfg_dir / "network.local.json").read_text(encoding="utf-8"))
    for key in ("m3_udp_bind", "m5_cep_bind"):
        net[key]["port"] += OFFSET
    net["m1_heitor"]["bind"]["port"] += OFFSET
    for ep in net["external_endpoints"]:
        ep["bind"]["port"] += OFFSET
    for route in net["routes"].values():           # ensaio em loopback, mesmo com rotas da LAN na configuração
        if not route["host"].startswith("127."):   # 127.0.0.2 (atuador TR-06) continua separado da 5006 do M6
            route["host"] = "127.0.0.1"
        route["port"] += OFFSET
    net["m6_tr06"].update(enabled=True, switches={"g1-q-003": "CH-01"})   # Q3 via atuador TR-06
    net["m3_http_bind"]["port"] = 8100
    net["http_allowed_origins"] = ["http://127.0.0.1:8100"]
    (cfg_dir / "network.local.json").write_text(json.dumps(net), encoding="utf-8")
    config = str(cfg_dir / "network.local.json")
    env = {**__import__("os").environ, "PYTHONIOENCODING": "utf-8"}
    logs = tmp_path_factory.mktemp("logs")
    m4 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)          # o teste é o consumidor M4
    m4.bind(("127.0.0.1", 5004 + OFFSET))
    m4.settimeout(0.2)
    backend = subprocess.Popen([PY, "-m", "backend", "--config", config], cwd=ROOT, env=env,
                               stdout=open(logs / "backend.log", "w"), stderr=subprocess.STDOUT)
    for _ in range(80):
        try:
            urllib.request.urlopen("http://127.0.0.1:8100/api/health", timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    else:
        backend.kill()
        pytest.fail("backend não subiu: " + (logs / "backend.log").read_text(errors="replace"))
    m6 = subprocess.Popen([PY, "-m", "simulators.m6_chaves", "--config", config, "--porta-controle", str(53016 + OFFSET),
                           "--heartbeat", "0.5", "--silencioso"], cwd=ROOT, env=env,
                          stdout=open(logs / "m6.log", "w"), stderr=subprocess.STDOUT)
    tr06 = subprocess.Popen([PY, "-m", "simulators.m6_tr06", "--config", config, "--broadcast", "--silencioso",
                             "--porta-controle", str(53026 + OFFSET)], cwd=ROOT, env=env,
                            stdout=open(logs / "m6_tr06.log", "w"), stderr=subprocess.STDOUT)
    time.sleep(1.2)
    yield {"config": config, "m4": m4}
    for proc in (tr06, m6, backend):
        proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()
    m4.close()


def api(path, body=None):
    req = urllib.request.Request("http://127.0.0.1:8100" + path, method="POST" if body is not None else "GET",
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def wait_for(fn, timeout=4.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = fn()
        if value:
            return value
        time.sleep(0.05)
    return fn()


def test_vi06_caminho_completo_de_comando_entre_processos(stack):
    """Interface solicita; pacote chega ao M6 simulado; este responde; M3 correlaciona aceite e posição."""
    # Estado inicial publicado pelo M6 simulado (heartbeat).
    assert wait_for(lambda: api("/api/evidence")[1]["estatisticas"]["resultados"].get("aplicado", 0) >= 3)
    status, cmd = api("/api/commands", {"switch_id": "g1-q-002", "action": "open"})
    assert status == 202 and cmd["status"] == "sent"

    def done():
        for c in api("/api/evidence")[1]["comandos"]:
            if c["id"] == cmd["id"] and c["status"] == "state_observed":
                return c
    final = wait_for(done)
    assert final, "comando não chegou a ESTADO OBSERVADO"
    assert final["aceite"] == "accepted" and final["posicao_observada"] == "open" and final["feedback"] == "simulated"
    assert final["lat_aceite_ms"] < 1000 and final["lat_estado_ms"] < 2000
    # Clique repetido enquanto pendente e chave sem vínculo: bloqueados antes do envio.
    status, err = api("/api/commands", {"switch_id": "g9-q-777", "action": "open"})
    assert status == 409 and err["detail"]["codigo"] == "chave_sem_vinculo"


def test_vi06_medicoes_udp_descoberta_e_saida_m4(stack):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    target = ("127.0.0.1", 5003 + OFFSET)
    for seq in range(1, 21):
        sock.sendto(json.dumps(measurement("g2-mu-077", seq, a=7.5, b=7.6)).encode(), target)
        time.sleep(0.01)
    sock.sendto(b'{"protocol":"sctr-json"', target)                   # inválida no meio do fluxo
    sock.close()

    def discovered():
        ev = api("/api/evidence")[1]
        return ev if ev["estatisticas"]["mus"] >= 1 else None
    ev = wait_for(discovered)
    assert ev["estatisticas"]["rejeicoes"].get("json_invalido") == 1
    assert all(ev["balanco_rx_fecha"].values()) and all(ev["balanco_filas_fecha"].values())
    assert any("g2-mu-077" in d["texto"] and "vínculo pendente" in d["texto"] for d in ev["diario"])
    # Saída M4: supervisor_state válidos chegando ao consumidor.
    from backend.adapters import canonical
    from backend.adapters.strict_json import loads_strict
    got = []
    sources = set()
    end = time.monotonic() + 2.5
    while time.monotonic() < end and len(got) < 3:
        try:
            data, addr = stack["m4"].recvfrom(65535)
            got.append(canonical.validate(loads_strict(data)))
            sources.add(addr[1])
        except socket.timeout:
            pass
    assert len(got) >= 3 and all(m["type"] == "supervisor_state" for m in got)
    assert sources == {5003 + OFFSET}                       # saídas partem da porta principal do M3


def test_vi08_destino_desligado_nao_derruba_recepcao_e_resposta_ao_remetente(stack):
    """M2 ausente (ICMP de porta inalcançável) não interrompe a recepção; depois, um M2 que
    responde ao endereço de origem do pedido 100/11 atinge o M3."""
    status, first = api("/api/parameters", {"mu_id": "g1-mu-001", "parametro": "pickup_F50", "valor": 30})
    assert status == 202                                      # ninguém escuta a porta do M2 ainda
    time.sleep(0.3)
    before = api("/api/evidence")[1]["estatisticas"]["rx"]["principal"]["rx"]
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for seq in range(1, 6):
        sock.sendto(json.dumps(measurement("g2-mu-078", seq, a=3.0)).encode(), ("127.0.0.1", 5003 + OFFSET))
    sock.close()
    assert wait_for(lambda: api("/api/evidence")[1]["estatisticas"]["rx"]["principal"]["rx"] >= before + 5)

    m2 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    m2.bind(("127.0.0.1", 5002 + OFFSET))
    m2.settimeout(3)
    try:
        status, req = api("/api/parameters", {"mu_id": "g1-mu-002", "parametro": "pickup_F51", "valor": 12.5})
        assert status == 202
        data, addr = m2.recvfrom(65535)
        asked = json.loads(data)
        assert asked == {"URI": "100/11", "idMU": 2, "parametro": "pickup_F51", "valor": 12.5, "reconhecimento": False}
        assert addr[1] == 5003 + OFFSET
        m2.sendto(json.dumps(dict(asked, reconhecimento=True)).encode(), addr)   # responde ao remetente
    finally:
        m2.close()

    def recognized():
        for r in api("/api/evidence")[1]["parametros"]:
            if r["id"] == req["id"] and r["status"] == "reconhecido":
                return r
    assert wait_for(recognized)


def test_vi06_cep_sem_ack_e_montagem_em_rede(stack):
    cep = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    cep.settimeout(0.3)
    target = ("127.0.0.1", 5003 + OFFSET)
    msg = alarm_message("sessao-rede", 7, 41, houses_grid(1000, 1000, -18.92, -48.28))
    parts = split_parts(msg)
    for part in reversed(parts):
        cep.sendto(json.dumps(part, separators=(",", ":")).encode(), target)
    cep.sendto(json.dumps(manifest_message("sessao-rede", 42, [7])).encode(), target)
    status, page = None, None

    def assembled():
        s, p = api("/api/cep/houses?key=g1-m5%3A7&offset=0&limit=1000")
        return p if s == 200 and p["total"] == 1000 else None
    page = wait_for(assembled)
    diag = api("/api/diagnostics")[1]
    assert page and page["versao"] == 41 and len(page["casas"]) == 1000, (
        diag["estatisticas"]["rx"].get("cep"), diag["rejeicoes_recentes"][-3:], diag["cep"])
    with pytest.raises(socket.timeout):
        cep.recvfrom(65535)                                             # nenhum ACK CEP volta ao "M5"
    cep.close()
    diag = api("/api/diagnostics")[1]
    assert diag["sockets"]["cep"]["rcvbuf_efetivo"] >= 262144
    assert diag["cep"]["produtores"][0]["qualidade"] == "sincronizada"


def test_vi07_cep_recebido_por_broadcast(stack):
    """Perfil 0.5: a entrada CEP escuta 0.0.0.0, então recebe datagramas de broadcast do M5."""
    out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    out.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    # Último teste do módulo: usa sessão própria para não interferir nos anteriores.
    before = api("/api/diagnostics")[1]["cep"]["produtores"][0]["contadores"]["manifestos"]
    try:
        out.sendto(json.dumps(manifest_message("sessao-broadcast", 1, [])).encode(), ("255.255.255.255", 5003 + OFFSET))
    except OSError as exc:
        pytest.skip(f"sem interface de rede para broadcast: {exc}")
    finally:
        out.close()
    assert wait_for(lambda: api("/api/diagnostics")[1]["cep"]["produtores"][0]["contadores"]["manifestos"] > before)
    assert api("/api/diagnostics")[1]["sockets"]["cep"]["bind"].startswith("0.0.0.0:")


def tr06_control(obj):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(2)
    try:
        s.sendto(json.dumps(obj).encode(), ("127.0.0.1", 53026 + OFFSET))
        return json.loads(s.recvfrom(65535)[0])
    finally:
        s.close()


def test_vi05_atuador_tr06_em_rede_com_bloqueio_por_trip(stack):
    """M6 no formato TR-06 em processo separado: CMD_CHAVE na porta do M6, EST_CHAVE por broadcast."""
    def switch():
        return next(sw for sw in api("/api/evidence")[1]["chaves"] if sw["id"] == "g1-q-003")

    def command(cid):
        return next((c for c in api("/api/evidence")[1]["comandos"] if c["id"] == cid), None)

    assert wait_for(lambda: switch()["qualidade"] == "atual" and switch()["protocolo"] == "m6-tr06")
    assert switch()["posicao"] == "open" and switch()["feedback"] == "software"   # fail-safe: ABERTA
    status, cmd = api("/api/commands", {"switch_id": "g1-q-003", "action": "close"})
    assert status == 202
    done = wait_for(lambda: (c := command(cmd["id"])) and c["status"] == "state_observed" and c)
    assert done and done["aceite"] == "eco" and done["lat_aceite_ms"] < 1000
    assert switch()["posicao"] == "closed"
    tr06_control({"controle": "trip", "estado": "INICIO", "idEvento": 7})      # TRIP do M2 no atuador
    assert wait_for(lambda: switch()["bloqueada"] is True and switch()["posicao"] == "open")
    status, cmd = api("/api/commands", {"switch_id": "g1-q-003", "action": "close"})
    refused = wait_for(lambda: (c := command(cmd["id"])) and c["status"] == "rejected" and c)
    assert refused and "bloqueada por proteção" in refused["motivo"]
    assert tr06_control({"controle": "estado"})["estado"] == "BLOQUEADA_TRIP"
    tr06_control({"controle": "trip", "estado": "FIM"})
    assert wait_for(lambda: switch()["bloqueada"] is False and switch()["posicao"] == "open")


def test_porta_compartilhada_recebe_o_mesmo_broadcast():
    """Com udp_shared_ports, dois programas no mesmo computador recebem o mesmo broadcast (ex.: M3 e M4)."""
    import asyncio
    from backend.adapters.udp import UdpGateway, bind_udp

    port = 53998
    other, _ = bind_udp("0.0.0.0", port, None, shared=True)           # "outro módulo" na mesma porta
    other.settimeout(1)
    got = []

    async def run():
        gw = UdpGateway({}, shared_ports=True)
        info = await gw.open_input("0.0.0.0", port, lambda data, addr: got.append(data))
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        tx.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:
            tx.sendto(b'{"URI":"99/1"}', ("255.255.255.255", port))
        except OSError as exc:
            pytest.skip(f"sem interface para broadcast: {exc}")
        await asyncio.sleep(0.3)
        gw.close()
        tx.close()
        return info

    info = asyncio.run(run())
    try:
        assert other.recvfrom(100)[0] == b'{"URI":"99/1"}'
    finally:
        other.close()
    assert got == [b'{"URI":"99/1"}'] and info["porta_compartilhada"] is True


def test_vi05_m6_externo_escolhido_em_operacao(stack):
    """A interface passa Q3 para um "M6 externo" (o atuador TR-06 em 127.0.0.2) sem reiniciar o backend.

    O destino novo só existe depois da troca: o comando chegar ao atuador prova que a rota foi atualizada
    também no transporte UDP. O simulador publica por broadcast a partir de outro IP, então o filtro de
    origem fica desligado neste ensaio."""
    def switch():
        return next(sw for sw in api("/api/evidence")[1]["chaves"] if sw["id"] == "g1-q-003")

    def command(cid):
        return next((c for c in api("/api/evidence")[1]["comandos"] if c["id"] == cid), None)

    port = 5006 + OFFSET
    status, view = api("/api/m6", {"host": "127.0.0.2", "porta": port, "filtrar_origem": False,
                                   "chaves": {"g1-q-003": "CH-01"}})
    assert status == 200 and view["chaves"]["g1-q-003"]["destino"] == f"127.0.0.2:{port}"
    try:
        assert wait_for(lambda: switch()["qualidade"] == "atual" and switch()["rota"] == "m6_externo")
        target = "open" if switch()["posicao"] == "closed" else "close"
        status, cmd = api("/api/commands", {"switch_id": "g1-q-003", "action": target})
        assert status == 202 and cmd["destino"] == f"m6_externo (127.0.0.2:{port})"
        done = wait_for(lambda: (c := command(cmd["id"])) and c["status"] == "state_observed" and c)
        assert done and done["aceite"] == "eco"
    finally:
        status, view = api("/api/m6", {"host": "127.0.0.2", "porta": port, "chaves": {}})
    assert status == 200 and view["chaves"]["g1-q-003"]["rota"] == "m6_tr06"
