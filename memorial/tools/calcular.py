"""Reproduz contas do memorial. Nao mede o aplicativo M3 nem a rede."""
from pathlib import Path
import csv
import json
import math
import platform
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
P = json.loads((ROOT / "calculos/parametros.json").read_text())
MI = 1024 * 1024
wire = lambda x: json.dumps(x, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
fixtures = [json.loads(p.read_text()) for p in sorted((ROOT / "contratos/examples").glob("*.json"))]
sizes = {}
for x in fixtures:
    sizes[x["type"]] = max(sizes.get(x["type"], 0), len(wire(x)))
assert sizes["measurement"] == 485
assert max(sizes.values()) == 497


def browser_payload(n, samples_per_series, kind):
    series = []
    base_ms = 1793206800000  # Synthetic reference only, not an observed acquisition.
    for mu in range(n):
        for ch in ["A", "B", "C"]:
            pts = [[base_ms + i * 50, round(12.00 + (i % 31) / 100, 2)]
                   for i in range(samples_per_series)]
            series.append({"mu_id": f"g1-mu-{mu+1:03d}", "channel": ch,
                           "unit": "A", "quantity": "current_rms", "points": pts})
    if kind == "snapshot":
        frame = {"type": "snapshot", "revision": 10000, "series": series}
    else:
        frame = {"type": "delta", "from_revision": 10001, "to_revision": 10036, "series": series}
    return len(wire(frame))


def scenario(n):
    tele = n * P["telemetry_packets_per_second_per_mu"]
    cmd = P["commands_per_second"]
    rx = {
        "measurement": tele,
        "protection": P["m2_messages_per_second"],
        "geographic_event": P["m5_messages_per_second"],
        "switch_state_heartbeat": n * P["m6_heartbeat_per_second_per_switch"],
        "command_ack": cmd,
        "switch_state_after_command": cmd
    }
    tx = {"supervisor_state": n * P["m4_heartbeat_per_second_per_asset"] + P["m4_semantic_changes_per_second"],
          "command": cmd}
    type_for = lambda k: "switch_state" if k.startswith("switch_state_") else k
    rx_bytes = sum(rate * sizes[type_for(kind)] for kind, rate in rx.items())
    tx_bytes = sum(rate * sizes[kind] for kind, rate in tx.items())
    rate_in, rate_out = sum(rx.values()), sum(tx.values())
    all_rate = rate_in + rate_out
    payload = rx_bytes + tx_bytes
    overhead = P["ip_udp_overhead_bytes"] + P["ethernet_extra_equivalent_bytes"]
    m3_wire = payload + all_rate * overhead
    # Estimate the configured project fan-out: three consumers for M1 and M2.
    extra_wire = 2 * tele * (sizes["measurement"] + overhead) + 2 * rx["protection"] * (sizes["protection"] + overhead)
    point_count_series = math.ceil(P["window_seconds"] * P["telemetry_packets_per_second_per_mu"] * P["samples_per_channel_per_packet"]) + 1
    points = n * P["channels_per_mu"] * point_count_series
    samples_delta = round(P["ui_period_seconds"] * P["telemetry_packets_per_second_per_mu"])
    full_bytes = browser_payload(n, point_count_series, "snapshot")
    delta_bytes = browser_payload(n, samples_delta, "delta")
    ack = {"type": "ui_ack", "revision": 10036, "view_state_applied": True}
    cpu = (rate_in * P["cpu_message_service_ms"] +
           1/P["ui_period_seconds"] * P["cpu_batch_ms_per_mu"] * n +
           P["ui_clients"] / P["ui_period_seconds"] * P["cpu_client_send_ms_per_mu"] * n +
           rate_out * P["cpu_udp_output_ms"]) / 1000
    q_tele = math.ceil(tele * P["consumer_pause_seconds"] * P["telemetry_burst_factor"])
    q_events = math.ceil(P["burst_events"] + (rx["protection"] + rx["geographic_event"]) * P["consumer_pause_seconds"])
    q_control = math.ceil((rx["switch_state_heartbeat"] + rx["command_ack"] + rx["switch_state_after_command"]) * P["consumer_pause_seconds"] * P["telemetry_burst_factor"])
    q_m4 = math.ceil(P["burst_m4_changes"] + tx["supervisor_state"] * P["consumer_pause_seconds"])
    queue_total = P["telemetry_queue"] + P["event_queue"] + P["control_queue"] + P["m4_queue"]
    memory = {
        "series_python_budget": points * P["python_point_budget_bytes"],
        "projection_compact_budget": points * P["point_compact_bytes"],
        "two_serialized_full_snapshot_buffers": 2 * full_bytes,
        "queue_capacity_budget": queue_total * (P["max_datagram_bytes"] + P["queue_entry_metadata_bytes"]),
        "event_history_budget": P["event_history_entries"] * P["event_entry_budget_bytes"],
        "command_history_budget": P["command_history_entries"] * P["command_entry_budget_bytes"],
        "dedup_capacity_budget": P["dedup_capacity"] * P["dedup_entry_budget_bytes"],
        "websocket_queue_budget": P["ui_clients"] * 2 * delta_bytes,
        "other_structures_reserve": P["other_backend_structures_reserve_mib"] * MI
    }
    return {"mus": n, "rx_rates": rx, "tx_rates": tx, "rx_total_per_second": rate_in,
            "tx_total_per_second": rate_out, "sample_total_per_second": tele*P["channels_per_mu"],
            "rx_payload_bytes_per_second": rx_bytes, "tx_payload_bytes_per_second": tx_bytes,
            "m3_payload_mbps": payload*8/1e6,
            "m3_l3_mbps": (payload+all_rate*P["ip_udp_overhead_bytes"])*8/1e6,
            "m3_wire_hypothesis_mbps": m3_wire*8/1e6,
            "m3_reserved_mbps": m3_wire*8/1e6*P["bandwidth_reserve_factor"],
            "m3_reserved_if_every_packet_1200_bytes_mbps": all_rate*(1200+overhead)*8/1e6*P["bandwidth_reserve_factor"],
            "project_fanout_wire_hypothesis_mbps": (m3_wire+extra_wire)*8/1e6,
            "project_fanout_reserved_mbps": (m3_wire+extra_wire)*8/1e6*P["bandwidth_reserve_factor"],
            "points_per_series": point_count_series, "points_total": points,
            "full_ui_snapshot_bytes_synthetic": full_bytes, "delta_ui_bytes_synthetic": delta_bytes,
            "ui_delta_bytes_per_second_per_client": delta_bytes/P["ui_period_seconds"],
            "ui_ack_bytes_per_second_per_client": len(wire(ack))/P["ui_period_seconds"],
            "ui_naive_full_snapshot_bytes_per_second_per_client": full_bytes/P["ui_period_seconds"],
            "memory_backend_budget_bytes": memory, "memory_backend_subtotal_mib": sum(memory.values())/MI,
            "browser_data_budget_mib_per_client": (points*P["browser_point_budget_bytes"] + full_bytes + P["map_and_other_browser_structures_reserve_mib"]*MI)/MI,
            "queue_required_under_hypotheses": {"telemetry": q_tele,"events":q_events,"control":q_control,"m4":q_m4},
            "telemetry_queue_equivalent_seconds": P["telemetry_queue"]/tele,
            "dedup_entries_for_60s": rate_in*P["dedup_ttl_seconds"],
            "dedup_entries_with_margin": math.ceil(rate_in*P["dedup_ttl_seconds"]*(1+P["dedup_reserve_fraction"])),
            "old_10000_cache_effective_seconds": min(P["dedup_ttl_seconds"],10000/rate_in),
            "cpu_utilization_hypothesis": cpu,
            "test_records_30min": round(rate_in*P["test_duration_seconds"]),
            "test_log_mib_hypothesis": rate_in*P["test_duration_seconds"]*P["log_record_budget_bytes"]/MI}


nominal, stress = scenario(P["nominal_mus"]), scenario(P["stress_mus"])
assert nominal["points_per_series"] == 1201
assert nominal["points_total"] == 28824
assert stress["dedup_entries_with_margin"] <= P["dedup_capacity"]
assert nominal["queue_required_under_hypotheses"]["events"] <= P["event_queue"]
assert nominal["queue_required_under_hypotheses"]["telemetry"] <= P["telemetry_queue"]
assert stress["queue_required_under_hypotheses"]["telemetry"] > 256
assert stress["queue_required_under_hypotheses"]["telemetry"] <= P["telemetry_queue"]
assert stress["queue_required_under_hypotheses"]["control"] <= P["control_queue"]
latency_budget = (P["latency_queue_budget_ms"] + P["latency_normalize_state_budget_ms"] +
                  P["ui_period_seconds"]*1000 + P["latency_serialize_ws_budget_ms"] + P["latency_browser_apply_budget_ms"])
report = {"scope": "Reproducible planning arithmetic and serialized synthetic payload sizes, not product measurements.",
          "payload_sizes_from_canonical_fixtures": sizes, "nominal": nominal, "stress": stress,
          "local_latency_budget_hypothesis_ms": latency_budget,
          "auxiliary_interpreter_sample_not_product": {"python":sys.version.split()[0],
              "platform":platform.system(),"pointer_bits":struct.calcsize('P')*8,
              "tuple_bytes":sys.getsizeof((1793188800000,12.3)),
              "integer_bytes":sys.getsizeof(1793188800000),"float_bytes":sys.getsizeof(12.3)},
          "design_parameters": {"dedup_capacity": "50000; modeled H32 window with 20% entry margin",
                      "telemetry_queue": "512; modeled H32 pause/burst requires 320 entries",
                      "telemetry_max_age_ms": P["telemetry_max_age_ms"],
                      "engineering_baseline": "Project engineering baseline: MEM-M3-001, revision 2.0, 2026-10-30"}}
def clean(value):
    if isinstance(value, float): return round(value, 9)
    if isinstance(value, list): return [clean(x) for x in value]
    if isinstance(value, dict): return {k:clean(v) for k,v in value.items()}
    return value
(ROOT/'calculos/resultados.json').write_text(json.dumps(clean(report),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def num(x,d=2):
    return f'{x:.{d}f}'.replace('.', '{,}')


macros = []
for prefix, data in [('Nom',nominal),('Max',stress)]:
    vals = {'Rx':(data['rx_total_per_second'],1),'Tx':(data['tx_total_per_second'],1),
            'Samples':(data['sample_total_per_second'],0),'Wire':(data['m3_wire_hypothesis_mbps'],3),
            'Reserve':(data['m3_reserved_mbps'],3),'GroupReserve':(data['project_fanout_reserved_mbps'],3),
            'Points':(data['points_total'],0),'SnapshotKiB':(data['full_ui_snapshot_bytes_synthetic']/1024,1),
            'DeltaKiB':(data['delta_ui_bytes_synthetic']/1024,2),
            'UiRateKiB':(data['ui_delta_bytes_per_second_per_client']/1024,2),
            'NaiveMiB':(data['ui_naive_full_snapshot_bytes_per_second_per_client']/MI,2),
            'MemMiB':(data['memory_backend_subtotal_mib'],2),
            'BrowserMiB':(data['browser_data_budget_mib_per_client'],2),
            'Cache':(data['dedup_entries_for_60s'],0),
            'Cpu':(data['cpu_utilization_hypothesis']*100,2),
            'LogMiB':(data['test_log_mib_hypothesis'],2)}
    for key,(v,d) in vals.items():
        macros.append('\\newcommand{\\'+prefix+key+'}{'+num(v,d)+'}')
(ROOT/'calculos/valores.tex').write_text('\n'.join(macros)+'\n',encoding='utf-8')
for row in [nominal,stress]:
    print({k:row[k] for k in ['mus','rx_total_per_second','m3_reserved_mbps','project_fanout_reserved_mbps','full_ui_snapshot_bytes_synthetic','delta_ui_bytes_synthetic','memory_backend_subtotal_mib','queue_required_under_hypotheses','dedup_entries_with_margin','cpu_utilization_hypothesis']})
print('Budget local hipotetico:',latency_budget,'ms. Nenhuma medicao do produto executada.')
