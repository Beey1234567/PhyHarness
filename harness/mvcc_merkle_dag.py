"""Git-Style MVCC 3-Way Branching & 3D Coupling-Halo Content-Addressed Merkle Cache.

Key Guarantees:
1. Ancestry-Aware 3-Way MVCC Workspaces (`MVCCWorkspace`):
   - Tracks full multi-parent commit DAG (`parent_commit_ids`) with stored commit snapshots.
   - `merge_branch()` computes the Lowest Common Ancestor (LCA) and performs a true 3-way
     merge across `LCGLayerStack`, `HardwareIR`, `lane_manifests`, and the UNION of
     `frozen_zones` — never clobbering concurrent non-conflicting branch edits or deleting
     golden-zone locks, and raising `MergeConflictError` on genuine write-write conflicts.
2. Physics-Hardened 3D Halo Merkle Cache (`SpatialHaloMerkleCache`):
   - Hashes subscribed LCG parameters, board outline + stackup, target net/3D-box geometry,
     board components, AND every trace (via exact segment-to-rectangle distance, not coarse
     diagonal AABB!), via (including `pad_mm`, `start_layer`, `end_layer`, `is_blind_or_buried`,
     dilated by `pad_mm / 2`), reference plane, and 3D spatial box (via full X/Y/Z
     `BoundingBox3D.intersects()`) inside a `halo_radius_mm` coupling halo.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from collections import deque
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from harness.blackboard import TypedPhysicalBlackboard
from harness.lcg_layers import LCGLayerStack
from schemas.hardware_ir import (
    BoundingBox3D,
    HardwareIR,
    PCBGeometry,
    PlaneZone,
    SurfacePermission,
    TraceSegment,
    Via,
)
from schemas.state_manifest import GateTrafficLight

_MISSING = object()


class MergeConflictError(RuntimeError):
    """Raised when two concurrent MVCC branches modify the same parameter or object incompatibly."""


class MVCCCommit(BaseModel):
    commit_id: str
    branch_name: str
    parent_commit_id: str | None = None
    parent_commit_ids: list[str] = Field(default_factory=list)
    author: str
    message: str
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class _CommitSnapshot:
    def __init__(self, ir: HardwareIR, layers: LCGLayerStack, blackboard: TypedPhysicalBlackboard) -> None:
        self.ir = copy.deepcopy(ir)
        self.layers = layers.clone()
        self.frozen_zones = copy.deepcopy(blackboard.frozen_zones)
        self.lane_manifests = copy.deepcopy(blackboard.lane_manifests)
        self.arbitrations = copy.deepcopy(blackboard.arbitrations)
        self.signoff_ledger = copy.deepcopy(blackboard.signoff_ledger)
        self.dirty_boxes = dict(blackboard.dirty_boxes)
        self.dirty_lanes = set(blackboard.dirty_lanes)
        self.pending_dcp_prompt = blackboard.pending_dcp_prompt
        self.dcp_options = copy.deepcopy(blackboard.dcp_options)


class BranchHeadState:
    """Isolated MVCC branch snapshot holding HardwareIR, LCGLayerStack, and Blackboard state."""

    def __init__(
        self,
        branch_name: str,
        ir: HardwareIR,
        layers: LCGLayerStack,
        head_commit_id: str | None = None,
    ) -> None:
        self.branch_name = branch_name
        self.ir = ir
        self.layers = layers
        self.blackboard = TypedPhysicalBlackboard(self.ir)
        self.head_commit_id = head_commit_id


def _three_way_list_merge(base_list: list[Any], tgt_list: list[Any], src_list: list[Any], key_fn: Any) -> list[Any]:
    """3-way merge of Pydantic object lists keyed by `key_fn` (or canonical JSON fallback)."""
    def _dump(item: Any) -> Any:
        return item.model_dump() if hasattr(item, "model_dump") else item

    base_map = {key_fn(x): (x, _dump(x)) for x in base_list}
    tgt_map = {key_fn(x): (x, _dump(x)) for x in tgt_list}
    src_map = {key_fn(x): (x, _dump(x)) for x in src_list}

    ordered_keys: list[Any] = []
    for k in [*tgt_map.keys(), *src_map.keys()]:
        if k not in ordered_keys:
            ordered_keys.append(k)

    merged: list[Any] = []
    for k in ordered_keys:
        b = base_map.get(k)
        t = tgt_map.get(k)
        s = src_map.get(k)
        b_d = b[1] if b else _MISSING
        t_d = t[1] if t else _MISSING
        s_d = s[1] if s else _MISSING

        if t_d == s_d:
            if t is not None:
                merged.append(copy.deepcopy(t[0]))
        elif s_d == b_d:
            # Source did not touch k -> keep target's addition/edit/deletion
            if t is not None:
                merged.append(copy.deepcopy(t[0]))
        elif t_d == b_d:
            # Target did not touch k -> apply source's addition/edit/deletion
            if s is not None:
                merged.append(copy.deepcopy(s[0]))
        else:
            raise MergeConflictError(f"3-way merge conflict on hardware object key {k!r}.")
    return merged


def _seg_key(t: TraceSegment) -> tuple[Any, ...]:
    return (
        t.net_name,
        t.layer,
        round(t.x1_mm, 4),
        round(t.y1_mm, 4),
        round(t.x2_mm, 4),
        round(t.y2_mm, 4),
        round(t.width_mm, 4),
        bool(t.mitered_or_curved),
    )


def _via_key(v: Via) -> tuple[Any, ...]:
    return (
        v.net_name,
        round(v.x_mm, 4),
        round(v.y_mm, 4),
        round(v.drill_mm, 4),
        round(v.pad_mm, 4),
        v.start_layer,
        v.end_layer,
        bool(v.is_blind_or_buried),
        -1.0 if v.antipad_clearance_mm is None else round(v.antipad_clearance_mm, 4),
    )


# Merge identity per list field. A list field missing from these tables makes the merge
# raise, so a newly added schema field can never be dropped silently.
_IR_LIST_KEYS: dict[str, Any] = {
    "spatial_boxes": lambda x: x.box_id,
    "components": lambda x: (x.board_id, x.refdes),
    "inter_board_links": lambda x: x.link_id,
    "electrical_pins": lambda x: (x.board_id, x.refdes, x.pin_number),
    "em_rf_ports": lambda x: x.port_id,
    "thermal_props": lambda x: x.refdes_or_zone,
    "acoustic_zones": lambda x: x.zone_id,
    "optical_ports": lambda x: x.port_id,
    "compliance_tags": lambda x: x.rule_id,
    "magnetics": lambda x: (x.board_id, x.refdes),
}
_BOARD_LIST_KEYS: dict[str, Any] = {
    "stackup": lambda x: x.name,
    "traces": lambda x: x.object_id,
    "vias": lambda x: x.object_id,
    "planes": lambda x: x.zone_id,
    "isolation_moats": lambda x: x.moat_id,
    "feedback_sense_checks": lambda x: (x.regulator_ref, x.feedback_net),
}


def _merge_value_3way(label: str, base: Any, tgt: Any, src: Any) -> Any:
    if tgt == src or src == base:
        return copy.deepcopy(tgt)
    if tgt == base:
        return copy.deepcopy(src)
    raise MergeConflictError(f"Conflict on {label}: {tgt!r} vs {src!r}.")


def _merge_model_fields_3way(
    label: str, base: BaseModel, tgt: BaseModel, src: BaseModel, list_keys: dict[str, Any], skip: set[str]
) -> dict[str, Any]:
    """3-way merge every declared field of a model except those in `skip`."""
    merged: dict[str, Any] = {}
    for name in type(tgt).model_fields:
        if name in skip:
            continue
        bv, tv, sv = getattr(base, name), getattr(tgt, name), getattr(src, name)
        if isinstance(tv, list):
            if name not in list_keys:
                raise MergeConflictError(f"No merge key registered for list field {label}.{name}.")
            merged[name] = _three_way_list_merge(bv, tv, sv, list_keys[name])
        else:
            merged[name] = _merge_value_3way(f"{label}.{name}", bv, tv, sv)
    return merged


def _merge_dirty_3way(base: dict[str, str], tgt: dict[str, str], src: dict[str, str]) -> dict[str, str]:
    """A flag survives unless one side cleared it and the other side left it untouched."""
    out: dict[str, str] = {}
    for key in [*tgt, *[k for k in src if k not in tgt]]:
        b, t, s = base.get(key), tgt.get(key), src.get(key)
        kept = t if s == b else s if t == b else (t or s)
        if kept is not None:
            out[key] = kept
    return out


class MVCCWorkspace:
    """Git-inspired Multi-Version Concurrency Control manager with 3-way branch merging."""

    def __init__(self, initial_ir: HardwareIR, initial_layers: LCGLayerStack | None = None) -> None:
        self.commits: dict[str, MVCCCommit] = {}
        self._snapshots: dict[str, _CommitSnapshot] = {}
        self.branches: dict[str, BranchHeadState] = {}

        layers = initial_layers.clone() if initial_layers else LCGLayerStack()
        main_state = BranchHeadState("main", copy.deepcopy(initial_ir), layers)
        self.branches["main"] = main_state
        self.commit("main", author="System", message="Initial MVCC workspace baseline")

    def get_branch(self, branch_name: str = "main") -> BranchHeadState:
        if branch_name not in self.branches:
            raise KeyError(f"Unknown MVCC branch '{branch_name}'.")
        return self.branches[branch_name]

    def fork_branch(self, new_branch: str, from_branch: str = "main") -> BranchHeadState:
        """Create a complete isolated copy-on-write branch from an existing branch head."""
        if new_branch in self.branches:
            raise ValueError(f"MVCC branch '{new_branch}' already exists.")
        src = self.get_branch(from_branch)
        forked = BranchHeadState(
            branch_name=new_branch,
            ir=copy.deepcopy(src.ir),
            layers=src.layers.clone(),
            head_commit_id=src.head_commit_id,
        )
        forked.blackboard.frozen_zones = copy.deepcopy(src.blackboard.frozen_zones)
        forked.blackboard.lane_manifests = copy.deepcopy(src.blackboard.lane_manifests)
        forked.blackboard.arbitrations = copy.deepcopy(src.blackboard.arbitrations)
        forked.blackboard.signoff_ledger = copy.deepcopy(src.blackboard.signoff_ledger)
        forked.blackboard.dirty_boxes = copy.deepcopy(src.blackboard.dirty_boxes)
        forked.blackboard.dirty_lanes = set(src.blackboard.dirty_lanes)
        forked.blackboard.pending_dcp_prompt = src.blackboard.pending_dcp_prompt
        forked.blackboard.dcp_options = copy.deepcopy(src.blackboard.dcp_options)
        forked.blackboard.audit_log = copy.deepcopy(src.blackboard.audit_log)
        forked.blackboard.version = src.blackboard.version
        self.branches[new_branch] = forked
        return forked

    def commit(
        self,
        branch_name: str,
        author: str,
        message: str,
        extra_parent_ids: list[str] | None = None,
    ) -> MVCCCommit:
        br = self.get_branch(branch_name)
        composed = br.layers.compose(validate_bounds=True)
        br.blackboard.audit_frozen_zones(raise_on_violation=True)

        parents: list[str] = []
        if br.head_commit_id is not None:
            parents.append(br.head_commit_id)
        for p in extra_parent_ids or []:
            if p not in parents:
                parents.append(p)

        payload = json.dumps(
            {
                "parents": parents,
                "branch": branch_name,
                "ir": br.ir.model_dump(),
                "composed": composed,
                "frozen": {k: v.sha256 for k, v in sorted(br.blackboard.frozen_zones.items())},
                "message": message,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        cid = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
        c_obj = MVCCCommit(
            commit_id=cid,
            branch_name=branch_name,
            parent_commit_id=parents[0] if parents else None,
            parent_commit_ids=parents,
            author=author,
            message=message,
        )
        self.commits[cid] = c_obj
        self._snapshots[cid] = _CommitSnapshot(br.ir, br.layers, br.blackboard)
        br.head_commit_id = cid
        return c_obj

    def _ancestors_with_depth(self, start_cid: str | None) -> dict[str, int]:
        dist: dict[str, int] = {}
        if start_cid is None:
            return dist
        q: deque[tuple[str, int]] = deque([(start_cid, 0)])
        while q:
            cid, d = q.popleft()
            if cid in dist:
                continue
            dist[cid] = d
            c = self.commits.get(cid)
            if c is not None:
                for p in c.parent_commit_ids:
                    q.append((p, d + 1))
        return dist

    def _find_lca(self, cid_a: str | None, cid_b: str | None) -> str | None:
        anc_a = self._ancestors_with_depth(cid_a)
        anc_b = self._ancestors_with_depth(cid_b)
        common = set(anc_a) & set(anc_b)
        if not common:
            return None
        return min(common, key=lambda c: anc_a[c] + anc_b[c])

    def diff_composed(self, branch_a: str, branch_b: str) -> dict[str, tuple[Any, Any]]:
        """Return parameter diffs {key_path: (val_in_a, val_in_b)} between two branches."""
        ca = self.get_branch(branch_a).layers.compose(validate_bounds=False)
        cb = self.get_branch(branch_b).layers.compose(validate_bounds=False)
        diffs: dict[str, tuple[Any, Any]] = {}
        for k in sorted(set(ca) | set(cb)):
            if ca.get(k, _MISSING) != cb.get(k, _MISSING):
                diffs[k] = (ca.get(k), cb.get(k))
        return diffs

    @staticmethod
    def _merge_layers_3way(base: LCGLayerStack, tgt: LCGLayerStack, src: LCGLayerStack) -> LCGLayerStack:
        out = tgt.clone()
        # L0 sacred facts: allow additive identical locks, forbid conflicting L0 facts
        for k, v in src._sacred_l0.items():
            if k in out._sacred_l0 and out._sacred_l0[k] != v:
                raise PermissionError(f"Cannot merge branch with divergent L0 sacred fact '{k}'!")
            out._sacred_l0[k] = copy.deepcopy(v)

        # 3-way merge flat dicts (_l1_stub_defaults, _l1_bounds)
        for attr in ("_l1_stub_defaults", "_l1_bounds"):
            b_d = getattr(base, attr)
            t_d = getattr(out, attr)
            s_d = getattr(src, attr)
            for k in list(set(b_d) | set(t_d) | set(s_d)):
                bv = b_d.get(k, _MISSING)
                tv = t_d.get(k, _MISSING)
                sv = s_d.get(k, _MISSING)
                if tv == sv or sv == bv:
                    continue
                if tv == bv:
                    if sv is _MISSING:
                        t_d.pop(k, None)
                    else:
                        t_d[k] = copy.deepcopy(sv)
                else:
                    raise MergeConflictError(f"3-way LCG conflict on '{attr}[{k}]': target={tv!r} vs source={sv!r}.")

        # 3-way merge sublayers (_l2_sublayers, _l3_overlays) at individual opinion key granularity
        for attr in ("_l2_sublayers", "_l3_overlays"):
            b_layers = getattr(base, attr)
            t_layers = getattr(out, attr)
            s_layers = getattr(src, attr)
            for lid in [*t_layers.keys(), *[x for x in s_layers.keys() if x not in t_layers]]:
                bl = b_layers.get(lid)
                tl = t_layers.get(lid)
                sl = s_layers.get(lid)
                if sl is None:
                    if bl is not None and tl is not None and tl.opinions == bl.opinions:
                        t_layers.pop(lid, None)
                    continue
                if tl is None:
                    if bl is None or sl.opinions != bl.opinions:
                        t_layers[lid] = copy.deepcopy(sl)
                    continue
                # Both branches have sublayer `lid`: 3-way merge its `opinions` dict
                b_op = bl.opinions if bl is not None else {}
                merged_op = copy.deepcopy(tl.opinions)
                touched_by_src = False
                for k in set(b_op) | set(tl.opinions) | set(sl.opinions):
                    bv = b_op.get(k, _MISSING)
                    tv = tl.opinions.get(k, _MISSING)
                    sv = sl.opinions.get(k, _MISSING)
                    if tv == sv or sv == bv:
                        continue
                    if tv == bv:
                        touched_by_src = True
                        if sv is _MISSING:
                            merged_op.pop(k, None)
                        else:
                            merged_op[k] = copy.deepcopy(sv)
                    else:
                        raise MergeConflictError(
                            f"3-way LCG opinion conflict in '{lid}.{k}': target={tv!r} vs source={sv!r}."
                        )
                tl.opinions = merged_op
                if touched_by_src:
                    # Refresh authoring precedence for sublayers actively updated by source
                    t_layers.pop(lid, None)
                    t_layers[lid] = tl

        out.compose(validate_bounds=True)
        return out

    @staticmethod
    def _merge_boards_3way(
        base_boards: dict[str, PCBGeometry],
        tgt_boards: dict[str, PCBGeometry],
        src_boards: dict[str, PCBGeometry],
    ) -> dict[str, PCBGeometry]:
        merged: dict[str, PCBGeometry] = {}
        all_ids = [*tgt_boards.keys(), *[k for k in src_boards.keys() if k not in tgt_boards]]
        for bid in all_ids:
            bb = base_boards.get(bid)
            tb = tgt_boards.get(bid)
            sb = src_boards.get(bid)
            if sb is None:
                if bb is None and tb is not None:
                    merged[bid] = copy.deepcopy(tb)
                elif bb is not None and tb is not None and tb.model_dump() != bb.model_dump():
                    raise MergeConflictError(f"Board '{bid}' modified on target but deleted on source.")
                continue
            if tb is None:
                if bb is None:
                    merged[bid] = copy.deepcopy(sb)
                elif sb.model_dump() != bb.model_dump():
                    raise MergeConflictError(f"Board '{bid}' deleted on target but modified on source.")
                continue
            if tb.model_dump() == sb.model_dump():
                merged[bid] = copy.deepcopy(tb)
                continue
            if bb is None:
                raise MergeConflictError(f"Board '{bid}' independently created with different contents on both branches.")

            merged[bid] = tb.model_copy(
                update=_merge_model_fields_3way(f"board '{bid}'", bb, tb, sb, _BOARD_LIST_KEYS, skip=set())
            )
        return merged

    @classmethod
    def _merge_ir_3way(cls, base: HardwareIR, tgt: HardwareIR, src: HardwareIR) -> HardwareIR:
        if tgt.model_dump(exclude={"updated_at"}) == base.model_dump(exclude={"updated_at"}):
            return copy.deepcopy(src)
        if src.model_dump(exclude={"updated_at"}) == base.model_dump(exclude={"updated_at"}):
            return copy.deepcopy(tgt)

        out = copy.deepcopy(tgt)
        merged_fields = _merge_model_fields_3way(
            "HardwareIR", base, tgt, src, _IR_LIST_KEYS, skip={"updated_at", "boards", "metadata"}
        )
        for name, value in merged_fields.items():
            setattr(out, name, value)
        out.boards = cls._merge_boards_3way(base.boards, tgt.boards, src.boards)

        for k in set(base.metadata) | set(tgt.metadata) | set(src.metadata):
            bv = base.metadata.get(k, _MISSING)
            tv = tgt.metadata.get(k, _MISSING)
            sv = src.metadata.get(k, _MISSING)
            if tv == sv or sv == bv:
                continue
            if tv == bv:
                if sv is _MISSING:
                    out.metadata.pop(k, None)
                else:
                    out.metadata[k] = copy.deepcopy(sv)
            else:
                raise MergeConflictError(f"Conflict on HardwareIR.metadata['{k}'].")
        return out

    def _branch_has_uncommitted_changes(self, br: BranchHeadState) -> bool:
        if br.head_commit_id is None or br.head_commit_id not in self._snapshots:
            return True
        snap = self._snapshots[br.head_commit_id]
        if br.ir.model_dump(exclude={"updated_at"}) != snap.ir.model_dump(exclude={"updated_at"}):
            return True
        if br.layers.compose(validate_bounds=False) != snap.layers.compose(validate_bounds=False):
            return True
        if br.blackboard.frozen_zones != snap.frozen_zones:
            return True
        if br.blackboard.lane_manifests != snap.lane_manifests:
            return True
        return any(
            getattr(br.blackboard, attr) != getattr(snap, attr)
            for attr in (
                "signoff_ledger", "arbitrations", "dirty_boxes", "dirty_lanes", "pending_dcp_prompt", "dcp_options"
            )
        )

    def merge_branch(self, source_branch: str, target_branch: str = "main", author: str = "Orchestrator") -> MVCCCommit:
        """Perform an LCA-aware 3-way merge of `source_branch` into `target_branch`."""
        src = self.get_branch(source_branch)
        tgt = self.get_branch(target_branch)

        # Auto-commit any uncommitted working-tree changes so repeated merges track accurate DAG ancestry
        if self._branch_has_uncommitted_changes(src):
            self.commit(source_branch, author=author, message=f"Auto-snapshot '{source_branch}' prior to merge")
        if self._branch_has_uncommitted_changes(tgt):
            self.commit(target_branch, author=author, message=f"Auto-snapshot '{target_branch}' prior to merge")

        lca_cid = self._find_lca(tgt.head_commit_id, src.head_commit_id)
        if lca_cid is None or lca_cid not in self._snapshots:
            raise MergeConflictError(f"Branches '{source_branch}' and '{target_branch}' share no common MVCC ancestor.")

        base_snap = self._snapshots[lca_cid]

        # 1. 3-way merge LCG layers & HardwareIR
        merged_layers = self._merge_layers_3way(base_snap.layers, tgt.layers, src.layers)
        merged_ir = self._merge_ir_3way(base_snap.ir, tgt.ir, src.ir)

        # 2. Union of frozen golden zones (never allow a branch merge to silently drop target's frozen locks!)
        merged_frozen = copy.deepcopy(tgt.blackboard.frozen_zones)
        for zid, zsnap in src.blackboard.frozen_zones.items():
            if zid in merged_frozen and merged_frozen[zid].sha256 != zsnap.sha256:
                raise MergeConflictError(f"Conflicting frozen golden-zone hashes for '{zid}'.")
            merged_frozen[zid] = copy.deepcopy(zsnap)

        # Audit ALL frozen golden zones against merged_ir before mutating target!
        probe_bb = TypedPhysicalBlackboard(merged_ir)
        probe_bb.frozen_zones = merged_frozen
        probe_bb.audit_frozen_zones(raise_on_violation=True)

        # 3. 3-way merge lane_manifests & signoff_ledger
        merged_lanes = copy.deepcopy(tgt.blackboard.lane_manifests)
        for lid, slm in src.blackboard.lane_manifests.items():
            blm = base_snap.lane_manifests.get(lid)
            tlm = merged_lanes.get(lid)
            if tlm is None or (blm is not None and tlm.model_dump() == blm.model_dump()):
                merged_lanes[lid] = copy.deepcopy(slm)
            elif blm is None or slm.model_dump() != blm.model_dump():
                if tlm.model_dump() != slm.model_dump():
                    merged_lanes[lid] = copy.deepcopy(slm if slm.iteration >= tlm.iteration else tlm)

        merged_ledger = _merge_value_3way(
            "signoff_ledger", base_snap.signoff_ledger, tgt.blackboard.signoff_ledger, src.blackboard.signoff_ledger
        )

        # A GREEN result only holds for the design it was verified on. If neither the branch that
        # produced it nor the other one ends up equal to the merged design, it must be re-verified.
        def _design(ir: HardwareIR, layers: LCGLayerStack) -> tuple[Any, Any]:
            return ir.model_dump(exclude={"updated_at"}), layers.compose(validate_bounds=False)

        merged_design = _design(merged_ir, merged_layers)
        still_valid = [
            br.blackboard.lane_manifests for br in (tgt, src) if _design(br.ir, br.layers) == merged_design
        ]
        for lid, lm in merged_lanes.items():
            if lm.status == GateTrafficLight.GREEN and not any(m.get(lid) == lm for m in still_valid):
                lm.status = GateTrafficLight.YELLOW
                lm.blocking_reason = f"Re-verify: design changed by merging '{source_branch}'."

        src_bb, tgt_bb = src.blackboard, tgt.blackboard
        merged_dirty = _merge_dirty_3way(base_snap.dirty_boxes, tgt_bb.dirty_boxes, src_bb.dirty_boxes)
        merged_dirty_lanes = set(
            _merge_dirty_3way(*(dict.fromkeys(x, "dirty") for x in (base_snap.dirty_lanes, tgt_bb.dirty_lanes, src_bb.dirty_lanes)))
        )
        merged_dcp = _merge_value_3way(
            "pending DCP decision",
            (base_snap.pending_dcp_prompt, base_snap.dcp_options),
            (tgt_bb.pending_dcp_prompt, tgt_bb.dcp_options),
            (src_bb.pending_dcp_prompt, src_bb.dcp_options),
        )
        merged_arbitrations = list(tgt_bb.arbitrations)
        merged_arbitrations += [copy.deepcopy(a) for a in src_bb.arbitrations if a not in merged_arbitrations]
        merged_audit = list(tgt_bb.audit_log)
        merged_audit += [copy.deepcopy(e) for e in src_bb.audit_log if e not in merged_audit]
        merged_audit.sort(key=lambda e: e.timestamp)

        # Commit merged state atomically onto target branch with dual-parent DAG provenance
        tgt.ir = merged_ir
        tgt.layers = merged_layers
        tgt.blackboard.ir = tgt.ir
        tgt.blackboard.frozen_zones = merged_frozen
        tgt.blackboard.lane_manifests = merged_lanes
        tgt.blackboard.signoff_ledger = merged_ledger
        tgt.blackboard.dirty_boxes = merged_dirty
        tgt.blackboard.dirty_lanes = merged_dirty_lanes
        tgt.blackboard.pending_dcp_prompt, tgt.blackboard.dcp_options = merged_dcp
        tgt.blackboard.arbitrations = merged_arbitrations
        tgt.blackboard.audit_log = merged_audit
        tgt.blackboard.version = max(tgt.blackboard.version, src.blackboard.version) + 1

        extra_parents = [src.head_commit_id] if src.head_commit_id else []
        return self.commit(
            target_branch,
            author=author,
            message=f"Merge '{source_branch}' into '{target_branch}'",
            extra_parent_ids=extra_parents,
        )


# ---------------------------------------------------------------------------
# Physics-Hardened 3D Coupling-Halo Content-Addressed Merkle Cache
# ---------------------------------------------------------------------------


class MerkleNodeSubscription(BaseModel):
    """Defines exact physical & parametric dependencies of a heavy simulation node."""

    node_id: str
    board_id: str
    target_nets: list[str] = Field(default_factory=list)
    target_box_ids: list[str] = Field(default_factory=list)
    subscribed_lcg_prefixes: tuple[str, ...] = ("substrate.", "material.", "calibration.", "radome.")
    halo_radius_mm: float = Field(
        default=5.0,
        ge=0.0,
        description="3D near-field electromagnetic coupling halo radius around target nets/boxes (e.g. >= lambda_0/2).",
    )
    full_board_sipi: bool = Field(
        default=False,
        description="If True (for 3D full-board PI/SI), hashes entire board power/ground network, placement coordinates & BOM.",
    )
    solver_input_digest: str = Field(
        default="",
        description="Optional cryptographic SHA-256 digest of external ODB++/STEP/PDK solver input archive.",
    )


class MerkleEvalRecord(BaseModel):
    merkle_digest: str
    cache_hit: bool
    result_payload: dict[str, Any]
    leaf_hashes: dict[str, str]


def _canon_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _point_to_rect_dist(px: float, py: float, rx0: float, ry0: float, rx1: float, ry1: float) -> float:
    dx = max(rx0 - px, 0.0, px - rx1)
    dy = max(ry0 - py, 0.0, py - ry1)
    return math.hypot(dx, dy)


def _segments_intersect_2d(
    ax: float, ay: float, bx: float, by: float,
    cx: float, cy: float, dx: float, dy: float,
) -> bool:
    def _ccw(px: float, py: float, qx: float, qy: float, rx: float, ry: float) -> float:
        return (qx - px) * (ry - py) - (qy - py) * (rx - px)

    d1 = _ccw(ax, ay, bx, by, cx, cy)
    d2 = _ccw(ax, ay, bx, by, dx, dy)
    d3 = _ccw(cx, cy, dx, dy, ax, ay)
    d4 = _ccw(cx, cy, dx, dy, bx, by)
    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
        return True
    return False


def _point_to_seg_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    vx, vy = bx - ax, by - ay
    l2 = vx * vx + vy * vy
    if l2 < 1e-15:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / l2))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _segment_to_rect_dist(
    x1: float, y1: float, x2: float, y2: float,
    rx0: float, ry0: float, rx1: float, ry1: float,
) -> float:
    """Exact minimum 2D Euclidean distance between segment (x1,y1)-(x2,y2) and rectangle [rx0,rx1]x[ry0,ry1]."""
    if (rx0 <= x1 <= rx1 and ry0 <= y1 <= ry1) or (rx0 <= x2 <= rx1 and ry0 <= y2 <= ry1):
        return 0.0
    edges = [
        (rx0, ry0, rx1, ry0),
        (rx1, ry0, rx1, ry1),
        (rx1, ry1, rx0, ry1),
        (rx0, ry1, rx0, ry0),
    ]
    for ex1, ey1, ex2, ey2 in edges:
        if _segments_intersect_2d(x1, y1, x2, y2, ex1, ey1, ex2, ey2):
            return 0.0
    d_ends = min(
        _point_to_rect_dist(x1, y1, rx0, ry0, rx1, ry1),
        _point_to_rect_dist(x2, y2, rx0, ry0, rx1, ry1),
    )
    corners = [(rx0, ry0), (rx1, ry0), (rx1, ry1), (rx0, ry1)]
    d_corners = min(_point_to_seg_dist(cx, cy, x1, y1, x2, y2) for cx, cy in corners)
    return min(d_ends, d_corners)


def _seg_intersects_halo_2d(t: TraceSegment, rect: tuple[float, float, float, float]) -> bool:
    """Exact capsule-vs-rectangle check (no diagonal AABB false positives!)."""
    rx0, ry0, rx1, ry1 = rect
    half_w = t.width_mm / 2.0
    return _segment_to_rect_dist(t.x1_mm, t.y1_mm, t.x2_mm, t.y2_mm, rx0, ry0, rx1, ry1) <= half_w + 1e-9


def _via_intersects_halo_2d(v: Via, rect: tuple[float, float, float, float]) -> bool:
    """Exact via copper pad circle vs halo rectangle check (dilated by v.pad_mm / 2)."""
    rx0, ry0, rx1, ry1 = rect
    r_pad = max(v.pad_mm, v.drill_mm) / 2.0
    return _point_to_rect_dist(v.x_mm, v.y_mm, rx0, ry0, rx1, ry1) <= r_pad + 1e-9


def _plane_intersects_rect(p: PlaneZone, rect: tuple[float, float, float, float]) -> bool:
    rx0, ry0, rx1, ry1 = rect
    return not (p.x_max_mm < rx0 or p.x_min_mm > rx1 or p.y_max_mm < ry0 or p.y_min_mm > ry1)


def _compute_3d_halo_box(
    board: PCBGeometry,
    ir: HardwareIR,
    sub: MerkleNodeSubscription,
) -> BoundingBox3D | None:
    xs: list[float] = []
    ys: list[float] = []
    pcb_thick = sum(ly.thickness_mm for ly in board.stackup) or 1.6
    zs: list[float] = [0.0, pcb_thick]

    net_set = set(sub.target_nets)
    for t in board.traces:
        if t.net_name in net_set:
            hw = t.width_mm / 2.0
            xs.extend([t.x1_mm - hw, t.x2_mm + hw, t.x1_mm + hw, t.x2_mm - hw])
            ys.extend([t.y1_mm - hw, t.y2_mm + hw, t.y1_mm + hw, t.y2_mm - hw])
    for v in board.vias:
        if v.net_name in net_set:
            rp = max(v.pad_mm, v.drill_mm) / 2.0
            xs.extend([v.x_mm - rp, v.x_mm + rp])
            ys.extend([v.y_mm - rp, v.y_mm + rp])

    box_set = set(sub.target_box_ids)
    for b in ir.spatial_boxes:
        if b.box_id in box_set:
            xs.extend([b.x_min_mm, b.x_max_mm])
            ys.extend([b.y_min_mm, b.y_max_mm])
            zs.extend([b.z_min_mm, b.z_max_mm])

    if not xs:
        return None
    r = sub.halo_radius_mm
    return BoundingBox3D(
        box_id=f"__halo_{sub.node_id}",
        owner_lane=sub.node_id,
        permission=SurfacePermission.B_SURFACE_NEGOTIABLE,
        x_min_mm=min(xs) - r,
        y_min_mm=min(ys) - r,
        z_min_mm=min(zs) - r,
        x_max_mm=max(xs) + r,
        y_max_mm=max(ys) + r,
        z_max_mm=max(zs) + r,
    )


# Every HardwareIR / PCBGeometry field must appear in exactly one of these groups; a test
# enforces it, so a new field forces a decision about whether it can change a solver result.
IR_FIELDS_HASHED_AS_GEOMETRY = {"spatial_boxes", "components", "boards"}
IR_FIELDS_HASHED_AS_INPUTS = {
    "em_rf_ports", "thermal_props", "magnetics", "acoustic_zones", "optical_ports", "inter_board_links"
}
IR_FIELDS_NOT_HASHED = {
    "project_id", "revision", "profile_name", "updated_at", "metadata", "compliance_tags", "electrical_pins"
}
BOARD_FIELDS_HASHED = {
    "board_outline_mm", "surface_finish", "stackup", "traces", "vias", "planes", "isolation_moats"
}
BOARD_FIELDS_NOT_HASHED = {
    "board_id", "min_trace_width_mm", "min_clearance_mm", "min_drill_mm", "feedback_sense_checks"
}


class SpatialHaloMerkleCache:
    """Content-addressed simulation cache immune to near-field EM false cache hits."""

    def __init__(self) -> None:
        self._store: dict[tuple[str, str], dict[str, Any]] = {}
        self.hits: int = 0
        self.misses: int = 0

    @staticmethod
    def compute_digest(
        ir: HardwareIR,
        layers: LCGLayerStack,
        sub: MerkleNodeSubscription,
    ) -> tuple[str, dict[str, str]]:
        """Compute root Merkle digest and 5 named leaf hashes for complete explainability."""
        composed = layers.compose(validate_bounds=False)

        # Leaf 1: Subscribed LCG composed physical parameters
        lcg_slice = {
            k: composed[k]
            for k in sorted(composed)
            if k.startswith(sub.subscribed_lcg_prefixes)
        }
        leaf_lcg = _canon_sha256(lcg_slice)

        board = ir.boards.get(sub.board_id)

        # Leaf 5: non-geometric solver inputs. Hashed whole-design on purpose: an extra
        # recompute is cheap, a stale sign-off result is not.
        leaf_inputs = _canon_sha256(
            {
                "solver_input_digest": sub.solver_input_digest,
                "isolation_moats": [m.model_dump(mode="json") for m in board.isolation_moats] if board else [],
                **{
                    name: [item.model_dump(mode="json") for item in getattr(ir, name)]
                    for name in sorted(IR_FIELDS_HASHED_AS_INPUTS)
                },
            }
        )
        if board is None:
            leaf_stackup = _canon_sha256({})
            leaf_target = _canon_sha256({})
            leaf_halo = _canon_sha256({})
        elif sub.full_board_sipi:
            leaf_stackup = _canon_sha256(
                {
                    "outline": [round(board.board_outline_mm[0], 4), round(board.board_outline_mm[1], 4)],
                    "finish": board.surface_finish,
                    "stackup": [ly.model_dump() for ly in board.stackup],
                }
            )
            sorted_planes = sorted(
                (
                    p.zone_id, p.net_name, p.layer,
                    round(p.x_min_mm, 4), round(p.y_min_mm, 4), round(p.x_max_mm, 4), round(p.y_max_mm, 4),
                )
                for p in board.planes
            )
            sorted_pwr_traces = sorted(
                _seg_key(t) for t in board.traces if t.is_power or t.is_high_speed or t.is_rf
            )
            sorted_vias = sorted(_via_key(v) for v in board.vias)
            board_ports = sorted(
                (p.port_id, p.net_name, p.freq_min_ghz, p.freq_max_ghz, p.z0_ohm, p.structure_kind)
                for p in ir.em_rf_ports
                if p.board_id == sub.board_id
            )
            leaf_target = _canon_sha256(
                {
                    "planes": sorted_planes,
                    "power_traces": sorted_pwr_traces,
                    "vias": sorted_vias,
                    "ports": board_ports,
                    "solver_input_digest": sub.solver_input_digest,
                }
            )
            decoupling_bom = sorted(
                (
                    c.refdes,
                    c.mpn,
                    c.footprint_name,
                    c.package_family,
                    c.layer,
                    round(c.rotation_deg, 3),
                    [round(c.position_mm[0], 4), round(c.position_mm[1], 4)] if c.position_mm else None,
                    c.height_mm,
                    list(c.epad_size_mm) if c.epad_size_mm else None,
                    c.epad_thermal_via_count,
                )
                for c in ir.components
                if c.board_id == sub.board_id and not c.exclude_from_bom
            )
            leaf_halo = _canon_sha256(decoupling_bom)
        else:
            # Include PCB outline, finish, and stackup so shrinking board edge onto antenna invalidates!
            leaf_stackup = _canon_sha256(
                {
                    "outline": [round(board.board_outline_mm[0], 4), round(board.board_outline_mm[1], 4)],
                    "finish": board.surface_finish,
                    "stackup": [ly.model_dump() for ly in board.stackup],
                }
            )
            net_set = set(sub.target_nets)
            box_set = set(sub.target_box_ids)
            target_traces = sorted(_seg_key(t) for t in board.traces if t.net_name in net_set)
            target_vias = sorted(_via_key(v) for v in board.vias if v.net_name in net_set)
            target_boxes = sorted(
                (
                    b.box_id,
                    round(b.x_min_mm, 4), round(b.y_min_mm, 4), round(b.z_min_mm, 4),
                    round(b.x_max_mm, 4), round(b.y_max_mm, 4), round(b.z_max_mm, 4),
                )
                for b in ir.spatial_boxes
                if b.box_id in box_set
            )
            # Track printed/Layout structures directly in target leaf
            target_layout_components = sorted(
                (
                    c.refdes,
                    c.mpn,
                    c.footprint_name,
                    c.package_family,
                    c.em_role,
                    list(c.epad_size_mm) if c.epad_size_mm else None,
                    list(c.position_mm) if c.position_mm else None,
                    c.height_mm,
                    c.layer,
                    round(c.rotation_deg, 3),
                )
                for c in ir.components
                if c.board_id == sub.board_id and (c.is_printed_structure or c.em_role == "Layout")
            )
            leaf_target = _canon_sha256(
                {
                    "traces": target_traces,
                    "vias": target_vias,
                    "target_boxes": target_boxes,
                    "layout_components": target_layout_components,
                }
            )

            halo_3d = _compute_3d_halo_box(board, ir, sub)
            if halo_3d is None:
                unplaced_or_all = sorted(
                    (c.refdes, c.mpn, c.footprint_name, c.package_family, c.height_mm)
                    for c in ir.components
                    if c.board_id == sub.board_id and not c.exclude_from_bom
                )
                leaf_halo = _canon_sha256({"components": unplaced_or_all})
            else:
                rect_2d = (halo_3d.x_min_mm, halo_3d.y_min_mm, halo_3d.x_max_mm, halo_3d.y_max_mm)
                halo_traces = sorted(
                    _seg_key(t)
                    for t in board.traces
                    if t.net_name not in net_set and _seg_intersects_halo_2d(t, rect_2d)
                )
                halo_vias = sorted(
                    _via_key(v)
                    for v in board.vias
                    if v.net_name not in net_set and _via_intersects_halo_2d(v, rect_2d)
                )
                halo_planes = sorted(
                    (
                        p.zone_id, p.net_name, p.layer,
                        round(p.x_min_mm, 4), round(p.y_min_mm, 4), round(p.x_max_mm, 4), round(p.y_max_mm, 4),
                    )
                    for p in board.planes
                    if _plane_intersects_rect(p, rect_2d)
                )
                halo_boxes = sorted(
                    (
                        b.box_id,
                        round(b.x_min_mm, 4), round(b.y_min_mm, 4), round(b.z_min_mm, 4),
                        round(b.x_max_mm, 4), round(b.y_max_mm, 4), round(b.z_max_mm, 4),
                    )
                    for b in ir.spatial_boxes
                    if b.box_id not in box_set and b.intersects(halo_3d, margin_mm=0.0)
                )
                def _comp_in_or_unknown_halo(c: Any) -> bool:
                    # Unknown placement (position_mm is None) CANNOT be proven outside the halo -> include conservatively!
                    if c.position_mm is None:
                        return True
                    half_x = (c.epad_size_mm[0] / 2.0) if c.epad_size_mm else 0.0
                    half_y = (c.epad_size_mm[1] / 2.0) if c.epad_size_mm else 0.0
                    return (
                        (rect_2d[0] - half_x) <= c.position_mm[0] <= (rect_2d[2] + half_x)
                        and (rect_2d[1] - half_y) <= c.position_mm[1] <= (rect_2d[3] + half_y)
                    )

                halo_components = sorted(
                    (
                        c.refdes,
                        c.mpn,
                        c.footprint_name,
                        c.package_family,
                        list(c.epad_size_mm) if c.epad_size_mm else None,
                        [round(c.position_mm[0], 4), round(c.position_mm[1], 4)] if c.position_mm else None,
                        c.height_mm,
                        c.layer,
                        round(c.rotation_deg, 3),
                    )
                    for c in ir.components
                    if c.board_id == sub.board_id
                    and not (c.is_printed_structure or c.em_role == "Layout")
                    and _comp_in_or_unknown_halo(c)
                )
                leaf_halo = _canon_sha256(
                    {
                        "halo_traces": halo_traces,
                        "halo_vias": halo_vias,
                        "halo_planes": halo_planes,
                        "halo_boxes": halo_boxes,
                        "halo_components": halo_components,
                    }
                )

        leaves = {
            "lcg_params": leaf_lcg[:16],
            "stackup": leaf_stackup[:16],
            "target_geom": leaf_target[:16],
            "coupling_halo": leaf_halo[:16],
            "domain_inputs": leaf_inputs[:16],
        }
        root = _canon_sha256(leaves)[:16]
        return root, leaves

    def evaluate_or_skip(
        self,
        ir: HardwareIR,
        layers: LCGLayerStack,
        sub: MerkleNodeSubscription,
        compute_fn: Any,
    ) -> MerkleEvalRecord:
        """Return cached solver output in 0 ms on Merkle match; otherwise execute `compute_fn()`."""
        digest, leaves = self.compute_digest(ir, layers, sub)
        key = (sub.node_id, digest)
        if key in self._store:
            self.hits += 1
            return MerkleEvalRecord(
                merkle_digest=digest,
                cache_hit=True,
                result_payload=copy.deepcopy(self._store[key]),
                leaf_hashes=leaves,
            )

        self.misses += 1
        fresh = compute_fn()
        self._store[key] = copy.deepcopy(fresh)
        return MerkleEvalRecord(
            merkle_digest=digest,
            cache_hit=False,
            result_payload=fresh,
            leaf_hashes=leaves,
        )
