"""M3-RQ-01: mensagens inválidas são isoladas e diagnosticadas com um código de rejeição."""
import copy
import json

import pytest

from backend.adapters.contract import ContractDecoder, ContractError, to_measurement
from backend.config import ROOT, SCHEMA_PATH

EXAMPLES = sorted((ROOT / "contratos" / "examples").glob("*.json"))
VALID = json.loads((ROOT / "contratos" / "examples" / "01_measurement.json").read_text("utf-8"))


@pytest.fixture(scope="module")
def decoder() -> ContractDecoder:
    return ContractDecoder(SCHEMA_PATH, max_bytes=4096, max_depth=16)


def encode(message: dict) -> bytes:
    return json.dumps(message).encode("utf-8")


def mutated(change) -> dict:
    message = copy.deepcopy(VALID)
    change(message)
    return message


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_exemplos_do_memorial_sao_aceitos(decoder, path):
    assert decoder.decode(path.read_bytes())["protocol"] == "sctr-json"


def test_normaliza_medicao(decoder):
    m = to_measurement(decoder.decode(encode(VALID)))
    assert m.mu_id == "g1-mu-001"
    assert {s.channel: s.value for s in m.samples} == {"A": 12.3, "B": 11.9, "C": 12.1}


@pytest.mark.parametrize("raw, code", [
    (b'{"protocol": "sctr-json"', "json"),
    (b"\xff\xfe", "encoding"),
    (b'{"a": 1, "a": 2}', "duplicate_key"),
    (b'{"a": NaN}', "non_finite"),
    (b" " * 5000, "too_large"),
    (b"[" * 20 + b"]" * 20, "depth"),
])
def test_rejeita_bytes_invalidos(decoder, raw, code):
    with pytest.raises(ContractError) as err:
        decoder.decode(raw)
    assert err.value.code == code


@pytest.mark.parametrize("change, code", [
    (lambda m: m["data"].pop("mu_id"), "schema"),  # sem identidade
    (lambda m: m["data"]["samples"][0].update(value=-1), "schema"),  # RMS negativo
    (lambda m: m["data"]["samples"][0].update(unit="mA"), "schema"),  # unidade não mapeada
    (lambda m: m.update(extra=1), "schema"),  # campo adicional
    (lambda m: m["source"].update(module=6), "schema"),  # origem incompatível com o tipo
    (lambda m: m.update(sent_at="2026-10-27T21:00:60Z"), "time"),  # segundo 60
    (lambda m: m.update(sent_at="2026-10-27T21:00:00-00:00"), "time"),
])
def test_rejeita_mensagem_fora_do_contrato(decoder, change, code):
    with pytest.raises(ContractError) as err:
        decoder.decode(encode(mutated(change)))
    assert err.value.code == code


def test_rejeita_canal_repetido(decoder):
    message = mutated(lambda m: m["data"]["samples"][1].update(channel="A"))
    with pytest.raises(ContractError) as err:
        to_measurement(decoder.decode(encode(message)))
    assert err.value.code == "duplicate_channel"


def test_rejeita_valor_que_estoura_para_infinito(decoder):
    raw = encode(VALID).replace(b"12.3", b"1e999")
    with pytest.raises(ContractError) as err:
        to_measurement(decoder.decode(raw))
    assert err.value.code == "non_finite"
