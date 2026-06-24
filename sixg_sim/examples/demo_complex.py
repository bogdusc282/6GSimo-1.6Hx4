"""6GSimo — complex demo scenario.

Multi-UE topology with edge and core UPFs, heavier traffic, and overload hooks.
Uses the same single AI control plane as 1.6Hx4 by default.

Run::

    python -m sixg_sim --scenario sixg_sim/examples/demo_complex.py --until 120

Optional env: ``TRAFFIC_RATE_PPS``, ``URLLC_RATE_PPS``, ``CONTROL_PLANE_AI_LATENCY_DIST``.

Post-run metrics (after ``packet_lifecycle.csv`` exists)::

    python sixg_sim/examples/demo_complex.py --measure-only
"""

from __future__ import annotations

import os
from pathlib import Path

from sixg_sim.entities import SMF
from sixg_sim.examples.measure_run import print_post_run_metrics
from sixg_sim.modular import (
    LinkSpec,
    ModularScenarioSpec,
    NetworkNodeSpec,
    TrafficFlowSpec,
    build_modular_simulation,
)
from sixg_sim.simulation import Simulation

_EXAMPLES_DIR = Path(__file__).resolve().parent

# Time / rate helpers used throughout the spec below.
_MS2S = 1e-3  # milliseconds → seconds
_MU_PPS = 800.0  # nominal NF service rate (packets per second) for queueing experiments
_NODE_SERVICE_S = 1.0 / _MU_PPS  # mean time one NF spends on a packet (~1.25 ms)


def tiered_upf_rule_plan(smf: SMF, ue_id: str, sid: int, qos: dict) -> list[tuple[str, list[dict]]]:
    """Install forwarding on edge UPF (near RAN) and core UPF (anchor toward DN).

    UEs 1–2 attach via UPF_EDGE_1; UEs 3–4 via UPF_EDGE_2. User uplink goes
    edge → core → DN; downlink reverses the chain back to the UE's gNB.
    """
    idx = int(str(ue_id).removeprefix("UE"))
    edge = "UPF_EDGE_1" if idx <= 2 else "UPF_EDGE_2"
    ran = f"gNB_{idx}"
    q = dict(qos)
    rules_edge = [
        {"ue_id": ue_id, "session_id": sid, "direction": "UL", "next_hop": "UPF_CORE", "qos": q},
        {"ue_id": ue_id, "session_id": sid, "direction": "DL", "next_hop": ran, "qos": q},
    ]
    rules_core = [
        {"ue_id": ue_id, "session_id": sid, "direction": "UL", "next_hop": smf.dn_id, "qos": q},
        {"ue_id": ue_id, "session_id": sid, "direction": "DL", "next_hop": edge, "qos": q},
    ]
    return [(edge, rules_edge), ("UPF_CORE", rules_core)]


def _env_float(name: str, default: float) -> float:
    """Read a float from the environment, or fall back to *default* if unset / invalid."""
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


# Declarative scenario: nodes, links, traffic, and behaviour flags in one place.
SCENARIO = ModularScenarioSpec(
    # --- Network functions (control plane + user plane) ---
    nodes=(
        NetworkNodeSpec("AMF1", "amf", node_service_s=_NODE_SERVICE_S),
        NetworkNodeSpec(
            "SMF1",
            "smf",
            node_service_s=_NODE_SERVICE_S,
            # SMF talks to these peers during PDU session setup and rule install.
            peer_bindings={
                "upf_id": "UPF_CORE",
                "pcf_id": "PCF1",
                "ran_id": "gNB_1",
                "dn_id": "DN",
            },
        ),
        NetworkNodeSpec("PCF1", "pcf", node_service_s=_NODE_SERVICE_S),
        NetworkNodeSpec("DN", "dn", node_service_s=0.0),  # instant pass-through (no queueing at DN)
        # Four gNBs; each serves one UE. queue_capacity = max packets waiting in the RAN ingress buffer.
        NetworkNodeSpec("gNB_1", "ran", node_service_s=_NODE_SERVICE_S, queue_capacity=40),
        NetworkNodeSpec("gNB_2", "ran", node_service_s=_NODE_SERVICE_S, queue_capacity=40),
        NetworkNodeSpec("gNB_3", "ran", node_service_s=_NODE_SERVICE_S, queue_capacity=40),
        NetworkNodeSpec("gNB_4", "ran", node_service_s=_NODE_SERVICE_S, queue_capacity=40),
        # Edge UPFs sit next to the RAN; core UPF is the session anchor toward the DN.
        NetworkNodeSpec(
            "UPF_EDGE_1",
            "upf",
            node_service_s=_NODE_SERVICE_S,
            peer_bindings={"dn_id": "DN"},
            queue_capacity=80,
        ),
        NetworkNodeSpec(
            "UPF_EDGE_2",
            "upf",
            node_service_s=_NODE_SERVICE_S,
            peer_bindings={"dn_id": "DN"},
            queue_capacity=80,
        ),
        NetworkNodeSpec(
            "UPF_CORE",
            "upf",
            node_service_s=_NODE_SERVICE_S,
            peer_bindings={"dn_id": "DN"},
            queue_capacity=120,
        ),
    ),
    # --- Links: (node_a, node_b, one-way propagation delay in seconds) ---
    links=(
        LinkSpec("AMF1", "gNB_1", 1e-3),
        LinkSpec("AMF1", "gNB_2", 1e-3),
        LinkSpec("AMF1", "gNB_3", 1e-3),
        LinkSpec("AMF1", "gNB_4", 1e-3),
        LinkSpec("AMF1", "SMF1", 1e-3),
        LinkSpec("SMF1", "PCF1", 1e-3),
        LinkSpec("SMF1", "UPF_CORE", 1e-3),
        LinkSpec("SMF1", "UPF_EDGE_1", 1e-3),
        LinkSpec("SMF1", "UPF_EDGE_2", 1e-3),
        # RAN → edge UPF: 2 ms (user-plane uplink from cell site).
        LinkSpec("gNB_1", "UPF_EDGE_1", 2 * _MS2S),
        LinkSpec("gNB_2", "UPF_EDGE_1", 2 * _MS2S),
        LinkSpec("gNB_3", "UPF_EDGE_2", 2 * _MS2S),
        LinkSpec("gNB_4", "UPF_EDGE_2", 2 * _MS2S),
        # Edge → core backhaul: 10 ms (heavier than the radio hop).
        LinkSpec("UPF_EDGE_1", "UPF_CORE", 10 * _MS2S),
        LinkSpec("UPF_EDGE_2", "UPF_CORE", 10 * _MS2S),
        LinkSpec("UPF_CORE", "DN", 0.5 * _MS2S),
    ),
    num_ues=4,
    # Which gNB and AMF each UE registers through (1-based UE index).
    ue_attachment={
        1: ("gNB_1", "AMF1"),
        2: ("gNB_2", "AMF1"),
        3: ("gNB_3", "AMF1"),
        4: ("gNB_4", "AMF1"),
    },
    ue_queue_capacity=20,
    # UE1 and UE2 emit URLLC-style Poisson traffic (override rate with URLLC_RATE_PPS env var).
    ue_urllc_by_index={1: True, 2: True},
    urlcc_rate_pps=_env_float("URLLC_RATE_PPS", 150.0),
    # Explicit UE-to-UE flow: UE3 sends 800 B packets to UE4 at ~120 pkt/s (TRAFFIC_RATE_PPS).
    traffic_flows=(
        TrafficFlowSpec(
            src_ue_index=3,
            dst="UE4",
            rate_pps=_env_float("TRAFFIC_RATE_PPS", 120.0),
            size_bytes=800,
            arrival_process="poisson",
        ),
    ),
    # Packets addressed to another UE are reflected at the DN and routed back through the UPF chain.
    dn_hairpin_ue_traffic=True,
    # Custom SMF hook: install rules on both edge and core UPF (see tiered_upf_rule_plan above).
    smf_rule_plan_fn=tiered_upf_rule_plan,
    # Background load inside UPFs (~25% of capacity) to stress queues alongside user traffic.
    upf_background_mode="poisson",
    upf_background_capacity_pct=25.0,
    # Separate strict-priority vs best-effort queues inside each UPF for user PDUs.
    upf_dual_user_qos_queues=True,
    # When any UPF queue depth hits 8, trigger control-plane overload signalling (min 15 s between events).
    upf_overload_threshold=8,
    upf_overload_cp_min_gap_s=15.0,
    # Extra metrics for the modular “super UPF” overload study (S3-style experiments).
    track_s3_super_upf_metrics=True,
    packet_tracing=True,
    event_logging=True,
)


def build_simulation() -> Simulation:
    return build_modular_simulation(SCENARIO)


def measure_run(
    csv_path: Path | None = None,
    summary_path: Path | None = None,
) -> dict:
    """Measure user latency, control-plane latency, and cost from written run artifacts."""
    csv_path = csv_path or (_EXAMPLES_DIR / "packet_lifecycle.csv")
    summary_path = summary_path or (_EXAMPLES_DIR / "summary.json")
    return print_post_run_metrics(csv_path, summary_path)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--measure-only",
        action="store_true",
        help="Read existing packet_lifecycle.csv (+ summary.json) and print metrics.",
    )
    args = parser.parse_args()
    if not args.measure_only:
        parser.error("Use python -m sixg_sim to run the simulation; pass --measure-only here.")
    measure_run()
