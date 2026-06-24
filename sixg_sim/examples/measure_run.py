"""Post-run metrics from ``packet_lifecycle.csv`` and ``summary.json``.

Call after a simulation finishes and the CLI (or a local ``__main__`` block) has
written the trace CSV. Control-plane latency and LLM cost are read from
``summary.json`` when present; user-plane latency is computed from the CSV.
"""

from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path
from typing import Any


def _read_csv_rows(csv_path: Path) -> list[dict[str, str]]:
    with csv_path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _avg_user_upf_latency_s(rows: list[dict[str, str]]) -> tuple[float | None, int]:
    """Mean UPF sojourn over user-plane ``UPF_LATENCY`` rows."""
    samples: list[float] = []
    for row in rows:
        if row.get("phase") != "UPF_LATENCY" or row.get("plane") != "user":
            continue
        raw = (row.get("latency_upf_s") or "").strip()
        if raw:
            samples.append(float(raw))
    if not samples:
        return None, 0
    return statistics.mean(samples), len(samples)


def _avg_user_e2e_latency_s(rows: list[dict[str, str]]) -> tuple[float | None, int]:
    """Mean UE emit → first DN ingress for user packets that reached the DN."""
    by_tid: dict[str, dict[str, float | None]] = {}
    for row in rows:
        tid = (row.get("trace_id") or "").strip()
        if not tid or row.get("plane") != "user":
            continue
        t = float(row["time_s"])
        slot = by_tid.setdefault(tid, {"create": None, "dn": None})
        phase = row.get("phase", "")
        entity = row.get("at_entity", "")
        if phase == "PACKET_CREATION":
            prev = slot["create"]
            slot["create"] = t if prev is None else min(float(prev), t)
        if phase == "INGRESS" and entity == "DN":
            prev = slot["dn"]
            slot["dn"] = t if prev is None else min(float(prev), t)

    samples: list[float] = []
    for slot in by_tid.values():
        t0, t1 = slot["create"], slot["dn"]
        if t0 is not None and t1 is not None and float(t1) >= float(t0):
            samples.append(float(t1) - float(t0))
    if not samples:
        return None, 0
    return statistics.mean(samples), len(samples)


def _avg_cp_latency_from_csv(rows: list[dict[str, str]]) -> tuple[float | None, int]:
    """Fallback: mean first-to-last span per control-plane ``trace_id``."""
    by_tid: dict[str, list[float]] = {}
    for row in rows:
        tid = (row.get("trace_id") or "").strip()
        if not tid or row.get("plane") != "control":
            continue
        by_tid.setdefault(tid, []).append(float(row["time_s"]))

    spans = [max(ts) - min(ts) for ts in by_tid.values() if ts]
    if not spans:
        return None, 0
    return statistics.mean(spans), len(spans)


def measure_from_files(
    csv_path: str | Path,
    summary_path: str | Path | None = None,
) -> dict[str, Any]:
    """Compute user-plane latency from CSV; CP latency and cost from summary when available."""
    csv_path = Path(csv_path)
    if not csv_path.is_file():
        raise FileNotFoundError(csv_path)

    rows = _read_csv_rows(csv_path)
    avg_upf, n_upf = _avg_user_upf_latency_s(rows)
    avg_e2e, n_e2e = _avg_user_e2e_latency_s(rows)

    avg_cp: float | None = None
    n_cp = 0
    llm_cost: float | None = None
    cp_mode: str | None = None

    summary_path = Path(summary_path) if summary_path is not None else None
    if summary_path is not None and summary_path.is_file():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        cp = summary.get("control_plane") or {}
        if cp:
            avg_cp = float(cp.get("avg_cp_latency_s", 0.0) or 0.0)
            n_cp = int(cp.get("cp_decision_count", cp.get("decision_count", 0)) or 0)
            llm_cost = float(cp.get("llm_cost_total", 0.0) or 0.0)
            cp_mode = cp.get("control_plane_mode")
        if avg_upf is None and summary.get("avg_upf_latency_s") is not None:
            avg_upf = float(summary["avg_upf_latency_s"])
            n_upf = int(summary.get("upf_latency_sample_count", 0) or 0)

    if avg_cp is None:
        avg_cp, n_cp = _avg_cp_latency_from_csv(rows)

    return {
        "avg_user_upf_latency_s": avg_upf,
        "user_upf_sample_count": n_upf,
        "avg_user_e2e_latency_s": avg_e2e,
        "user_e2e_sample_count": n_e2e,
        "avg_cp_latency_s": avg_cp,
        "cp_decision_count": n_cp,
        "llm_cost_total": llm_cost,
        "control_plane_mode": cp_mode,
    }


def print_post_run_metrics(
    csv_path: str | Path,
    summary_path: str | Path | None = None,
) -> dict[str, Any]:
    """Print a short metrics block and return the same numbers as a dict."""
    m = measure_from_files(csv_path, summary_path)
    print("Post-run metrics (from packet_lifecycle.csv" + (
        " + summary.json)" if summary_path and Path(summary_path).is_file() else ")"
    ))
    if m["avg_user_upf_latency_s"] is not None:
        print(
            f"  avg user UPF latency: {m['avg_user_upf_latency_s']:.6f} s"
            f"  ({m['user_upf_sample_count']} samples)"
        )
    if m["avg_user_e2e_latency_s"] is not None:
        print(
            f"  avg user e2e latency (UE → DN): {m['avg_user_e2e_latency_s']:.6f} s"
            f"  ({m['user_e2e_sample_count']} packets)"
        )
    if m["avg_cp_latency_s"] is not None:
        mode = f", mode={m['control_plane_mode']}" if m["control_plane_mode"] else ""
        print(
            f"  avg control-plane latency: {m['avg_cp_latency_s']:.6f} s"
            f"  ({m['cp_decision_count']} decisions{mode})"
        )
    if m["llm_cost_total"] is not None:
        print(f"  LLM cost total: ${m['llm_cost_total']:.6f}")
    return m
