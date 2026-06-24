"""Plot X4 comparison from ``summary_x4_provisioned.json`` and ``summary_x4_ondemand.json``.

Run after::

    python sixg_sim/examples/demo_x4_token_compare.py --compare --until 120

Writes ``x4_compare.svg`` (no extra packages). If matplotlib is installed, also writes
``x4_compare.png``. Always prints a text table to the terminal.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_EXAMPLES_DIR = Path(__file__).resolve().parent

_COLORS = ("#4c78a8", "#f58518")  # provisioned, on-demand


def _load_summary(name: str) -> dict:
    path = _EXAMPLES_DIR / f"summary_x4_{name}.json"
    if not path.is_file():
        print(f"Missing {path} — run demo_x4_token_compare.py --compare first.", file=sys.stderr)
        sys.exit(1)
    return json.loads(path.read_text(encoding="utf-8"))


def _cp(summary: dict) -> dict:
    return summary.get("control_plane") or {}


def _metric_values() -> tuple[list[str], list[float], list[float]]:
    prov = _load_summary("provisioned")
    dem = _load_summary("ondemand")
    cp_p, cp_d = _cp(prov), _cp(dem)
    titles = ["CP latency (s)", "Token wait (s)", "Total cost"]
    prov_vals = [
        float(cp_p.get("avg_cp_latency_s", 0)),
        float(cp_p.get("x4_avg_token_wait_s", 0)),
        float(cp_p.get("llm_cost_total", 0)),
    ]
    dem_vals = [
        float(cp_d.get("avg_cp_latency_s", 0)),
        float(cp_d.get("x4_avg_token_wait_s", 0)),
        float(cp_d.get("llm_cost_total", 0)),
    ]
    return titles, prov_vals, dem_vals


def print_text_table() -> None:
    """Side-by-side metrics in the terminal."""
    prov = _load_summary("provisioned")
    dem = _load_summary("ondemand")
    rows = [
        ("avg CP latency (s)", _cp(prov).get("avg_cp_latency_s"), _cp(dem).get("avg_cp_latency_s")),
        ("avg token wait (s)", _cp(prov).get("x4_avg_token_wait_s"), _cp(dem).get("x4_avg_token_wait_s")),
        ("usage cost", _cp(prov).get("x4_usage_cost"), _cp(dem).get("x4_usage_cost")),
        ("reservation cost", _cp(prov).get("x4_reservation_cost"), _cp(dem).get("x4_reservation_cost")),
        ("total cost", _cp(prov).get("llm_cost_total"), _cp(dem).get("llm_cost_total")),
        ("CP decisions", _cp(prov).get("cp_decision_count"), _cp(dem).get("cp_decision_count")),
    ]
    print("\nX4 — provisioned vs on-demand\n")
    print(f"{'metric':<22} {'provisioned':>14} {'ondemand':>14}")
    print("-" * 52)
    for label, a, b in rows:
        print(f"{label:<22} {float(a or 0):>14.4f} {float(b or 0):>14.4f}")
    print()


def write_svg_chart(path: Path) -> None:
    """Write a simple bar chart as SVG (stdlib only — no matplotlib)."""
    titles, prov_vals, dem_vals = _metric_values()
    width, height = 720, 280
    margin_l, margin_t, margin_b = 48, 44, 36
    panel_w = (width - margin_l - 24) / len(titles)
    chart_h = height - margin_t - margin_b
    bar_w = 28
    gap = 12

    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#fafafa"/>',
        '<text x="360" y="24" text-anchor="middle" font-family="sans-serif" '
        'font-size="14" font-weight="bold">X4 — provisioned vs on-demand</text>',
        f'<rect x="{margin_l + panel_w + 8}" y="34" width="12" height="12" fill="{_COLORS[0]}"/>',
        '<text x="372" y="44" font-family="sans-serif" font-size="11">provisioned</text>',
        f'<rect x="{margin_l + panel_w + 100}" y="34" width="12" height="12" fill="{_COLORS[1]}"/>',
        '<text x="460" y="44" font-family="sans-serif" font-size="11">on-demand</text>',
    ]

    for i, title in enumerate(titles):
        px = margin_l + i * panel_w + panel_w / 2
        ymax = max(prov_vals[i], dem_vals[i], 1e-9) * 1.15
        base_y = margin_t + chart_h
        parts.append(
            f'<text x="{px:.1f}" y="{height - 8}" text-anchor="middle" '
            f'font-family="sans-serif" font-size="11">{title}</text>'
        )
        parts.append(
            f'<line x1="{margin_l + i * panel_w:.1f}" y1="{base_y:.1f}" '
            f'x2="{margin_l + (i + 1) * panel_w - 8:.1f}" y2="{base_y:.1f}" stroke="#ccc"/>'
        )
        for j, val in enumerate((prov_vals[i], dem_vals[i])):
            bh = (val / ymax) * chart_h
            x = margin_l + i * panel_w + 24 + j * (bar_w + gap)
            y = base_y - bh
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w}" height="{bh:.1f}" '
                f'fill="{_COLORS[j]}" rx="2"/>'
            )
            parts.append(
                f'<text x="{x + bar_w / 2:.1f}" y="{y - 4:.1f}" text-anchor="middle" '
                f'font-family="sans-serif" font-size="10">{val:.3f}</text>'
            )

    parts.append("</svg>")
    path.write_text("\n".join(parts), encoding="utf-8")


def _plot_matplotlib_png(path: Path) -> bool:
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        return False

    titles, prov_vals, dem_vals = _metric_values()
    modes = ["provisioned", "on-demand"]
    series = [prov_vals, dem_vals]

    fig, axes = plt.subplots(1, 3, figsize=(10, 4))
    fig.suptitle("X4 — provisioned vs on-demand token throughput")
    for ax, title, p, d in zip(axes, titles, prov_vals, dem_vals, strict=True):
        ax.bar(modes, [p, d], color=list(_COLORS))
        ax.set_title(title)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return True


def plot_charts() -> None:
    svg_out = _EXAMPLES_DIR / "x4_compare.svg"
    write_svg_chart(svg_out)
    print(f"Wrote {svg_out}")

    png_out = _EXAMPLES_DIR / "x4_compare.png"
    if _plot_matplotlib_png(png_out):
        print(f"Wrote {png_out}")
    else:
        print("Tip: open x4_compare.svg in a browser, or install matplotlib in a venv for PNG.")

    print_text_table()


if __name__ == "__main__":
    plot_charts()
