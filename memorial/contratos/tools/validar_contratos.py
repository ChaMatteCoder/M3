"""Verifica artefatos de especificacao. Nao envia UDP nem testa o aplicativo M3."""
from pathlib import Path
from datetime import datetime, timezone
import copy
import json
import math
import re
import sys
import importlib.metadata
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

ROOT = Path(__file__).resolve().parents[1]
TIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$")


def pairs(items):
    result = {}
    for k, v in items:
        if k in result:
            raise ValueError("duplicate JSON key: " + k)
        result[k] = v
    return result


def constant(token):
    raise ValueError("non-JSON constant: " + token)


def finite(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("non-finite number")
    return value


def loads(data):
    if isinstance(data, bytes):
        if len(data) > 4096:
            raise ValueError("datagram size limit")
        data = data.decode("utf-8", errors="strict")
    return json.loads(data, object_pairs_hook=pairs, parse_constant=constant, parse_float=finite)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=pairs,
                      parse_constant=constant, parse_float=finite)


def check_times(value, depth=0):
    if depth > 16:
        raise ValueError("JSON depth limit")
    if isinstance(value, dict):
        for key, item in value.items():
            if key.endswith("_at") and item is not None:
                if not isinstance(item, str) or not TIME.fullmatch(item) or item.endswith("-00:00"):
                    raise ValueError("timestamp syntax/unknown offset")
                # Supported subset: seconds 00..59, fractional precision <= 6.
                datetime.fromisoformat(item.replace("Z", "+00:00"))
            check_times(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            check_times(item, depth + 1)
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError("non-finite number")


schema = load(ROOT / "schemas/messages.schema.json")
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema)
catalog = load(ROOT / "config/catalog.demo.json")
network = load(ROOT / "config/network.local.json")


def validate(value):
    validator.validate(value)
    check_times(value)
    if value["type"] == "measurement":
        channels = [s["channel"] for s in value["data"]["samples"]]
        if len(channels) != len(set(channels)):
            raise ValueError("duplicate channel")
    if value["type"] == "command":
        # Contextual check for this configured demonstration, beyond JSON Schema.
        if value["data"]["switch_id"] not in {q["id"] for q in catalog["switches"]}:
            raise ValueError("command target not configured")
    return value


def wire(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


examples = {p.name: load(p) for p in sorted((ROOT / "examples").glob("*.json"))}
results = []
for name, value in examples.items():
    validate(loads(wire(value)))
    assert load(ROOT / "examples_tex" / name) == value
    assert len(wire(value)) <= 1200, (name, len(wire(value)))
    results.append({"case": name, "category": "canonical_fixture", "result": "pass", "compact_bytes": len(wire(value))})

base = examples["01_measurement.json"]
mutations = []


def negative(name, change, source=base):
    value = copy.deepcopy(source)
    change(value)
    mutations.append((name, value))


negative("unsupported_version", lambda x: x.update(version="2.0"))
negative("unsupported_type", lambda x: x.update(type="anything"))
negative("source_role_mismatch", lambda x: x["source"].update(module=5))
negative("timestamp_without_offset", lambda x: x.update(sent_at="2026-10-27T21:00:00"))
negative("invalid_calendar_date", lambda x: x.update(sent_at="2026-02-30T21:00:00Z"))
negative("unknown_offset", lambda x: x.update(sent_at="2026-10-27T21:00:00-00:00"))
negative("negative_rms", lambda x: x["data"]["samples"][0].update(value=-1))
negative("boolean_as_number", lambda x: x["data"]["samples"][0].update(value=True))
negative("wrong_canonical_unit", lambda x: x["data"]["samples"][0].update(unit="mA"))
negative("instantaneous_as_rms", lambda x: x["data"]["samples"][0].update(quantity="current_instantaneous"))
negative("duplicate_channel", lambda x: x["data"]["samples"][1].update(channel="A"))
negative("unknown_extra_field", lambda x: x.update(undocumented=True))
negative("negative_sequence", lambda x: x.update(sequence=-1))
negative("duplicate_affected_id", lambda x: x["data"].update(affected_asset_ids=["g1-casa-001", "g1-casa-001"]), examples["03_geographic_event.json"])
negative("unknown_command_target", lambda x: x["data"].update(switch_id="not-configured"), examples["05_command_open.json"])
negative("non_idempotent_toggle_not_supported", lambda x: x["data"].update(action="toggle"), examples["05_command_open.json"])
negative("rejected_ack_without_reason", lambda x: x["data"].update(status="rejected", reason=None), examples["06_command_ack.json"])
for name, value in mutations:
    try:
        validate(loads(wire(value)))
    except (ValueError, ValidationError, UnicodeDecodeError) as exc:
        results.append({"case": name, "category": "negative_fixture", "result": "pass", "rejected_by": type(exc).__name__})
    else:
        raise AssertionError("negative fixture accepted: " + name)

for name, raw in [("duplicate_keys", b'{"a":1,"a":2}'), ("nonfinite_literal", b'{"a":NaN}'),
                  ("overflow_float", b'{"a":1e999}'), ("invalid_utf8", b'\xff'),
                  ("truncated_json", b'{"protocol":'), ("oversized_datagram", b' ' * 4097)]:
    try:
        loads(raw)
    except (ValueError, UnicodeDecodeError):
        results.append({"case": name, "category": "negative_syntax", "result": "pass"})
    else:
        raise AssertionError("invalid raw accepted: " + name)

# Referential consistency of the catalog. New incoming MUs are not required to be in it.
assets = {a["id"] for a in catalog["assets"]}
nodes = {n["id"] for n in catalog["nodes"]}
assert len(assets) == len(catalog["assets"])
assert len(nodes) == len(catalog["nodes"])
assert len({q["id"] for q in catalog["switches"]}) == len(catalog["switches"])
assert len({m["id"] for m in catalog["mus"]}) == len(catalog["mus"])
assert all(m["asset_id"] in assets for m in catalog["mus"])
assert all(q["asset_id"] in assets and q["id"] in nodes for q in catalog["switches"])
assert all(q["route"] in network["routes"] for q in catalog["switches"])
assert all(route in network["routes"] for route in network["command_return_routes"].values())
assert all(e["from"] in nodes and e["to"] in nodes for e in catalog["edges"])
for asset in catalog["assets"]:
    p = asset["position"]
    assert -90 <= p["lat"] <= 90 and -180 <= p["lon"] <= 180
    assert -19 < p["lat"] < -18 and -49 < p["lon"] < -48  # only the synthetic regional fixture
event = examples["03_geographic_event.json"]["data"]
assert set(event["affected_asset_ids"]) <= assets
assert event["event_code"] in {e["code"] for e in catalog["event_types"]}
cmd = examples["05_command_open.json"]["data"]
ack = examples["06_command_ack.json"]["data"]
state = examples["07_switch_state_after_command.json"]["data"]
assert cmd["command_id"] == ack["command_id"] == state["command_id"]
assert cmd["switch_id"] == ack["switch_id"] == state["switch_id"]
assert cmd["action"] == "open" and state["position"] == "open"
profile = load(ROOT / "profiles/external_rms_ma.example.json")
external = load(ROOT / "examples_external/measurement_ma.json")
assert profile["mu_id_map"][external["relay"]] == base["data"]["mu_id"]
for sample in base["data"]["samples"]:
    path = profile["sample_paths"][sample["channel"]].split(".")
    value = external
    for part in path:
        value = value[part]
    assert math.isclose(value * profile["scale"], sample["value"], rel_tol=1e-12)
results.append({"case": "catalog_correlations_and_static_mapping", "category": "cross_artifact", "result": "pass"})

report = {"document": "ARQ-M3-001 / ICD-M3-001", "checked_at_utc": datetime.now(timezone.utc).isoformat(),
          "jsonschema_version": importlib.metadata.version("jsonschema"),
          "scope": "Static specification artifacts only. No UDP receiver, UI, command actuator, latency or product test executed.",
          "cases": results, "total": len(results), "passed": len(results),
          "max_canonical_compact_bytes": max(len(wire(v)) for v in examples.values())}
dest = ROOT / "verification/spec_check.json"
dest.parent.mkdir(parents=True, exist_ok=True)
dest.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f'{len(examples)} canonical fixtures; {len(mutations)+6} invalid cases rejected; cross-artifact check passed.')
print(f'Maximum compact fixture: {report["max_canonical_compact_bytes"]} bytes. Total checks: {len(results)}.')
print("Only specification artifacts checked; no M3 product behavior or performance proven.")
