"""Isolated Visual Red-Team Critic (Double-Blind PCB Raster Inspector).

Enforces strict context isolation: the layout author agent NEVER grades its own PCB.
Instead, this module renders a semi-transparent composite PNG (e.g. L1 RF traces overlaid
on L2 reference GND planes + vias + flagged pathology markers) and constructs a zero-history
adversarial inspection packet for an independent multimodal Vision Critic model.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field

from hooks.post_layout_pathology import PathologyReport
from schemas.hardware_ir import PCBGeometry


class VisualRedTeamPacket(BaseModel):
    """Context-stripped prompt & artifact bundle sent to an isolated vision critic."""

    board_id: str
    image_path: str
    layers_rendered: list[str]
    history_stripped: bool = True
    adversarial_system_prompt: str
    checklist: list[str] = Field(default_factory=list)
    deterministic_findings_summary: list[str] = Field(default_factory=list)


def render_layered_pcb_png(
    board: PCBGeometry,
    output_path: Path,
    pathology_report: PathologyReport | None = None,
    title: str | None = None,
) -> Path:
    """Render a headless semi-transparent composite PNG of copper traces, GND planes, and vias."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.patches as patches
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8.2, 6.4), dpi=160)
    fig.patch.set_facecolor("#0f172a")
    w, h = board.board_outline_mm
    ax.set_xlim(-1.0, w + 1.0)
    ax.set_ylim(-1.0, h + 1.0)
    ax.set_aspect("equal")
    ax.set_facecolor("#0f172a")

    # Board outline
    ax.add_patch(patches.Rectangle((0, 0), w, h, fill=False, edgecolor="#94a3b8", linewidth=1.4, linestyle="--"))

    # Reference GND planes (semi-transparent green/teal)
    for pl in board.planes:
        ax.add_patch(
            patches.Rectangle(
                (pl.x_min_mm, pl.y_min_mm),
                pl.x_max_mm - pl.x_min_mm,
                pl.y_max_mm - pl.y_min_mm,
                facecolor="#10b981",
                edgecolor="#34d399",
                alpha=0.22,
                linewidth=0.8,
            )
        )

    # Copper traces by role
    for seg in board.traces:
        if seg.is_rf:
            color, lw, alpha = "#f43f5e", max(2.2, seg.width_mm * 8.0), 0.95
        elif seg.is_high_speed:
            color, lw, alpha = "#38bdf8", max(1.8, seg.width_mm * 7.0), 0.92
        elif seg.is_power:
            color, lw, alpha = "#f59e0b", max(2.0, seg.width_mm * 6.0), 0.85
        else:
            color, lw, alpha = "#cbd5e1", max(1.0, seg.width_mm * 5.0), 0.70
        ax.plot([seg.x1_mm, seg.x2_mm], [seg.y1_mm, seg.y2_mm], color=color, linewidth=lw, alpha=alpha, solid_capstyle="round")

    # Vias
    for via in board.vias:
        is_gnd = via.net_name.upper() in ("GND", "VSS", "PGND", "AGND")
        ax.scatter(
            [via.x_mm],
            [via.y_mm],
            s=28 if is_gnd else 42,
            c="#22c55e" if is_gnd else "#facc15",
            edgecolors="#020617",
            linewidths=0.6,
            zorder=5,
        )

    # Highlight geometric pathology findings with clean non-overlapping callouts
    if pathology_report is not None:
        seen_codes: set[str] = set()
        offsets = [(-0.8, 3.6), (0.8, -3.2), (1.4, 3.0), (1.8, -2.2), (1.6, 1.8), (-2.0, -2.8)]
        label_idx = 0
        for finding in pathology_report.findings:
            lx, ly = finding.location_mm
            ax.add_patch(patches.Circle((lx, ly), radius=1.05, fill=False, edgecolor="#ef4444", linewidth=1.6, linestyle=":"))
            if finding.code not in seen_codes:
                seen_codes.add(finding.code)
                dx, dy = offsets[label_idx % len(offsets)]
                label_idx += 1
                ax.annotate(
                    finding.code,
                    xy=(lx, ly),
                    xytext=(lx + dx, ly + dy),
                    color="#fecaca",
                    fontsize=8.0,
                    fontweight="bold",
                    bbox={"boxstyle": "round,pad=0.25", "facecolor": "#450a0a", "edgecolor": "#ef4444", "alpha": 0.92},
                    arrowprops={"arrowstyle": "->", "color": "#f87171", "lw": 1.1},
                    zorder=8,
                )

    ax.set_xlabel("X (mm)", color="#e2e8f0")
    ax.set_ylabel("Y (mm)", color="#e2e8f0")
    ax.tick_params(colors="#cbd5e1")
    ax.set_title(
        title or f"PhyHarness Visual Red-Team Composite — {board.board_id}",
        color="#f8fafc",
        fontsize=11,
        fontweight="bold",
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(output_path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return output_path


def build_visual_redteam_packet(
    board: PCBGeometry,
    image_path: Path,
    pathology_report: PathologyReport | None = None,
) -> VisualRedTeamPacket:
    """Create a strictly context-isolated adversarial review prompt for a vision critic."""
    layers = sorted({s.layer for s in board.traces} | {p.layer for p in board.planes})
    findings = [f"[{f.code}] {f.message}" for f in (pathology_report.findings if pathology_report else [])]
    return VisualRedTeamPacket(
        board_id=board.board_id,
        image_path=str(image_path),
        layers_rendered=layers,
        history_stripped=True,
        adversarial_system_prompt=(
            "You are an independent Hardware Visual Red-Team Critic with ZERO prior conversation context. "
            "Your sole mandate is to FIND DEFECTS and reject sloppy layouts. Do NOT praise the layout. "
            "Hunt aggressively for: staircase zig-zag routing, unmitered RF 90-degree bends, traces crossing "
            "gaps in the green reference ground plane, asymmetric differential pairs, missing return/stitching "
            "ground vias, and circuitous detours."
        ),
        checklist=[
            "Verify zero staircase/sawtooth traces on all copper layers.",
            "Verify all RF traces (crimson) use chamfered/curved corners and stay 100% over continuous green GND.",
            "Verify high-speed pairs (cyan) remain tightly coupled with symmetric launch geometry.",
            "Verify every signal layer-change via (yellow) has an adjacent green GND return via.",
            "Verify silkscreen/component keepouts and RF antenna clearance are unobstructed.",
        ],
        deterministic_findings_summary=findings,
    )
