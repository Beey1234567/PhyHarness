"""Post-Layout Geometric Pathology Scanner (100% Deterministic Pure-Math Hook).

Catches high-frequency layout pathologies that sail right through conventional EDA DRC
with "0 Errors" yet ruin real hardware:
  1. STAIRCASE_ROUTING   : Alternating short zig-zag segments (classic AI auto-router disease)
  2. RF_90DEG_BEND       : Unmitered / uncurved 90-degree corners on RF traces
  3. EXCESS_TORTUOSITY   : Circuitous wandering path length / Euclidean span ratio
  4. SPLIT_PLANE_CROSS   : RF or high-speed trace crossing a gap in its adjacent GND plane
  5. MISSING_RETURN_VIA  : RF/HS layer-transition via lacking a companion GND return via
  6. MISSING_CPWG_STITCH : Long RF trace lacking periodic <= lambda_g/10 GND stitching vias
  7. DANGLING_STUB       : Unterminated open stub branch hanging off an RF/HS net
  8. SW_NODE_DETOUR_OR_VIA : SMPS switching node exceeding compact length budget or changing layers via vias
  9. DIGITAL_CROSSES_RF_PROJECTION : Non-RF digital/switching trace crossing RF/mmWave trace XY projection
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, Field

from schemas.hardware_ir import NetRole, PCBGeometry, PlaneZone, TraceSegment
from schemas.verification import VerificationStatus

Point = tuple[float, float]


class PathologyFinding(BaseModel):
    code: Literal[
        "STAIRCASE_ROUTING",
        "RF_90DEG_BEND",
        "EXCESS_TORTUOSITY",
        "SPLIT_PLANE_CROSS",
        "MISSING_RETURN_VIA",
        "MISSING_CPWG_STITCH",
        "DANGLING_STUB",
        "SW_NODE_DETOUR_OR_VIA",
        "DIGITAL_CROSSES_RF_PROJECTION",
        "VIA_MISSING_ANTIPAD_SHORT",
        "ISOLATION_MOAT_VIOLATION",
        "FEEDBACK_POST_FILTER_TRAP",
    ]
    severity: Literal["ERROR", "WARNING"] = "ERROR"
    board_id: str
    net_name: str
    layer: str
    location_mm: tuple[float, float]
    metric_value: float
    threshold: float
    message: str


class PathologyReport(BaseModel):
    board_id: str
    passed: bool
    status: VerificationStatus = VerificationStatus.PASS
    traces_scanned: int
    findings: list[PathologyFinding] = Field(default_factory=list)
    net_tortuosity: dict[str, float] = Field(default_factory=dict)


def _segment_plane_coverage(seg: TraceSegment, planes: list[PlaneZone], tol: float = 1e-6) -> tuple[float, Point | None]:
    """Exact analytical 1D parametric Liang-Barsky coverage of a trace over rectangular PlaneZones.

    Detects arbitrarily narrow plane splits (even < 0.05 mm) without coarse sampling blind spots.
    Returns (coverage_fraction in [0, 1], first_uncovered_point or None).
    """
    if not planes:
        return 0.0, (round((seg.x1_mm + seg.x2_mm) / 2.0, 3), round((seg.y1_mm + seg.y2_mm) / 2.0, 3))

    dx = seg.x2_mm - seg.x1_mm
    dy = seg.y2_mm - seg.y1_mm
    intervals: list[tuple[float, float]] = []

    for pl in planes:
        t0, t1 = 0.0, 1.0
        p_checks = (
            (-dx, seg.x1_mm - (pl.x_min_mm - tol)),
            (dx, (pl.x_max_mm + tol) - seg.x1_mm),
            (-dy, seg.y1_mm - (pl.y_min_mm - tol)),
            (dy, (pl.y_max_mm + tol) - seg.y1_mm),
        )
        inside = True
        for p, q in p_checks:
            if abs(p) <= 1e-12:
                if q < 0.0:
                    inside = False
                    break
            else:
                r = q / p
                if p < 0.0:
                    if r > t1:
                        inside = False
                        break
                    if r > t0:
                        t0 = r
                else:
                    if r < t0:
                        inside = False
                        break
                    if r < t1:
                        t1 = r
        if inside and t1 >= t0:
            intervals.append((max(0.0, t0), min(1.0, t1)))

    if not intervals:
        return 0.0, (round((seg.x1_mm + seg.x2_mm) / 2.0, 3), round((seg.y1_mm + seg.y2_mm) / 2.0, 3))

    # Merge overlapping parametric intervals in [0, 1]
    intervals.sort()
    merged: list[list[float]] = [[intervals[0][0], intervals[0][1]]]
    for a, b in intervals[1:]:
        if a <= merged[-1][1] + 1e-9:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])

    covered = sum(b - a for a, b in merged)
    if covered >= 1.0 - 1e-6:
        return 1.0, None

    # Locate first uncovered midpoint along t in [0, 1]
    gap_t: float
    if merged[0][0] > 1e-6:
        gap_t = merged[0][0] * 0.5
    elif len(merged) > 1:
        gap_t = 0.5 * (merged[0][1] + merged[1][0])
    else:
        gap_t = 0.5 * (merged[-1][1] + 1.0)
    gap_pt = (round(seg.x1_mm + dx * gap_t, 3), round(seg.y1_mm + dy * gap_t, 3))
    return max(0.0, min(1.0, covered)), gap_pt


def _qpt(x: float, y: float) -> Point:
    return (round(x, 3), round(y, 3))


def _dist(a: Point, b: Point) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _turn_angle_deg(v1: Point, v2: Point) -> tuple[float, float]:
    """Return (unsigned turn angle in [0, 180], signed cross z-component)."""
    n1 = math.hypot(v1[0], v1[1])
    n2 = math.hypot(v2[0], v2[1])
    if n1 < 1e-9 or n2 < 1e-9:
        return 0.0, 0.0
    dot = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    cross = (v1[0] * v2[1] - v1[1] * v2[0]) / (n1 * n2)
    return math.degrees(math.acos(dot)), cross


def _extract_polylines(segments: list[TraceSegment]) -> list[tuple[list[Point], list[TraceSegment]]]:
    """Assemble unordered segments on one (net, layer) into contiguous polylines."""
    adj: dict[Point, list[int]] = defaultdict(list)
    pts_of: list[tuple[Point, Point]] = []
    for i, s in enumerate(segments):
        p1, p2 = _qpt(s.x1_mm, s.y1_mm), _qpt(s.x2_mm, s.y2_mm)
        pts_of.append((p1, p2))
        adj[p1].append(i)
        adj[p2].append(i)

    visited: set[int] = set()
    chains: list[tuple[list[Point], list[TraceSegment]]] = []

    # Prefer starting from degree != 2 vertices (endpoints or T-junctions)
    ordered_nodes = sorted(adj.keys(), key=lambda p: (len(adj[p]) == 2, p))
    for start in ordered_nodes:
        for edge_idx in adj[start]:
            if edge_idx in visited:
                continue
            pts: list[Point] = [start]
            chain_segs: list[TraceSegment] = []
            cur_edge = edge_idx
            cur_pt = start
            while cur_edge is not None and cur_edge not in visited:
                visited.add(cur_edge)
                seg = segments[cur_edge]
                chain_segs.append(seg)
                a, b = pts_of[cur_edge]
                nxt = b if cur_pt == a else a
                pts.append(nxt)
                cur_pt = nxt
                if len(adj[cur_pt]) != 2:
                    break
                next_candidates = [e for e in adj[cur_pt] if e not in visited]
                cur_edge = next_candidates[0] if next_candidates else None
            chains.append((pts, chain_segs))
    return chains


def _point_in_planes(pt: Point, planes: list[PlaneZone]) -> bool:
    x, y = pt
    for pl in planes:
        if pl.x_min_mm - 1e-6 <= x <= pl.x_max_mm + 1e-6 and pl.y_min_mm - 1e-6 <= y <= pl.y_max_mm + 1e-6:
            return True
    return False


def _adjacent_ref_layer(layer: str) -> str:
    mapping = {
        "F.Cu": "In1.Cu",
        "L1": "L2",
        "B.Cu": "In2.Cu",
        "L4": "L3",
        "In1.Cu": "In2.Cu",
        "In2.Cu": "In1.Cu",
    }
    return mapping.get(layer, "In1.Cu")


def _segments_intersect_2d(a: Point, b: Point, c: Point, d: Point) -> bool:
    """Proper 2D XY segment intersection test (excludes shared-endpoint touching)."""
    if min(_dist(a, c), _dist(a, d), _dist(b, c), _dist(b, d)) < 1e-4:
        return False

    def _ccw(p: Point, q: Point, r: Point) -> bool:
        return (r[1] - p[1]) * (q[0] - p[0]) > (q[1] - p[1]) * (r[0] - p[0])

    return _ccw(a, c, d) != _ccw(b, c, d) and _ccw(a, b, c) != _ccw(a, b, d)


def run_post_layout_pathology_scan(
    board: PCBGeometry,
    *,
    staircase_min_alternating_turns: int = 3,
    staircase_max_step_mm: float = 1.2,
    max_rf_tortuosity: float = 1.60,
    max_general_tortuosity: float = 2.50,
    max_return_via_dist_mm: float = 1.00,
    max_cpwg_stitch_pitch_mm: float = 2.00,
    rf_terminal_pads: dict[str, list[Point]] | None = None,
    net_roles: dict[str, NetRole] | None = None,
    switching_net_prefixes: tuple[str, ...] = ("SW_", "BB_L", "LX_"),
    max_sw_node_len_mm: float = 8.0,
    max_sw_node_vias: int = 0,
    forbid_digital_rf_projection_cross: bool = True,
    require_reference_plane: bool = True,
    digital_rf_cross_severity: Literal["ERROR", "WARNING"] = "ERROR",
    require_explicit_via_antipads: bool = False,
) -> PathologyReport:
    """Run all 12 geometric & power-electronics pathology detectors on a PCBGeometry snapshot."""
    findings: list[PathologyFinding] = []
    net_tortuosity: dict[str, float] = {}
    role_map = dict(net_roles or {})
    for seg in board.traces:
        if seg.net_role is not None:
            role_map[seg.net_name] = seg.net_role

    grouped: dict[tuple[str, str], list[TraceSegment]] = defaultdict(list)
    for seg in board.traces:
        grouped[(seg.net_name, seg.layer)].append(seg)

    gnd_vias = [v for v in board.vias if v.net_name.upper() in ("GND", "VSS", "PGND", "AGND")]
    gnd_planes_by_layer: dict[str, list[PlaneZone]] = defaultdict(list)
    for pl in board.planes:
        if pl.net_name.upper() in ("GND", "VSS", "PGND", "AGND"):
            gnd_planes_by_layer[pl.layer].append(pl)

    # 1, 2, 3: Staircase Routing, RF 90-deg Bends, Excess Tortuosity
    for (net_name, layer), segs in grouped.items():
        chains = _extract_polylines(segs)
        is_rf_net = any(s.is_rf for s in segs)
        is_hs_net = any(s.is_high_speed for s in segs)

        for pts, chain_segs in chains:
            if len(pts) < 2:
                continue
            seg_lengths = [_dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
            total_len = sum(seg_lengths)
            span = _dist(pts[0], pts[-1])
            if span > 0.25:
                ratio = total_len / span
                net_tortuosity[f"{net_name}@{layer}"] = max(net_tortuosity.get(f"{net_name}@{layer}", 1.0), round(ratio, 3))
                limit = max_rf_tortuosity if (is_rf_net or is_hs_net) else max_general_tortuosity
                if ratio > limit:
                    findings.append(
                        PathologyFinding(
                            code="EXCESS_TORTUOSITY",
                            severity="ERROR" if (is_rf_net or is_hs_net) else "WARNING",
                            board_id=board.board_id,
                            net_name=net_name,
                            layer=layer,
                            location_mm=pts[len(pts) // 2],
                            metric_value=round(ratio, 3),
                            threshold=limit,
                            message=(
                                f"Net '{net_name}' on {layer} has tortuosity ratio {ratio:.2f}x "
                                f"(len={total_len:.2f} mm vs span={span:.2f} mm, limit {limit:.2f}x)."
                            ),
                        )
                    )

            # Inspect corners along the polyline
            alternating_run = 0
            prev_sign = 0
            staircase_reported = False
            for i in range(len(pts) - 2):
                v1 = (pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
                v2 = (pts[i + 2][0] - pts[i + 1][0], pts[i + 2][1] - pts[i + 1][1])
                angle, cross = _turn_angle_deg(v1, v2)
                sign = 1 if cross > 1e-6 else (-1 if cross < -1e-6 else 0)

                # Detector 2: RF 90-degree unmitered bend
                if (
                    (chain_segs[i].is_rf or chain_segs[i + 1].is_rf)
                    and 82.0 <= angle <= 98.0
                    and not (chain_segs[i].mitered_or_curved or chain_segs[i + 1].mitered_or_curved)
                ):
                    findings.append(
                        PathologyFinding(
                            code="RF_90DEG_BEND",
                            severity="ERROR",
                            board_id=board.board_id,
                            net_name=net_name,
                            layer=layer,
                            location_mm=pts[i + 1],
                            metric_value=round(angle, 2),
                            threshold=45.0,
                            message=(
                                f"Unmitered {angle:.1f}° RF corner on net '{net_name}' at {pts[i + 1]} mm; "
                                "replace with chamfered miter or curved arc."
                            ),
                        )
                    )

                # Detector 1: Staircase / Sawtooth alternating short segments
                short_step = seg_lengths[i] <= staircase_max_step_mm and seg_lengths[i + 1] <= staircase_max_step_mm
                if angle >= 35.0 and short_step and sign != 0:
                    if prev_sign != 0 and sign == -prev_sign:
                        alternating_run += 1
                    else:
                        alternating_run = 1
                    prev_sign = sign
                    if alternating_run >= staircase_min_alternating_turns and not staircase_reported:
                        staircase_reported = True
                        findings.append(
                            PathologyFinding(
                                code="STAIRCASE_ROUTING",
                                severity="ERROR",
                                board_id=board.board_id,
                                net_name=net_name,
                                layer=layer,
                                location_mm=pts[i + 1],
                                metric_value=float(alternating_run + 1),
                                threshold=float(staircase_min_alternating_turns),
                                message=(
                                    f"Staircase/sawtooth routing detected on net '{net_name}' ({layer}) near {pts[i + 1]} mm: "
                                    f"{alternating_run + 1} alternating short turns (<= {staircase_max_step_mm} mm). "
                                    "Apply 45° octilinear post-route smoother."
                                ),
                            )
                        )
                else:
                    alternating_run = 0
                    prev_sign = 0

    # 4. Reference Ground Split-Plane / Missing-Plane Crossing (exact analytical Liang-Barsky)
    for seg in board.traces:
        is_rf_or_hs = seg.is_rf or seg.is_high_speed or role_map.get(seg.net_name) in (
            NetRole.RF_FEED,
            NetRole.RF_RADIATOR,
            NetRole.HIGH_SPEED_DIFF,
        )
        if not is_rf_or_hs:
            continue
        ref_layer = _adjacent_ref_layer(seg.layer)
        ref_planes = gnd_planes_by_layer.get(ref_layer, [])
        if not ref_planes and not require_reference_plane:
            continue
        overlap, first_gap_pt = _segment_plane_coverage(seg, ref_planes)
        if overlap < 1.0 - 1e-6:
            msg_reason = (
                f"has NO reference GND plane on {ref_layer}"
                if not ref_planes
                else f"crosses reference GND plane split on {ref_layer}"
            )
            findings.append(
                PathologyFinding(
                    code="SPLIT_PLANE_CROSS",
                    severity="ERROR",
                    board_id=board.board_id,
                    net_name=seg.net_name,
                    layer=seg.layer,
                    location_mm=first_gap_pt or (seg.x1_mm, seg.y1_mm),
                    metric_value=round(overlap * 100.0, 1),
                    threshold=100.0,
                    message=(
                        f"Trace '{seg.net_name}' on {seg.layer} {msg_reason} "
                        f"(exact analytical projection overlap {overlap * 100.0:.1f}% < 100%)."
                    ),
                )
            )

    # 5. Missing Companion Return Ground Via at RF/HS Layer Transitions
    rf_hs_nets = {s.net_name for s in board.traces if s.is_rf or s.is_high_speed}
    for via in board.vias:
        if via.net_name not in rf_hs_nets:
            continue
        if not gnd_vias:
            min_d = float("inf")
        else:
            min_d = min(_dist((via.x_mm, via.y_mm), (gv.x_mm, gv.y_mm)) for gv in gnd_vias)
        if min_d > max_return_via_dist_mm:
            findings.append(
                PathologyFinding(
                    code="MISSING_RETURN_VIA",
                    severity="ERROR",
                    board_id=board.board_id,
                    net_name=via.net_name,
                    layer=f"{via.start_layer}->{via.end_layer}",
                    location_mm=(via.x_mm, via.y_mm),
                    metric_value=round(min_d, 3) if math.isfinite(min_d) else 999.0,
                    threshold=max_return_via_dist_mm,
                    message=(
                        f"Signal transition via on '{via.net_name}' at ({via.x_mm:.2f}, {via.y_mm:.2f}) mm lacks "
                        f"companion GND return via within {max_return_via_dist_mm:.2f} mm (nearest: {min_d:.2f} mm)."
                    ),
                )
            )

    # 6. CPWG Stitching Ground Via Pitch Check on long RF runs
    for (net_name, layer), segs in grouped.items():
        rf_segs = [s for s in segs if s.is_rf]
        if not rf_segs:
            continue
        total_rf_len = sum(_dist((s.x1_mm, s.y1_mm), (s.x2_mm, s.y2_mm)) for s in rf_segs)
        if total_rf_len >= max_cpwg_stitch_pitch_mm * 1.5:
            nearby_gnd = [
                gv
                for gv in gnd_vias
                if any(
                    _dist((gv.x_mm, gv.y_mm), ((s.x1_mm + s.x2_mm) / 2.0, (s.y1_mm + s.y2_mm) / 2.0)) <= max_cpwg_stitch_pitch_mm
                    for s in rf_segs
                )
            ]
            required_vias = max(2, int(math.floor(total_rf_len / max_cpwg_stitch_pitch_mm)))
            if len(nearby_gnd) < required_vias:
                s0 = rf_segs[0]
                findings.append(
                    PathologyFinding(
                        code="MISSING_CPWG_STITCH",
                        severity="WARNING",
                        board_id=board.board_id,
                        net_name=net_name,
                        layer=layer,
                        location_mm=(s0.x1_mm, s0.y1_mm),
                        metric_value=float(len(nearby_gnd)),
                        threshold=float(required_vias),
                        message=(
                            f"RF trace '{net_name}' ({total_rf_len:.2f} mm) has only {len(nearby_gnd)} nearby GND stitching vias "
                            f"(expected >= {required_vias} for pitch <= {max_cpwg_stitch_pitch_mm:.2f} mm)."
                        ),
                    )
                )

    # 7. Dangling Open Stub Detection on RF/HS nets (T-junction + free endpoint not in terminal pads)
    if rf_terminal_pads is not None:
        for (net_name, layer), segs in grouped.items():
            if net_name not in rf_hs_nets:
                continue
            deg: dict[Point, int] = defaultdict(int)
            for s in segs:
                deg[_qpt(s.x1_mm, s.y1_mm)] += 1
                deg[_qpt(s.x2_mm, s.y2_mm)] += 1
            if not any(d >= 3 for d in deg.values()):
                continue
            pads = rf_terminal_pads.get(net_name, [])
            via_pts = [_qpt(v.x_mm, v.y_mm) for v in board.vias if v.net_name == net_name]
            valid_ends = pads + via_pts
            for pt, d in deg.items():
                if d == 1 and not any(_dist(pt, vp) <= 0.15 for vp in valid_ends):
                    findings.append(
                        PathologyFinding(
                            code="DANGLING_STUB",
                            severity="ERROR",
                            board_id=board.board_id,
                            net_name=net_name,
                            layer=layer,
                            location_mm=pt,
                            metric_value=1.0,
                            threshold=0.0,
                            message=f"Unterminated dangling stub detected on '{net_name}' ({layer}) at {pt} mm.",
                        )
                    )

    # 8. SMPS Switching Node Detour / Layer-Transition Via Guard (semantic NetRole OR prefix)
    def _is_sw_net(net_name: str) -> bool:
        if role_map.get(net_name) == NetRole.SMPS_SWITCH_NODE:
            return True
        if switching_net_prefixes:
            return any(net_name.upper().startswith(p.upper()) for p in switching_net_prefixes)
        return False

    sw_len_by_net: dict[str, float] = defaultdict(float)
    sw_first_pt: dict[str, tuple[str, Point]] = {}
    for s in board.traces:
        if _is_sw_net(s.net_name):
            sw_len_by_net[s.net_name] += _dist((s.x1_mm, s.y1_mm), (s.x2_mm, s.y2_mm))
            sw_first_pt.setdefault(s.net_name, (s.layer, (round(s.x1_mm, 3), round(s.y1_mm, 3))))
    sw_vias_by_net: dict[str, int] = defaultdict(int)
    for v in board.vias:
        if _is_sw_net(v.net_name):
            sw_vias_by_net[v.net_name] += 1
    for sw_net in sorted(set(sw_len_by_net) | set(sw_vias_by_net)):
        tot_l = sw_len_by_net.get(sw_net, 0.0)
        nv = sw_vias_by_net.get(sw_net, 0)
        ly, loc = sw_first_pt.get(sw_net, ("F.Cu", (0.0, 0.0)))
        if tot_l > max_sw_node_len_mm or nv > max_sw_node_vias:
            findings.append(
                PathologyFinding(
                    code="SW_NODE_DETOUR_OR_VIA",
                    severity="ERROR",
                    board_id=board.board_id,
                    net_name=sw_net,
                    layer=ly,
                    location_mm=loc,
                    metric_value=round(tot_l, 2),
                    threshold=max_sw_node_len_mm,
                    message=(
                        f"SMPS switching node '{sw_net}' violates compact hot-loop budget "
                        f"(len={tot_l:.2f} mm vs <= {max_sw_node_len_mm:.1f} mm, vias={nv} vs <= {max_sw_node_vias})."
                    ),
                )
            )

    # 9. Non-RF Digital / Switching Trace Crossing RF/mmWave 2D XY Projection
    if forbid_digital_rf_projection_cross:
        rf_segs_all = [
            s
            for s in board.traces
            if s.is_rf or role_map.get(s.net_name) in (NetRole.RF_FEED, NetRole.RF_RADIATOR)
        ]
        if rf_segs_all:
            reported_pairs: set[tuple[str, str]] = set()
            for ds in board.traces:
                if ds.is_rf or role_map.get(ds.net_name) in (NetRole.RF_FEED, NetRole.RF_RADIATOR, NetRole.GROUND):
                    continue
                if ds.net_name.upper() in ("GND", "VSS", "PGND", "AGND"):
                    continue
                da, db = (ds.x1_mm, ds.y1_mm), (ds.x2_mm, ds.y2_mm)
                for rs in rf_segs_all:
                    if (ds.net_name, rs.net_name) in reported_pairs:
                        continue
                    ra, rb = (rs.x1_mm, rs.y1_mm), (rs.x2_mm, rs.y2_mm)
                    if _segments_intersect_2d(da, db, ra, rb):
                        reported_pairs.add((ds.net_name, rs.net_name))
                        findings.append(
                            PathologyFinding(
                                code="DIGITAL_CROSSES_RF_PROJECTION",
                                severity=digital_rf_cross_severity,
                                board_id=board.board_id,
                                net_name=ds.net_name,
                                layer=ds.layer,
                                location_mm=(round((da[0] + db[0]) / 2.0, 3), round((da[1] + db[1]) / 2.0, 3)),
                                metric_value=1.0,
                                threshold=0.0,
                                message=(
                                    f"Non-RF trace '{ds.net_name}' ({ds.layer}) crosses 2D XY projection of RF trace "
                                    f"'{rs.net_name}' ({rs.layer}); re-route outside RF corridor."
                                ),
                            )
                        )

    # 10. Through-Hole Via Crossing Foreign Inner Copper Plane Without Antipad (hidden DC short!)
    inner_layer_names = {"In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu", "L2", "L3", "cond2", "pc1"}
    for v in board.vias:
        if v.is_blind_or_buried:
            continue
        if v.antipad_clearance_mm is not None and v.antipad_clearance_mm > 0.0:
            continue
        if v.antipad_clearance_mm is None and not (board.isolation_moats or require_explicit_via_antipads):
            continue
        for pl in board.planes:
            if pl.layer not in inner_layer_names or pl.net_name == v.net_name:
                continue
            r = 0.5 * max(v.pad_mm, v.drill_mm)
            if (pl.x_min_mm - r <= v.x_mm <= pl.x_max_mm + r) and (pl.y_min_mm - r <= v.y_mm <= pl.y_max_mm + r):
                findings.append(
                    PathologyFinding(
                        code="VIA_MISSING_ANTIPAD_SHORT",
                        severity="ERROR",
                        board_id=board.board_id,
                        net_name=v.net_name,
                        layer=pl.layer,
                        location_mm=(round(v.x_mm, 3), round(v.y_mm, 3)),
                        metric_value=0.0,
                        threshold=0.20,
                        message=(
                            f"Through-hole via on net '{v.net_name}' at ({v.x_mm:.2f}, {v.y_mm:.2f}) mm penetrates "
                            f"foreign inner plane '{pl.net_name}' ({pl.layer}) with no declared antipad clearance."
                        ),
                    )
                )
                break

    # 11. High-Voltage Reinforced Isolation Moat Intrusion & Minimum Creepage Width Check (IEC 62368-1)
    for moat in board.isolation_moats:
        moat_w = min(moat.x_max_mm - moat.x_min_mm, moat.y_max_mm - moat.y_min_mm)
        if moat_w < moat.required_creepage_mm - 1e-6:
            findings.append(
                PathologyFinding(
                    code="ISOLATION_MOAT_VIOLATION",
                    severity="ERROR",
                    board_id=board.board_id,
                    net_name=moat.moat_id,
                    layer="ALL",
                    location_mm=(round(0.5 * (moat.x_min_mm + moat.x_max_mm), 3), round(0.5 * (moat.y_min_mm + moat.y_max_mm), 3)),
                    metric_value=round(moat_w, 3),
                    threshold=moat.required_creepage_mm,
                    message=(
                        f"Isolation moat '{moat.moat_id}' span {moat_w:.2f} mm < {moat.standard} "
                        f"reinforced creepage limit {moat.required_creepage_mm:.2f} mm."
                    ),
                )
            )
        for pl in board.planes:
            if not (pl.x_max_mm <= moat.x_min_mm + 1e-6 or pl.x_min_mm >= moat.x_max_mm - 1e-6 or pl.y_max_mm <= moat.y_min_mm + 1e-6 or pl.y_min_mm >= moat.y_max_mm - 1e-6):
                findings.append(
                    PathologyFinding(
                        code="ISOLATION_MOAT_VIOLATION",
                        severity="ERROR",
                        board_id=board.board_id,
                        net_name=pl.net_name,
                        layer=pl.layer,
                        location_mm=(round(0.5 * (pl.x_min_mm + pl.x_max_mm), 3), round(0.5 * (pl.y_min_mm + pl.y_max_mm), 3)),
                        metric_value=0.0,
                        threshold=moat.required_creepage_mm,
                        message=(
                            f"Copper plane '{pl.net_name}' ({pl.layer}) intrudes into reinforced isolation moat "
                            f"'{moat.moat_id}' ({moat.standard})."
                        ),
                    )
                )
        for s in board.traces:
            sx0, sx1 = min(s.x1_mm, s.x2_mm), max(s.x1_mm, s.x2_mm)
            sy0, sy1 = min(s.y1_mm, s.y2_mm), max(s.y1_mm, s.y2_mm)
            if not (sx1 <= moat.x_min_mm + 1e-6 or sx0 >= moat.x_max_mm - 1e-6 or sy1 <= moat.y_min_mm + 1e-6 or sy0 >= moat.y_max_mm - 1e-6):
                findings.append(
                    PathologyFinding(
                        code="ISOLATION_MOAT_VIOLATION",
                        severity="ERROR",
                        board_id=board.board_id,
                        net_name=s.net_name,
                        layer=s.layer,
                        location_mm=(round(0.5 * (sx0 + sx1), 3), round(0.5 * (sy0 + sy1), 3)),
                        metric_value=0.0,
                        threshold=moat.required_creepage_mm,
                        message=(
                            f"Copper trace '{s.net_name}' ({s.layer}) crosses reinforced isolation moat '{moat.moat_id}'."
                        ),
                    )
                )

    # 12. Closed-Loop SMPS Feedback Sampled Downstream of Secondary LC Post-Filter (-180 deg Phase Collapse)
    for fb in board.feedback_sense_checks:
        if fb.sampled_after_post_filter:
            findings.append(
                PathologyFinding(
                    code="FEEDBACK_POST_FILTER_TRAP",
                    severity="ERROR",
                    board_id=board.board_id,
                    net_name=fb.feedback_net,
                    layer="SCH",
                    location_mm=(0.0, 0.0),
                    metric_value=1.0,
                    threshold=0.0,
                    message=(
                        f"Closed-loop regulator '{fb.regulator_ref}' samples feedback net '{fb.feedback_net}' "
                        "downstream of a secondary LC post-filter (adds -180 deg phase shift and triggers oscillation); "
                        "relocate sense tap upstream of the post-filter inductor."
                    ),
                )
            )

    has_error = any(f.severity == "ERROR" for f in findings)
    if has_error:
        status = VerificationStatus.FAIL
    elif not (board.traces or board.vias or board.feedback_sense_checks):
        status = VerificationStatus.INCOMPLETE  # nothing was scanned
    else:
        status = VerificationStatus.PASS
    return PathologyReport(
        board_id=board.board_id,
        passed=status == VerificationStatus.PASS,
        status=status,
        traces_scanned=len(board.traces),
        findings=findings,
        net_tortuosity=net_tortuosity,
    )
