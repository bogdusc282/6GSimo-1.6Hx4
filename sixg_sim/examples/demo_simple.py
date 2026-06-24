"""6GSimo — simple demo scenario (default).

One UE on a classic 5GC-style star: UE → RAN → AMF / SMF / PCF → UPF → data network.

- UE registration and PDU session (control-plane signalling)
- Single AI control plane (default in 6GSimo 1.6Hx4)
- Periodic uplink user traffic toward the DN
- Packet tracing → ``summary.json`` and ``packet_lifecycle.csv`` next to this file

Run::

    sixg-demo
    python -m sixg_sim --until 60

Post-run metrics (after ``packet_lifecycle.csv`` exists)::

    python sixg_sim/examples/demo_simple.py --measure-only
"""

from __future__ import annotations

from pathlib import Path

from sixg_sim.examples.measure_run import print_post_run_metrics
from sixg_sim.scenario import LinkProfile, ScenarioConfig, build_scenario
from sixg_sim.simulation import Simulation

_EXAMPLES_DIR = Path(__file__).resolve().parent


def build_simulation() -> Simulation:
    # build_scenario wires the full topology (UE, RAN, AMF, SMF, PCF, UPF, DN)
    # and starts control-plane + user-plane activity from ScenarioConfig defaults.
    return build_scenario(
        ScenarioConfig(
            # Single subscriber — easiest to follow in packet_lifecycle.csv (trace_id p1, p2, …).
            num_ues=1,
            # Per-link propagation delays (seconds). Defaults: ~0.1 ms radio, 2 ms to AMF, 5 ms UPF→DN, etc.
            link=LinkProfile(),
            # Write one CSV row per hop (LINK_TX, INGRESS, NODE_START, …) for post-run inspection.
            packet_tracing=True,
        )
    )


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
