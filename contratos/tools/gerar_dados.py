"""Gera apenas artefatos de especificacao; nao implementa o aplicativo M3."""
from pathlib import Path
import copy
import json

ROOT = Path(__file__).resolve().parents[1]


def save(path, obj):
    dest = ROOT / path
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


identifier = {"type": "string", "minLength": 1, "maxLength": 64,
              "pattern": "^[A-Za-z0-9][A-Za-z0-9_.:-]*$"}
time_value = {"type": ["string", "null"], "format": "date-time",
              "pattern": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$"}


def obj(properties, required=None):
    return {"type": "object", "properties": properties,
            "required": list(properties) if required is None else required,
            "additionalProperties": False}


def ref(name):
    return {"$ref": "#/$defs/" + name}


defs = {
    "id": identifier,
    "time": time_value,
    "nullable_id": {"anyOf": [ref("id"), {"type": "null"}]},
    "source": obj({"module": {"type": "integer", "minimum": 1, "maximum": 6},
                   "node_id": ref("id"), "session_id": ref("id")}),
    "sample": obj({"channel": {"enum": ["A", "B", "C"]},
                   "quantity": {"const": "current_rms"},
                   "value": {"type": "number", "minimum": 0}, "unit": {"const": "A"}}),
    "measurement": obj({"mu_id": ref("id"), "measured_at": ref("time"),
                        "samples": {"type": "array", "minItems": 1, "maxItems": 3,
                                    "items": ref("sample")}}),
    "protection": obj({"mu_id": ref("id"), "protection_id": ref("id"),
                       "function": {"enum": [50, 51]},
                       "state": {"enum": ["trip", "normal", "unknown"]},
                       "observed_at": ref("time")}),
    "geographic_event": obj({"event_id": ref("id"),
                             "event_code": {"type": "integer", "minimum": 0, "maximum": 65535},
                             "occurred_at": ref("time"),
                             "affected_asset_ids": {"type": "array", "minItems": 1,
                                                    "maxItems": 16, "uniqueItems": True,
                                                    "items": ref("id")}}),
    "switch_state": obj({"switch_id": ref("id"),
                         "position": {"enum": ["open", "closed", "unknown"]},
                         "observed_at": ref("time"),
                         "feedback": {"enum": ["software", "contact_sensor", "simulated"]},
                         "command_id": ref("nullable_id")}),
    "command": obj({"command_id": ref("id"), "switch_id": ref("id"),
                    "action": {"enum": ["open", "close"]}}),
    "command_ack": obj({"command_id": ref("id"), "switch_id": ref("id"),
                        "status": {"enum": ["accepted", "rejected", "duplicate"]},
                        "reason": {"type": ["string", "null"], "minLength": 1, "maxLength": 160}}),
    "supervisor_state": obj({"asset_id": ref("id"), "mu_id": ref("nullable_id"),
                             "switch_id": ref("nullable_id"),
                             "position": {"enum": ["open", "closed", "unknown"]},
                             "state_quality": {"enum": ["good", "stale", "unknown"]},
                             "protection_state": {"enum": ["trip", "normal", "unknown"]},
                             "last_command_id": ref("nullable_id"),
                             "last_command_status": {"enum": ["none", "sent", "accepted", "state_observed", "rejected", "unconfirmed"]},
                             "topology_revision": ref("id"), "updated_at": ref("time")})
}

types = {"measurement": [1], "protection": [2], "geographic_event": [5],
         "switch_state": [6], "command": [2, 3], "command_ack": [6],
         "supervisor_state": [3]}
schema = obj({"protocol": {"const": "sctr-json"}, "version": {"const": "1.0"},
              "type": {"enum": list(types)},
              "message_id": {"type": "string", "minLength": 1, "maxLength": 96,
                             "pattern": "^[A-Za-z0-9][A-Za-z0-9_.:-]*$"},
              "source": ref("source"), "sequence": {"type": "integer", "minimum": 0, "maximum": 2147483647},
              "sent_at": ref("time"), "data": {"type": "object"}})
schema.update({"$schema": "https://json-schema.org/draft/2020-12/schema",
               "$id": "urn:ufu:sctr-json:messages:1.0",
               "title": "SCTR-JSON 1.0 - proposta de contrato em 27/10/2026",
               "$comment": "Formato JSON confirmado pelo grupo; estrutura e transporte ainda propostos. Validacao semantica adicional obrigatoria.",
               "$defs": defs,
               "oneOf": [{"properties": {"type": {"const": kind},
                                         "source": {"properties": {"module": {"enum": modules}}},
                                         "data": ref(kind)}} for kind, modules in types.items()],
               "allOf": [{"if": {"properties": {"type": {"const": "command_ack"},
                                                      "data": {"properties": {"status": {"const": "rejected"}}}}},
                          "then": {"properties": {"data": {"properties": {"reason": {"type": "string", "minLength": 1}}}}}}]})
save("schemas/messages.schema.json", schema)


def msg(kind, module, node, seq, data, second=0):
    return {"protocol": "sctr-json", "version": "1.0", "type": kind,
            "message_id": f"{node}-boot01-{seq:06d}",
            "source": {"module": module, "node_id": node, "session_id": "boot01"},
            "sequence": seq, "sent_at": f"2026-10-27T21:00:{second:02d}Z", "data": data}


examples = {
    "01_measurement.json": msg("measurement", 1, "g1-mu-001", 1,
        {"mu_id": "g1-mu-001", "measured_at": "2026-10-27T21:00:00Z",
         "samples": [{"channel": "A", "quantity": "current_rms", "value": 12.3, "unit": "A"},
                     {"channel": "B", "quantity": "current_rms", "value": 11.9, "unit": "A"},
                     {"channel": "C", "quantity": "current_rms", "value": 12.1, "unit": "A"}]}),
    "02_protection.json": msg("protection", 2, "g1-m2", 1,
        {"mu_id": "g1-mu-001", "protection_id": "f50-g1-mu-001", "function": 50,
         "state": "trip", "observed_at": "2026-10-27T21:00:01Z"}, 1),
    "03_geographic_event.json": msg("geographic_event", 5, "g1-m5", 1,
        {"event_id": "alarm-001", "event_code": 101, "occurred_at": "2026-10-27T21:00:02Z",
         "affected_asset_ids": ["g1-casa-001", "g1-casa-002", "g1-casa-003"]}, 2),
    "04_switch_state_initial.json": msg("switch_state", 6, "g1-m6", 1,
        {"switch_id": "g1-q-001", "position": "closed", "observed_at": "2026-10-27T21:00:00Z",
         "feedback": "simulated", "command_id": None}),
    "05_command_open.json": msg("command", 3, "g1-m3", 1,
        {"command_id": "g1-m3-boot01-cmd001", "switch_id": "g1-q-001", "action": "open"}, 3),
    "06_command_ack.json": msg("command_ack", 6, "g1-m6", 2,
        {"command_id": "g1-m3-boot01-cmd001", "switch_id": "g1-q-001", "status": "accepted", "reason": None}, 3),
    "07_switch_state_after_command.json": msg("switch_state", 6, "g1-m6", 3,
        {"switch_id": "g1-q-001", "position": "open", "observed_at": "2026-10-27T21:00:04Z",
         "feedback": "simulated", "command_id": "g1-m3-boot01-cmd001"}, 4),
    "08_supervisor_state.json": msg("supervisor_state", 3, "g1-m3", 2,
        {"asset_id": "g1-casa-001", "mu_id": "g1-mu-001", "switch_id": "g1-q-001",
         "position": "open", "state_quality": "good", "protection_state": "trip",
         "last_command_id": "g1-m3-boot01-cmd001", "last_command_status": "state_observed",
         "topology_revision": "demo-1", "updated_at": "2026-10-27T21:00:04Z"}, 4)
}
new = copy.deepcopy(examples["01_measurement.json"])
new["source"]["node_id"] = "g2-mu-099"
new["message_id"] = "g2-mu-099-boot01-000001"
new["sent_at"] = None
new["data"]["mu_id"] = "g2-mu-099"
new["data"]["measured_at"] = None
examples["09_new_mu_without_clock.json"] = new
for name, value in examples.items():
    save("examples/" + name, value)

catalog = {"revision": "demo-1", "coordinate_system": "WGS84-degrees",
           "positions_status": "synthetic_demo_not_field_survey",
           "map": {"center": {"lat": -18.9185, "lon": -48.2776},
                   "planned_basemap": "IBGE municipal boundary - acquire and record provenance before product demo",
                   "basemap_included": False},
           "assets": [], "mus": [], "switches": [],
           "nodes": [{"id": "bus-001", "label": "Barramento", "kind": "bus"}], "edges": [],
           "event_types": [{"code": 101, "name": "alarme_regional_demonstracao", "status": "proposed"}]}
for n in range(1, 4):
    asset, mu, switch = f"g1-casa-{n:03d}", f"g1-mu-{n:03d}", f"g1-q-{n:03d}"
    catalog["assets"].append({"id": asset, "label": f"Casa {n}", "kind": "load",
                              "position": {"lat": -18.9185 + (n-2)*0.001, "lon": -48.2776+(n-2)*0.001}})
    catalog["mus"].append({"id": mu, "producer_id": mu, "asset_id": asset})
    catalog["switches"].append({"id": switch, "producer_id": "g1-m6", "asset_id": asset, "route": "m6_local"})
    catalog["nodes"] += [{"id": switch, "label": f"Q{n}", "kind": "switch"},
                           {"id": asset, "label": f"Casa {n}", "kind": "load"}]
    catalog["edges"] += [{"from": "bus-001", "to": switch}, {"from": switch, "to": asset}]
save("config/catalog.demo.json", catalog)
save("config/network.local.json", {
    "status": "proposed_not_group_approved", "mode": "individual_loopback",
    "m3_udp_bind": {"host": "127.0.0.1", "port": 53003},
    "m3_http_bind": {"host": "127.0.0.1", "port": 8000},
    "routes": {"m2_local": {"host": "127.0.0.1", "port": 53002},
               "m3_local": {"host": "127.0.0.1", "port": 53003},
               "m4_local": {"host": "127.0.0.1", "port": 53004},
               "m6_local": {"host": "127.0.0.1", "port": 53006}},
    "command_return_routes": {"g1-m2": "m2_local", "g1-m3": "m3_local"},
    "fanout": {"M1": ["m2_local", "m3_local", "m4_local"],
               "M2": ["m3_local", "m4_local", "m6_local"],
               "M3_supervisor_state": ["m4_local"], "M3_command": ["m6_local"],
               "M5_alarm": ["m3_local"], "M6_switch_state": ["m3_local"]},
    "broadcast_enabled": False,
    "lan_policy": "Configure real hosts or directed broadcast per destination port; HTTP remains loopback.",
    "limits": {"max_datagram_bytes": 4096, "target_datagram_bytes": 1200,
               "max_json_depth": 16, "telemetry_queue": 512, "event_queue": 128,
               "control_queue": 32, "m4_output_queue": 128, "max_mus": 32,
               "history_seconds": 60, "events_retained": 2000, "commands_retained": 1000,
               "dedup_entries": 50000, "dedup_ttl_seconds": 60, "ui_update_ms": 200,
               "state_stale_ms": 2000, "telemetry_max_age_ms": 250, "ack_wait_ms": 1000, "state_wait_ms": 2000,
               "automatic_command_retries": 0, "ui_snapshot_limit_bytes": 8388608, "ui_delta_limit_bytes": 1048576, "max_ws_clients": 2, "ws_queue_per_client": 2}
})
save("profiles/external_rms_ma.example.json", {
    "profile_id": "external-rms-ma-demo-1", "status": "declarative_design_not_implemented_loader",
    "selector": {"endpoint_profile": "external-rms-ma-demo-1"},
    "codec": "json", "producer_id": "g1-mu-001",
    "mu_id_map": {"rele-01": "g1-mu-001"},
    "mu_id_path": "relay", "time_path": "timestamp",
    "quantity": "current_rms", "unit_in": "mA", "unit_out": "A", "scale": 0.001,
    "sample_paths": {"A": "currents_rms_ma.a", "B": "currents_rms_ma.b", "C": "currents_rms_ma.c"}
})
save("examples_external/measurement_ma.json", {
    "relay": "rele-01", "timestamp": "2026-10-27T21:00:00Z",
    "currents_rms_ma": {"a": 12300, "b": 11900, "c": 12100}
})
for name, value in examples.items():
    # Equivalent JSON, compact nested objects for readable LaTeX examples.
    lines = ["{"]
    for key, item in value.items():
        if key == "data":
            lines.append('  "data": {')
            fields = list(item.items())
            for i, (field, field_value) in enumerate(fields):
                comma = "," if i < len(fields)-1 else ""
                if isinstance(field_value, list) and field_value and isinstance(field_value[0], dict):
                    lines.append("    " + json.dumps(field) + ": [")
                    for j, row in enumerate(field_value):
                        lines.append("      " + json.dumps(row, ensure_ascii=False) + ("," if j < len(field_value)-1 else ""))
                    lines.append("    ]" + comma)
                else:
                    lines.append("    " + json.dumps(field) + ": " + json.dumps(field_value, ensure_ascii=False) + comma)
            lines.append("  }")
        else:
            lines.append("  " + json.dumps(key) + ": " + json.dumps(item, ensure_ascii=False) + ",")
    lines.append("}")
    dest = ROOT / "examples_tex" / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("Schemas, nove mensagens canonicas, exemplo externo, perfil e configuracoes gerados.")

# Independent integration endpoints; specification generation only.
p = ROOT / "config/network.local.json"
x = json.loads(p.read_text())
x["m5_cep_bind"] = {"host": "127.0.0.1", "port": 53005}
x["integration_profile_status"] = "CEP multipart/session-start accepted; resource caps and performance unproven"
x["m6_integration"] = {"mode": "planned_separate_process_simulator", "feedback": "simulated", "physical_integration": "requires_separate_qualification"}
p.write_text(json.dumps(x, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

# CEP remains a separate external profile.
p = ROOT / "config/network.local.json"
x = json.loads(p.read_text())
x["routes"]["m3_cep_local"] = {"host": "127.0.0.1", "port": 53005}
x["fanout"]["M5_CEP"] = ["m3_cep_local"]
p.write_text(json.dumps(x, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

# Load CEP design limits from its own versioned profile; no network is started.
p = ROOT / "config/network.local.json"
x = json.loads(p.read_text())
x["m5_cep_profile"] = "profiles/m5_cep_v0_4.json"
x["m5_cep_limits"] = json.loads((ROOT/x["m5_cep_profile"]).read_text())["proposed_limits"]
x["integration_profile_status"] = "CEP 0.4 without ACK, periodic full-state and session manifest; runtime capacity unproven"
x["external_profiles"] = {"M1": "profiles/m1_heitor_rms_v0_1.json", "M2": "profiles/m2_uri_v0_1.json"}
x["fanout"]["M3_parameter_100_11"] = ["m2_local"]
x["rms_urgent_projection"] = {"status": "design_not_runtime_implementation", "bucket_ms": 50,
    "values": ["minimum", "maximum", "last"], "maximum_points_per_bucket": 3,
    "maximum_points_per_series_60_seconds": 3601, "preserve_contribution_counts": True}
p.write_text(json.dumps(x, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
