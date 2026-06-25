"""X4 lab — provisioned vs on-demand AI token throughput.

Cas d'usage X4: compare how **fixed reserved token rate** vs **dynamic token
consumption** affects AI control-plane latency, cost, and stability.

This scenario reuses the multi-UE ``demo_complex`` topology (heavy traffic +
UPF overload hooks). The only change is the X4 token gate on the AI control
plane (see ``sixg_sim/x4_token_policy.py``).

Quick start — one strategy
--------------------------

::

    X4_TOKEN_MODE=provisioned \\
      python -m sixg_sim --scenario sixg_sim/examples/demo_x4_token_compare.py --until 120

::

    X4_TOKEN_MODE=ondemand \\
      python -m sixg_sim --scenario sixg_sim/examples/demo_x4_token_compare.py --until 120

Compare both strategies (writes ``summary_x4_provisioned.json`` and
``summary_x4_ondemand.json``)::

    python sixg_sim/examples/demo_x4_token_compare.py --compare --until 120

Optional PNG (needs matplotlib in a venv; SVG works without any install)::

    python sixg_sim/examples/plot_x4_compare.py

Generate more AI load (recommended for visible token waits)::

    CP_EVENT_DRIVEN_ENABLED=1 CP_EVENT_MIN_INTERVAL_S=10 \\
      python sixg_sim/examples/demo_x4_token_compare.py --compare --until 120

Environment variables
---------------------

``X4_TOKEN_MODE``
    ``provisioned`` (default) or ``ondemand``.
``X4_TOKEN_RATE``
    Peak throughput in tokens/second (default ``4000``).
``X4_TOKEN_BURST``
    On-demand burst buffer size in tokens (default ``6000``).
``X4_TOKENS_PER_DECISION``
    Tokens per AI decision (default: ``CP_TOKENS_INPUT`` + ``CP_TOKENS_OUTPUT``).
``X4_PRICE_RESERVED_PER_1M_TOK_S``
    Reservation cost for provisioned pipe ($/1M token-seconds, default ``2.0``).
``X4_ONDEMAND_PRICE_MULT``
    Multiplier on usage cost for on-demand (default ``1.25``).
``X4_USE_OLLAMA_LATENCY``
    If ``1``, use Ollama inference duration as AI processing latency in X4.
``OLLAMA_MODEL``
    Ollama model tag when ``X4_USE_OLLAMA_LATENCY=1`` (default ``llama3.2``).
``OLLAMA_BASE_URL``
    Ollama API base URL (default ``http://127.0.0.1:11434``).
``OLLAMA_TIMEOUT_S``
    Ollama request timeout in seconds (default ``30``).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Allow ``python sixg_sim/examples/demo_x4_token_compare.py`` without ``pip install -e .``
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from sixg_sim.examples.demo_complex import SCENARIO
from sixg_sim.examples.measure_run import print_post_run_metrics
from sixg_sim.modular import build_modular_simulation
from sixg_sim.simulation import Simulation
from sixg_sim.x4_token_policy import attach_x4_control_plane

_EXAMPLES_DIR = Path(__file__).resolve().parent


def build_simulation() -> Simulation:
    """Build the complex demo topology with the X4 token-gated AI control plane."""
    sim = build_modular_simulation(SCENARIO)
    attach_x4_control_plane(sim)
    return sim


def measure_run(
    csv_path: Path | None = None,
    summary_path: Path | None = None,
) -> dict:
    """Measure user latency, control-plane latency, and cost from written run artifacts."""
    csv_path = csv_path or (_EXAMPLES_DIR / "packet_lifecycle.csv")
    summary_path = summary_path or (_EXAMPLES_DIR / "summary.json")
    return print_post_run_metrics(csv_path, summary_path)


def _run_one_mode(mode: str, until: float) -> dict:
    """Run simulation for one X4 mode and return the summary payload."""
    os.environ["X4_TOKEN_MODE"] = mode
    ollama_cfg_set = bool((os.environ.get("OLLAMA_MODEL") or "").strip() or (os.environ.get("OLLAMA_BASE_URL") or "").strip())
    ollama_latency_enabled = (os.environ.get("X4_USE_OLLAMA_LATENCY", "").strip().lower() in ("1", "true", "yes", "on"))
    sim = build_simulation()
    sim.run(until=until)
    from sixg_sim.control_plane import control_plane_summary_for_sim
    from sixg_sim.entities import DataNetwork

    cp_sum = control_plane_summary_for_sim(sim) or {}
    dn_received = sum(
        getattr(ent, "packets_received", 0)
        for ent in sim.entities.values()
        if isinstance(ent, DataNetwork)
    )
    print(f"\n=== X4 mode={mode} finished t={sim.time:.3f}s DN packets={dn_received} ===")
    if cp_sum:
        print(
            f"  decisions={cp_sum.get('cp_decision_count', 0)}, "
            f"avg_cp_latency_s={cp_sum.get('avg_cp_latency_s', 0):.6f}, "
            f"x4_avg_token_wait_s={cp_sum.get('x4_avg_token_wait_s', 0):.6f}, "
            f"llm_cost_total={cp_sum.get('llm_cost_total', 0):.6f}"
        )
        if ollama_cfg_set and not ollama_latency_enabled:
            print("  note: OLLAMA_* is set, but X4_USE_OLLAMA_LATENCY is off (using modeled latency).")
        if cp_sum.get("x4_use_ollama_latency", False):
            samples = int(cp_sum.get("x4_ollama_latency_samples", 0) or 0)
            failures = int(cp_sum.get("x4_ollama_latency_failures", 0) or 0)
            if samples > 0:
                print(
                    f"  ollama latency applied: model={cp_sum.get('x4_ollama_model', '')}, "
                    f"samples={samples}, avg={cp_sum.get('x4_avg_ollama_latency_s', 0.0):.6f}s, "
                    f"failures={failures}"
                )
            else:
                print(
                    "  ollama latency enabled, but no successful inference sample "
                    "(modeled fallback used)."
                )
    return {
        "x4_token_mode": mode,
        "until_s": until,
        "sim_time_s": float(sim.time),
        "dn_packets": dn_received,
        "control_plane": dict(cp_sum),
    }


def compare_modes(until: float = 120.0) -> None:
    """Run provisioned and on-demand back-to-back and save comparison JSON files."""
    results: dict[str, dict] = {}
    for mode in ("provisioned", "ondemand"):
        results[mode] = _run_one_mode(mode, until)
        out = _EXAMPLES_DIR / f"summary_x4_{mode}.json"
        out.write_text(json.dumps(results[mode], indent=2), encoding="utf-8")
        print(f"  wrote {out}")

    print("\n--- X4 comparison (higher token wait / CP latency under on-demand is expected) ---")
    for mode in ("provisioned", "ondemand"):
        cp = results[mode]["control_plane"]
        print(
            f"  {mode:12s}  avg_cp_latency={cp.get('avg_cp_latency_s', 0):.4f}s  "
            f"token_wait={cp.get('x4_avg_token_wait_s', 0):.4f}s  "
            f"cost={cp.get('llm_cost_total', 0):.4f}"
        )
    print("\nRun: python sixg_sim/examples/plot_x4_compare.py")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compare",
        action="store_true",
        help="Run both X4 modes and write summary_x4_provisioned.json / summary_x4_ondemand.json.",
    )
    parser.add_argument("--until", type=float, default=120.0, help="Simulation horizon (s)")
    parser.add_argument(
        "--measure-only",
        action="store_true",
        help="Read existing packet_lifecycle.csv (+ summary.json) and print metrics.",
    )
    args = parser.parse_args()
    if args.measure_only:
        measure_run()
    elif args.compare:
        compare_modes(until=args.until)
    else:
        parser.error(
            "Use python -m sixg_sim for a single run, or pass --compare / --measure-only here."
        )
