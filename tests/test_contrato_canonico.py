"""M3-RQ-01 / M3-RI-02 — validador do produto frente ao contrato SCTR-JSON 1.0.

Reproduz, contra o validador que roda no caminho de recepção, as fixtures e os
casos negativos do memorial (E-01), e confere a equivalência de veredito com o
JSON Schema formal (`messages.schema.json`).
"""
from __future__ import annotations

import copy

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from backend.adapters import canonical
from backend.adapters.strict_json import Reject, loads_strict, wire

from conftest import CONTRATOS, fixture_json

FIXTURES = sorted(p.name for p in (CONTRATOS / "examples").glob("*.json"))
SCHEMA = Draft202012Validator(fixture_json("schemas/messages.schema.json"))


def product_accepts(obj) -> bool:
    try:
        canonical.validate(loads_strict(wire(obj)))
        return True
    except Reject:
        return False


def schema_accepts(obj) -> bool:
    try:
        SCHEMA.validate(obj)
        return True
    except ValidationError:
        return False


def mutations():
    base = fixture_json("examples/01_measurement.json")
    geo = fixture_json("examples/03_geographic_event.json")
    cmd = fixture_json("examples/05_command_open.json")
    ack = fixture_json("examples/06_command_ack.json")
    cases = []

    def neg(name, change, source=base, schema_detects=True):
        value = copy.deepcopy(source)
        change(value)
        cases.append((name, value, schema_detects))

    neg("unsupported_version", lambda x: x.update(version="2.0"))
    neg("numeric_version", lambda x: x.update(version=1.0))
    neg("unsupported_type", lambda x: x.update(type="anything"))
    neg("source_role_mismatch", lambda x: x["source"].update(module=5))
    neg("timestamp_without_offset", lambda x: x.update(sent_at="2026-10-27T21:00:00"))
    # Checagens além do JSON Schema (o memorial as faz explicitamente no validador de artefatos):
    neg("invalid_calendar_date", lambda x: x.update(sent_at="2026-02-30T21:00:00Z"), schema_detects=False)
    neg("unknown_offset", lambda x: x.update(sent_at="2026-10-27T21:00:00-00:00"), schema_detects=False)
    neg("duplicate_channel", lambda x: x["data"]["samples"][1].update(channel="A"), schema_detects=False)
    neg("negative_rms", lambda x: x["data"]["samples"][0].update(value=-1))
    neg("boolean_as_number", lambda x: x["data"]["samples"][0].update(value=True))
    neg("wrong_canonical_unit", lambda x: x["data"]["samples"][0].update(unit="mA"))
    neg("instantaneous_as_rms", lambda x: x["data"]["samples"][0].update(quantity="current_instantaneous"))
    neg("unknown_extra_field", lambda x: x.update(undocumented=True))
    neg("extra_field_in_data", lambda x: x["data"].update(extra=1))
    neg("negative_sequence", lambda x: x.update(sequence=-1))
    neg("missing_mu_id", lambda x: x["data"].pop("mu_id"))
    neg("empty_samples", lambda x: x["data"].update(samples=[]))
    neg("four_samples", lambda x: x["data"]["samples"].append(dict(x["data"]["samples"][0])), schema_detects=True)
    neg("duplicate_affected_id", lambda x: x["data"].update(affected_asset_ids=["g1-casa-001", "g1-casa-001"]), geo)
    neg("too_many_affected", lambda x: x["data"].update(affected_asset_ids=[f"a{i}" for i in range(17)]), geo)
    neg("toggle_not_supported", lambda x: x["data"].update(action="toggle"), cmd)
    neg("rejected_ack_without_reason", lambda x: x["data"].update(status="rejected", reason=None), ack)
    return cases


@pytest.mark.parametrize("name", FIXTURES)
def test_fixtures_canonicas_validas(name):
    obj = fixture_json(f"examples/{name}")
    assert schema_accepts(obj)
    env = canonical.validate(loads_strict(wire(obj)))
    assert env["type"] == obj["type"] and env["message_id"] == obj["message_id"]
    assert len(wire(obj)) <= 1200


@pytest.mark.parametrize("name,value,schema_detects", mutations(), ids=[m[0] for m in mutations()])
def test_casos_negativos_rejeitados(name, value, schema_detects):
    assert not product_accepts(value), f"caso negativo aceito pelo produto: {name}"
    if schema_detects:
        assert not schema_accepts(value), f"schema formal diverge do produto em {name}"


@pytest.mark.parametrize("raw,code", [
    (b'{"a":1,"a":2}', "chave_repetida"), (b'{"a":NaN}', "numero_nao_finito"), (b'{"a":1e999}', "numero_nao_finito"),
    (b"\xff", "utf8_invalido"), (b'{"protocol":', "json_invalido"), (b" " * 4097, "tamanho_excedido"),
    (b"[1,2]", "nao_objeto"), (b'{"a":' + b"[" * 20 + b"]" * 20 + b"}", "profundidade_excedida"),
])
def test_sintaxe_invalida_rejeitada(raw, code):
    with pytest.raises(Reject) as info:
        loads_strict(raw, 4096, 16)
    assert info.value.code == code


def test_inteiro_como_float_integral_segue_o_schema():
    obj = fixture_json("examples/01_measurement.json")
    obj["sequence"] = 7.0
    assert schema_accepts(obj) and product_accepts(obj)


def test_fabrica_de_envelopes_gera_mensagens_validas():
    factory = canonical.EnvelopeFactory(3, "g1-m3", "boot01")
    msg = factory.build("command", {"command_id": "g1-m3-boot01-cmd001", "switch_id": "g1-q-001", "action": "open"})
    assert schema_accepts(msg) and product_accepts(msg)
    assert factory.build("command", msg["data"])["sequence"] == 2
