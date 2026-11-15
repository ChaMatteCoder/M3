"""Caminho completo RMS em loopback: UDP -> contrato -> estado -> snapshot/delta da UI."""
import asyncio
import json
import socket
from dataclasses import replace

from backend.adapters.udp import open_udp
from backend.application.coordinator import Coordinator
from backend.config import Endpoint, load_settings
from simulators.m1_mu import build_message


async def _run_scenario() -> tuple[dict, dict, dict]:
    settings = replace(load_settings(), udp_bind=Endpoint("127.0.0.1", 0))
    coordinator = Coordinator(settings)
    transport = await open_udp(settings.udp_bind, coordinator.submit_datagram)
    port = transport.get_extra_info("sockname")[1]
    task = asyncio.create_task(coordinator.run())
    client = coordinator.attach_client()
    first = json.loads(await client.get())

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for mu_id, value in (("g1-mu-001", 10.0), ("g1-mu-002", 20.0), ("g9-mu-777", 30.0)):
        sock.sendto(json.dumps(build_message(mu_id, "boot01", 1, {"A": value})).encode(),
                    ("127.0.0.1", port))
    sock.sendto(b'{"truncado": ', ("127.0.0.1", port))  # inválida: não cria MU
    sock.sendto(json.dumps(build_message("g1-mu-001", "boot01", 2, {"A": 11.0})).encode(),
                ("127.0.0.1", port))
    sock.close()

    delta = {"mus": []}
    for _ in range(20):  # aguarda o lote da UI que contém os pontos
        delta = json.loads(await asyncio.wait_for(client.get(), timeout=2))
        if any(mu["points"] for mu in delta["mus"]):
            break
    snapshot = json.loads(coordinator.snapshot_message())
    transport.close()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    return first, delta, snapshot


def test_caminho_rms_udp_ate_a_projecao_da_ui():
    first, delta, snapshot = asyncio.run(_run_scenario())

    assert first["kind"] == "snapshot" and first["mus"] == []
    assert delta["kind"] == "delta" and delta["from_revision"] == first["revision"]

    mus = {mu["mu_id"]: mu for mu in snapshot["mus"]}
    assert set(mus) == {"g1-mu-001", "g1-mu-002", "g9-mu-777"}
    assert [v for _, v in mus["g1-mu-001"]["channels"]["A"]] == [10.0, 11.0]
    assert mus["g9-mu-777"]["linked"] is False  # descoberta sem vínculo no catálogo

    counters = snapshot["diagnostics"]["counters"]
    assert counters["received"] == 5 and counters["accepted"] == 4
    assert counters["rejected_json"] == 1
    assert snapshot["diagnostics"]["recent_rejections"][0]["code"] == "json"
