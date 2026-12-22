"""Generate sanitized Before-vs-After convergence chart for Showcase 01 (60 GHz Radar)."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def generate_chart(output_path: Path) -> Path:
    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.2), dpi=160)
    fig.patch.set_facecolor("#0f172a")

    # Panel 1: 1.0 V RF Rail 1.4 A Chirp Transient Vmin (Before vs After ECO)
    ax = axes[0]
    ax.set_facecolor("#1e293b")
    labels = ["Initial\n(0.10mm trace)", "ECO-2 + 3D PI\n(Worst 85°C PVT)"]
    vals = [0.565, 0.9602]
    colors = ["#ef4444", "#22c55e"]
    bars = ax.bar(labels, vals, color=colors, width=0.52, edgecolor="#f8fafc", linewidth=0.8)
    ax.axhline(0.950, color="#facc15", linestyle="--", linewidth=1.4, label="Spec Floor (0.950 V)")
    ax.set_ylim(0.4, 1.12)
    ax.set_ylabel("Minimum Voltage (V)", color="#e2e8f0")
    ax.set_title("1.0 V RF Rail (1.4 A Chirp PVT)", color="#f8fafc", fontweight="bold", fontsize=10)
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.025, f"{v:.3f} V", ha="center", color="#f8fafc", fontweight="bold", fontsize=9)
    ax.legend(loc="lower right", facecolor="#0f172a", labelcolor="#f8fafc", fontsize=8)
    ax.tick_params(colors="#cbd5e1", labelsize=8.5)

    # Panel 2: 60 GHz 7-Port Array Matching & Isolation
    ax = axes[1]
    ax.set_facecolor("#1e293b")
    metrics = ["Worst Port\nS11 (Bare)", "Worst Port\nS11 (Radome)", "TX-RX\nIsolation"]
    m_vals = [-4.95, -13.06, -38.15]
    m_cols = ["#ef4444", "#22c55e", "#38bdf8"]
    bars2 = ax.bar(metrics, m_vals, color=m_cols, width=0.52, edgecolor="#f8fafc", linewidth=0.8)
    ax.axhline(-12.0, color="#facc15", linestyle="--", linewidth=1.2, label="S11 Limit (-12 dB)")
    ax.axhline(-25.0, color="#a78bfa", linestyle=":", linewidth=1.2, label="Iso Limit (-25 dB)")
    ax.set_ylim(-44, 0)
    ax.set_ylabel("Magnitude (dB)", color="#e2e8f0")
    ax.set_title("60 GHz Radome Array EM Closure", color="#f8fafc", fontweight="bold", fontsize=10)
    for b, v in zip(bars2, m_vals):
        ax.text(b.get_x() + b.get_width() / 2, v - 2.8, f"{v:.2f} dB", ha="center", color="#f8fafc", fontweight="bold", fontsize=8.5)
    ax.legend(loc="lower left", facecolor="#0f172a", labelcolor="#f8fafc", fontsize=7.5)
    ax.tick_params(colors="#cbd5e1", labelsize=8.5)

    # Panel 3: System DOA & Inter-Board SI Closure
    ax = axes[2]
    ax.set_facecolor("#1e293b")
    x = np.arange(2)
    width = 0.34
    before = [4.0, 3.636]
    after = [0.28, 3.391]
    ax.bar(x - width / 2, before, width, label="Before Guardrail", color="#ef4444", edgecolor="#f8fafc", linewidth=0.7)
    ax.bar(x + width / 2, after, width, label="After PhyHarness", color="#22c55e", edgecolor="#f8fafc", linewidth=0.7)
    ax.set_xticks(x)
    ax.set_xticklabels(["2D-MIMO DOA\nError (deg, ≤3.0)", "40 MHz FPC SPI\nPeak (V, ≤3.60)"])
    ax.set_ylim(0, 4.8)
    ax.set_title("Cross-Domain System & SI Closure", color="#f8fafc", fontweight="bold", fontsize=10)
    for xi, (bv, av) in enumerate(zip(before, after)):
        ax.text(xi - width / 2, bv + 0.12, f"{bv:.2f}", ha="center", color="#fca5a5", fontsize=8.5, fontweight="bold")
        ax.text(xi + width / 2, av + 0.12, f"{av:.2f}", ha="center", color="#86efac", fontsize=8.5, fontweight="bold")
    ax.legend(loc="upper right", facecolor="#0f172a", labelcolor="#f8fafc", fontsize=8)
    ax.tick_params(colors="#cbd5e1", labelsize=8.5)

    fig.suptitle(
        "PhyHarness Showcase 01 — 60 GHz FMCW 3T4R MIMO Radar Quantitative Convergence (Sanitized)",
        color="#f8fafc",
        fontsize=12,
        fontweight="bold",
        y=0.99,
    )
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return output_path


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "fig_mmwave_convergence_summary.png"
    generate_chart(out)
    print(f"Generated {out}")
