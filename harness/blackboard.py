"""Typed Physical Blackboard with A/B Surface Permissions, 3D Spatial Dirty-Flags,
and Bit-Identical Frozen Golden-Zone Hash Locks.

No conversational group chat between agents is permitted; all inter-domain coordination
flows through versioned reads, bounded spatial mutations, and cryptographic lock checks.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from schemas.constitution import ArbitrationDecision
from schemas.hardware_ir import BoundingBox3D, HardwareIR, SurfacePermission
from schemas.risk_compromise_ledger import RiskCompromiseLedger
from schemas.state_manifest import DCPDecisionOption, GateTrafficLight, LaneManifest, StateManifest


GROUND_NET_NAMES = frozenset({"GND", "VSS", "PGND", "AGND"})


class SurfacePermissionError(PermissionError):
    """Raised when an agent attempts to mutate a read-only A-surface boundary."""


class FrozenZoneViolationError(PermissionError):
    """Raised when a post-signoff ECO alters bit-identical frozen RF/high-speed geometry."""


class BlackboardAuditEntry(BaseModel):
    version: int
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    actor: str
    event_type: str
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)


class FrozenZoneSnapshot(BaseModel):
    """Canonical SHA-256 fingerprint of signed-off nets on a board."""

    zone_id: str
    board_id: str
    nets: list[str]
    segment_count: int
    via_count: int
    sha256: str
    per_net_hashes: dict[str, str]
    frozen_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class TypedPhysicalBlackboard:
    """Versioned single source of truth shared across all PhyHarness swimlanes."""

    def __init__(self, ir: HardwareIR, state_path: Path | None = None) -> None:
        self.ir: HardwareIR = ir
        self.state_path = state_path
        self.version: int = 1
        self.dirty_boxes: dict[str, str] = {}  # box_id -> reason
        self.dirty_lanes: set[str] = set()
        self.frozen_zones: dict[str, FrozenZoneSnapshot] = {}
        self.lane_manifests: dict[str, LaneManifest] = {}
        self.arbitrations: list[ArbitrationDecision] = []
        self.audit_log: list[BlackboardAuditEntry] = []
        self.pending_dcp_prompt: str | None = None
        self.dcp_options: list[DCPDecisionOption] = []
        self.signoff_ledger: RiskCompromiseLedger | None = None

        self._record(
            actor="Blackboard",
            event_type="INIT",
            summary=f"Initialized TypedPhysicalBlackboard for {ir.project_id} ({ir.revision})",
        )

    def _record(self, actor: str, event_type: str, summary: str, details: dict[str, Any] | None = None) -> None:
        self.audit_log.append(
            BlackboardAuditEntry(
                version=self.version,
                actor=actor,
                event_type=event_type,
                summary=summary,
                details=details or {},
            )
        )

    # ------------------------------------------------------------------
    # Spatial A/B Surface Locks & 3D Dirty-Flag Propagation
    # ------------------------------------------------------------------

    def register_spatial_box(self, box: BoundingBox3D, actor: str) -> None:
        existing = {b.box_id: i for i, b in enumerate(self.ir.spatial_boxes)}
        if box.box_id in existing:
            prev = self.ir.spatial_boxes[existing[box.box_id]]
            if prev.permission == SurfacePermission.A_SURFACE_READONLY:
                raise SurfacePermissionError(
                    f"Actor '{actor}' cannot mutate A-surface read-only boundary '{box.box_id}'."
                )
            if prev.permission == SurfacePermission.FROZEN_GOLDEN_ZONE:
                raise FrozenZoneViolationError(
                    f"Actor '{actor}' cannot overwrite frozen golden zone '{box.box_id}'."
                )
            self.ir.spatial_boxes[existing[box.box_id]] = box
        else:
            self.ir.spatial_boxes.append(box)
        self.version += 1
        self._record(actor, "SPATIAL_BOX_REGISTERED", f"Registered spatial box {box.box_id} ({box.permission.value})")

    def update_b_surface_box(
        self,
        box_id: str,
        new_box: BoundingBox3D,
        actor: str,
        margin_mm: float = 0.25,
    ) -> list[str]:
        """Update a negotiable B-surface bounding box and mark ONLY intersecting peers DIRTY."""
        idx = next((i for i, b in enumerate(self.ir.spatial_boxes) if b.box_id == box_id), None)
        if idx is None:
            raise KeyError(f"Unknown spatial box '{box_id}'")
        current = self.ir.spatial_boxes[idx]
        if new_box.box_id != box_id:
            raise ValueError(f"Replacement box is named '{new_box.box_id}', expected '{box_id}'.")
        if current.permission == SurfacePermission.A_SURFACE_READONLY:
            raise SurfacePermissionError(
                f"Denied: '{box_id}' is an A-surface read-only industrial design boundary."
            )
        if current.permission == SurfacePermission.FROZEN_GOLDEN_ZONE:
            raise FrozenZoneViolationError(
                f"Denied: '{box_id}' is a frozen golden EM zone. Unfreeze via formal ECO first."
            )

        self.ir.spatial_boxes[idx] = new_box
        self.version += 1

        impacted_boxes: list[str] = []
        for peer in self.ir.spatial_boxes:
            if peer.box_id == box_id:
                continue
            if peer.permission == SurfacePermission.A_SURFACE_READONLY:
                if new_box.intersects(peer, margin_mm=0.0):
                    # Rollback immediately — B-surface negotiation cannot pierce A-surface shell!
                    self.ir.spatial_boxes[idx] = current
                    raise SurfacePermissionError(
                        f"B-surface expansion of '{box_id}' collides with A-surface read-only shell '{peer.box_id}'."
                    )
                continue
            if new_box.intersects(peer, margin_mm=margin_mm):
                impacted_boxes.append(peer.box_id)
                self.dirty_boxes[peer.box_id] = f"Collision/margin violation with expanded '{box_id}' by {actor}"
                self.dirty_lanes.add(peer.owner_lane)
                if peer.owner_lane in self.lane_manifests:
                    lm = self.lane_manifests[peer.owner_lane]
                    if peer.box_id not in lm.dirty_boxes:
                        lm.dirty_boxes.append(peer.box_id)
                    lm.status = GateTrafficLight.YELLOW

        self._record(
            actor=actor,
            event_type="SPATIAL_DIRTY_PROPAGATED",
            summary=f"Updated B-surface box '{box_id}'; dirtied {len(impacted_boxes)} intersecting box(es).",
            details={"box_id": box_id, "impacted_boxes": impacted_boxes},
        )
        return impacted_boxes

    def clear_dirty_box(self, box_id: str, actor: str) -> None:
        self.dirty_boxes.pop(box_id, None)
        for lm in self.lane_manifests.values():
            if box_id in lm.dirty_boxes:
                lm.dirty_boxes.remove(box_id)
        remaining_lanes = {
            b.owner_lane for b in self.ir.spatial_boxes if b.box_id in self.dirty_boxes
        }
        self.dirty_lanes = remaining_lanes
        self.version += 1
        self._record(actor, "SPATIAL_DIRTY_CLEARED", f"Cleared DIRTY flag on '{box_id}' after local re-convergence.")

    # ------------------------------------------------------------------
    # Bit-Identical Frozen Golden-Zone Hash Locks (Zero-Touch RF/USB ECO Gate)
    # ------------------------------------------------------------------

    @staticmethod
    def _canonical_net_fingerprint(ir: HardwareIR, board_id: str, net_name: str) -> tuple[str, int, int]:
        board = ir.boards.get(board_id)
        if board is None:
            raise KeyError(f"Board '{board_id}' not found in HardwareIR.")

        segs = sorted(
            [
                (
                    t.layer,
                    round(t.x1_mm, 4),
                    round(t.y1_mm, 4),
                    round(t.x2_mm, 4),
                    round(t.y2_mm, 4),
                    round(t.width_mm, 4),
                    bool(t.mitered_or_curved),
                )
                for t in board.traces
                if t.net_name == net_name
            ]
        )
        vias = sorted(
            [
                (
                    round(v.x_mm, 4),
                    round(v.y_mm, 4),
                    round(v.drill_mm, 4),
                    round(v.pad_mm, 4),
                    v.start_layer,
                    v.end_layer,
                    bool(v.is_blind_or_buried),
                    # -1.0 = undeclared (keeps the tuples sortable)
                    -1.0 if v.antipad_clearance_mm is None else round(v.antipad_clearance_mm, 4),
                )
                for v in board.vias
                if v.net_name == net_name
            ]
        )
        # Ground reference under the net, clipped to the net's bounding box so that
        # pours growing or shrinking elsewhere on the board do not trip the lock.
        xs = [x for s in segs for x in (s[1], s[3])] + [v[0] for v in vias]
        ys = [y for s in segs for y in (s[2], s[4])] + [v[1] for v in vias]
        ref_planes = sorted(
            (
                p.net_name,
                p.layer,
                round(max(p.x_min_mm, min(xs)), 4),
                round(max(p.y_min_mm, min(ys)), 4),
                round(min(p.x_max_mm, max(xs)), 4),
                round(min(p.y_max_mm, max(ys)), 4),
            )
            for p in board.planes
            if xs
            and p.net_name.upper() in GROUND_NET_NAMES
            and p.x_min_mm <= max(xs)
            and p.x_max_mm >= min(xs)
            and p.y_min_mm <= max(ys)
            and p.y_max_mm >= min(ys)
        )
        payload = json.dumps(
            {"net": net_name, "segs": segs, "vias": vias, "ref_planes": ref_planes}, separators=(",", ":")
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest(), len(segs), len(vias)

    def freeze_golden_zone(self, zone_id: str, board_id: str, nets: list[str], actor: str) -> FrozenZoneSnapshot:
        """Cryptographically freeze signed-off RF / high-speed nets against accidental ECO drift."""
        per_net: dict[str, str] = {}
        total_segs = 0
        total_vias = 0
        for net in sorted(set(nets)):
            digest, n_segs, n_vias = self._canonical_net_fingerprint(self.ir, board_id, net)
            if n_segs + n_vias == 0:
                raise ValueError(f"Cannot freeze net '{net}' on '{board_id}': it has no copper (misspelled net?).")
            per_net[net] = digest
            total_segs += n_segs
            total_vias += n_vias

        combined = hashlib.sha256(
            json.dumps(per_net, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        existing = self.frozen_zones.get(zone_id)
        if existing is not None and (existing.board_id != board_id or existing.sha256 != combined):
            raise FrozenZoneViolationError(
                f"Zone '{zone_id}' is already frozen with different geometry; it cannot be silently re-frozen."
            )

        snap = FrozenZoneSnapshot(
            zone_id=zone_id,
            board_id=board_id,
            nets=sorted(set(nets)),
            segment_count=total_segs,
            via_count=total_vias,
            sha256=combined,
            per_net_hashes=per_net,
        )
        self.frozen_zones[zone_id] = snap
        self.version += 1
        self._record(
            actor=actor,
            event_type="FROZEN_ZONE_LOCKED",
            summary=f"Froze golden zone '{zone_id}' on {board_id}: {len(snap.nets)} nets, {total_segs} segs, {total_vias} vias.",
            details={"zone_id": zone_id, "sha256": combined},
        )
        return snap

    def audit_frozen_zones(self, raise_on_violation: bool = True) -> dict[str, dict[str, str]]:
        """Verify 0-diff bit-identical parity for every frozen golden zone."""
        diffs: dict[str, dict[str, str]] = {}
        for zone_id, snap in self.frozen_zones.items():
            zone_diffs: dict[str, str] = {}
            for net, expected_hash in snap.per_net_hashes.items():
                actual_hash, _, _ = self._canonical_net_fingerprint(self.ir, snap.board_id, net)
                if actual_hash != expected_hash:
                    zone_diffs[net] = f"expected={expected_hash[:12]} actual={actual_hash[:12]}"
            if zone_diffs:
                diffs[zone_id] = zone_diffs

        if diffs and raise_on_violation:
            raise FrozenZoneViolationError(
                f"Frozen golden-zone parity violated! Previously signed-off EM/SI nets were modified: {diffs}"
            )
        return diffs

    # ------------------------------------------------------------------
    # Lane Status, DCP & Minimal Remote State Manifest Export
    # ------------------------------------------------------------------

    def update_lane_status(
        self,
        lane_id: str,
        status: GateTrafficLight,
        active_fidelity: str = "NONE",
        headline_metric: str = "",
        blocking_reason: str | None = None,
    ) -> LaneManifest:
        prev = self.lane_manifests.get(lane_id)
        iteration = (prev.iteration + 1) if prev else 1
        dirty_for_lane = [
            b.box_id for b in self.ir.spatial_boxes if b.owner_lane == lane_id and b.box_id in self.dirty_boxes
        ]
        lm = LaneManifest(
            lane_id=lane_id,
            status=status,
            active_fidelity=active_fidelity,  # type: ignore[arg-type]
            iteration=iteration,
            headline_metric=headline_metric,
            dirty_boxes=dirty_for_lane,
            blocking_reason=blocking_reason,
        )
        self.lane_manifests[lane_id] = lm
        self.version += 1
        self._record(lane_id, "LANE_UPDATED", f"{lane_id} iter={iteration} -> {status.value} ({headline_metric})")
        return lm

    def record_arbitration(self, decision: ArbitrationDecision) -> None:
        self.arbitrations.append(decision)
        self.version += 1
        self._record(
            actor="ConstitutionalArbiter",
            event_type="CONFLICT_ARBITRATED",
            summary=f"{decision.conflict_id}: {decision.ruling} (winner={decision.winning_article_id})",
            details=decision.model_dump(),
        )

    def raise_dcp_decision(self, prompt: str, options: list[DCPDecisionOption], actor: str) -> None:
        self.pending_dcp_prompt = prompt
        self.dcp_options = options
        self.version += 1
        self._record(actor, "DCP_ESCALATION", prompt, {"option_ids": [o.option_id for o in options]})

    def export_state_manifest(self, current_gate: str = "TR2") -> StateManifest:
        lights = [lm.status for lm in self.lane_manifests.values()]
        if self.pending_dcp_prompt or GateTrafficLight.RED in lights:
            overall = GateTrafficLight.RED
        elif self.dirty_boxes or GateTrafficLight.YELLOW in lights:
            overall = GateTrafficLight.YELLOW
        elif lights and all(x == GateTrafficLight.GREEN for x in lights):
            overall = GateTrafficLight.GREEN
        else:
            overall = GateTrafficLight.PENDING

        signoff = self.signoff_ledger.signoff_status.value if self.signoff_ledger else "IN_PROGRESS"
        return StateManifest(
            project_id=self.ir.project_id,
            revision=self.ir.revision,
            current_gate=current_gate,  # type: ignore[arg-type]
            overall_light=overall,
            blackboard_version=self.version,
            frozen_zones_count=len(self.frozen_zones),
            active_dirty_boxes=sorted(self.dirty_boxes.keys()),
            lanes=list(self.lane_manifests.values()),
            pending_dcp_prompt=self.pending_dcp_prompt,
            dcp_options=self.dcp_options,
            signoff_status=signoff,
        )

    def save(self, path: Path | None = None) -> Path:
        target = path or self.state_path
        if target is None:
            raise ValueError("No state_path configured for Blackboard persistence.")
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": self.version,
            "ir": self.ir.model_dump(),
            "dirty_boxes": self.dirty_boxes,
            "frozen_zones": {k: v.model_dump() for k, v in self.frozen_zones.items()},
            "lane_manifests": {k: v.model_dump() for k, v in self.lane_manifests.items()},
            "arbitrations": [a.model_dump() for a in self.arbitrations],
            "audit_log": [e.model_dump() for e in self.audit_log],
        }
        target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return target
