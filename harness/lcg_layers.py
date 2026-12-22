"""OpenUSD-Inspired Non-Destructive Opinion Layer Stack (Physics-Hardened).

Eliminates subtle bugs in naive dictionary-overlay implementations:
1. Bounds vs. Opinions Separation:
   - L0_SACRED_FACTS     : Immutable primary-source datasheet footprints, read-only ID
                           A-surface STEP hashes, and locked fab DRC floors. Downstream
                           mutation attempts raise SacredLayerViolationError immediately.
   - L1_ARCH_BOUNDS      : Holds hard interval/set contracts (FieldBound) PLUS weak stub
                           defaults. L2 domain layers CAN override L1 stub defaults, while
                           every composed value is continuously checked against L1 bounds!
   - L2_DOMAIN_OPINIONS  : Per-swimlane concrete engineering opinions resolved in explicit
                           authoring order (most recently updated sublayer wins).
   - L3_SIM2REAL_OVERLAY : Detachable VNA / lab empirical calibration delta layer. Strictly
                           restricted to physical material/parasitic/calibration prefixes.
2. Atomic Transactional Mutations & Strict IEEE-754 Type Safety:
   - Rejects NaN, Inf, and bool-as-int bypasses inside FieldBound.
   - Validates all mutations on transactional snapshots so failed calls never poison state.
3. Coupled Cache Invalidation:
   - Attaching or detaching an L3 calibration layer records exact invalidated key paths so
     downstream impedance and EM Merkle caches automatically recompute.
"""

from __future__ import annotations

import copy
import math
from enum import IntEnum
from typing import Any

from pydantic import BaseModel, Field

_MISSING = object()


class SacredLayerViolationError(PermissionError):
    """Raised when any non-L0 actor attempts to mutate an L0 sacred fact or A-surface lock."""


class ContractBoundViolationError(ValueError):
    """Raised when an L2/L3 opinion breaches an active L1 architectural bound."""


class CalibrationScopeViolationError(PermissionError):
    """Raised when an L3 Sim-to-Real overlay tries to override non-physical/non-calibration keys."""


class LayerTier(IntEnum):
    """Composition precedence for concrete parameter opinions."""

    L1_STUB_DEFAULTS = 10
    L2_DOMAIN_OPINIONS = 40
    L3_SIM2REAL_CALIBRATION = 90
    L0_SACRED_FACTS = 100


ALLOWED_L3_CALIBRATION_PREFIXES = (
    "substrate.",
    "material.",
    "calibration.",
    "parasitic.",
    "port_offset.",
    "radome.measured_",
)


def _strict_allowed_match(value: Any, allowed_values: list[Any]) -> bool:
    """Prevent Python's `True == 1` / `False == 0` equivalence from bypassing discrete sets."""
    for item in allowed_values:
        if type(value) is bool or type(item) is bool:
            if type(value) is type(item) and value == item:
                return True
        elif value == item:
            return True
    return False


class FieldBound(BaseModel):
    """Hard interval or discrete-set architectural contract authored at L1."""

    key_path: str
    min_value: float | None = None
    max_value: float | None = None
    allowed_values: list[Any] | None = None
    owner_article_id: str = "ART-01"
    rationale: str = ""

    def validate_value(self, value: Any) -> None:
        if self.allowed_values is not None and not _strict_allowed_match(value, self.allowed_values):
            raise ContractBoundViolationError(
                f"[L1 BOUND VIOLATION] '{self.key_path}'={value!r} not in allowed set {self.allowed_values} ({self.owner_article_id})."
            )

        if self.min_value is not None or self.max_value is not None:
            if isinstance(value, bool):
                raise ContractBoundViolationError(
                    f"[L1 BOUND VIOLATION] '{self.key_path}' received boolean {value!r} for numeric bound ({self.owner_article_id})."
                )
            try:
                num = float(value)
            except (TypeError, ValueError) as exc:
                raise ContractBoundViolationError(
                    f"[L1 BOUND VIOLATION] '{self.key_path}'={value!r} is not a valid real number ({self.owner_article_id})."
                ) from exc
            if not math.isfinite(num):
                raise ContractBoundViolationError(
                    f"[L1 BOUND VIOLATION] '{self.key_path}'={value!r} must be finite (NaN/Inf forbidden) ({self.owner_article_id})."
                )
            if self.min_value is not None and num < self.min_value - 1e-12:
                raise ContractBoundViolationError(
                    f"[L1 BOUND VIOLATION] '{self.key_path}'={num} < L1 min {self.min_value} ({self.owner_article_id}: {self.rationale})."
                )
            if self.max_value is not None and num > self.max_value + 1e-12:
                raise ContractBoundViolationError(
                    f"[L1 BOUND VIOLATION] '{self.key_path}'={num} > L1 max {self.max_value} ({self.owner_article_id}: {self.rationale})."
                )


class OpinionLayer(BaseModel):
    """Single opinion sublayer in the LCG stack."""

    layer_id: str
    tier: LayerTier
    author: str
    opinions: dict[str, Any] = Field(default_factory=dict)
    active: bool = True
    description: str = ""


class LCGLayerStack:
    """Composable OpenUSD-style non-destructive layer stack with atomic transactions."""

    def __init__(self) -> None:
        self._sacred_l0: dict[str, Any] = {}
        self._l1_stub_defaults: dict[str, Any] = {}
        self._l1_bounds: dict[str, FieldBound] = {}
        # Insertion order = authoring precedence order (last authored/updated wins within tier)
        self._l2_sublayers: dict[str, OpinionLayer] = {}
        self._l3_overlays: dict[str, OpinionLayer] = {}
        self._dirty_composed_paths: set[str] = set()
        self.revision: int = 1

    def clone(self) -> "LCGLayerStack":
        """Deep copy used by Git-style MVCC branching and transactional validation."""
        return copy.deepcopy(self)

    def _is_sacred_key(self, key: str) -> bool:
        return key in self._sacred_l0 or key.startswith("sacred.")

    # ------------------------------------------------------------------
    # L0: Sacred Facts (Datasheet Provenance, A-Surface STEP, Fab DRC)
    # ------------------------------------------------------------------

    def lock_l0_sacred(self, facts: dict[str, Any], author: str = "G0_Gate") -> None:
        for k, v in facts.items():
            if k in self._sacred_l0 and self._sacred_l0[k] != v:
                raise SacredLayerViolationError(
                    f"[SACRED BOUNDARY LOCK] L0 key '{k}' is already sealed ({self._sacred_l0[k]!r}) and cannot be overwritten by '{author}'."
                )
        for k, v in facts.items():
            self._sacred_l0[k] = copy.deepcopy(v)
            self._dirty_composed_paths.add(k)
        self.revision += 1

    # ------------------------------------------------------------------
    # L1: Architectural Bounds & Weak Stub Defaults (Atomic)
    # ------------------------------------------------------------------

    def set_l1_architecture(
        self,
        *,
        stub_defaults: dict[str, Any] | None = None,
        bounds: list[FieldBound] | None = None,
        author: str = "System_Architect",
    ) -> None:
        tx = self.clone()
        dirty: set[str] = set()
        if stub_defaults:
            for k, v in stub_defaults.items():
                if tx._is_sacred_key(k):
                    raise SacredLayerViolationError(
                        f"[SACRED BOUNDARY LOCK] Actor '{author}' attempted to shadow L0 sacred path '{k}' from L1."
                    )
                if tx._l1_stub_defaults.get(k, _MISSING) != v:
                    dirty.add(k)
                tx._l1_stub_defaults[k] = copy.deepcopy(v)
        if bounds:
            for b in bounds:
                tx._l1_bounds[b.key_path] = b

        # Validate atomically on transaction clone BEFORE committing to self
        tx.compose(validate_bounds=True)
        self._l1_stub_defaults = tx._l1_stub_defaults
        self._l1_bounds = tx._l1_bounds
        self._dirty_composed_paths.update(dirty)
        self.revision += 1

    # ------------------------------------------------------------------
    # L2: Domain Engineering Opinions (Atomic, Authoring-Order Precedence)
    # ------------------------------------------------------------------

    def write_l2_opinion(
        self,
        layer_id: str,
        opinions: dict[str, Any],
        author: str,
        description: str = "",
    ) -> OpinionLayer:
        for k, v in opinions.items():
            if self._is_sacred_key(k):
                raise SacredLayerViolationError(
                    f"[SACRED BOUNDARY LOCK] Agent '{author}' attempted to mutate read-only L0 path '{k}'!"
                )
            if k in self._l1_bounds:
                self._l1_bounds[k].validate_value(v)

        existing = self._l2_sublayers.get(layer_id)
        merged = copy.deepcopy(existing.opinions) if existing else {}
        dirty: set[str] = set()
        for k, v in opinions.items():
            if merged.get(k, _MISSING) != v:
                dirty.add(k)
            merged[k] = copy.deepcopy(v)

        layer = OpinionLayer(
            layer_id=layer_id,
            tier=LayerTier.L2_DOMAIN_OPINIONS,
            author=author,
            opinions=merged,
            description=description,
        )
        # Re-insert to move most recently authored sublayer to highest L2 precedence
        self._l2_sublayers.pop(layer_id, None)
        self._l2_sublayers[layer_id] = layer
        self._dirty_composed_paths.update(dirty)
        self.revision += 1
        return layer

    # ------------------------------------------------------------------
    # L3: Sim-to-Real VNA / Lab Calibration Hot-Swap Overlays (Atomic)
    # ------------------------------------------------------------------

    def attach_l3_calibration(
        self,
        layer_id: str,
        calibrated_constants: dict[str, Any],
        author: str = "VNA_BackAnnotation",
        description: str = "First-article VNA empirical back-annotation overlay",
    ) -> set[str]:
        """Atomically hot-plug an empirical calibration overlay without mutating L1/L2 design layers."""
        for k, v in calibrated_constants.items():
            if self._is_sacred_key(k):
                raise SacredLayerViolationError(
                    f"[SACRED BOUNDARY LOCK] L3 overlay '{layer_id}' attempted to mutate L0 sacred path '{k}'!"
                )
            if not k.startswith(ALLOWED_L3_CALIBRATION_PREFIXES):
                raise CalibrationScopeViolationError(
                    f"[L3 SCOPE VIOLATION] L3 calibration overlay cannot override non-calibration key '{k}'. "
                    f"Allowed prefixes: {ALLOWED_L3_CALIBRATION_PREFIXES}"
                )
            if k in self._l1_bounds:
                self._l1_bounds[k].validate_value(v)

        before = self.compose(validate_bounds=False)
        tx = self.clone()
        tx._l3_overlays.pop(layer_id, None)
        tx._l3_overlays[layer_id] = OpinionLayer(
            layer_id=layer_id,
            tier=LayerTier.L3_SIM2REAL_CALIBRATION,
            author=author,
            opinions=copy.deepcopy(calibrated_constants),
            active=True,
            description=description,
        )
        after = tx.compose(validate_bounds=True)

        self._l3_overlays = tx._l3_overlays
        changed = {k for k in set(before) | set(after) if before.get(k, _MISSING) != after.get(k, _MISSING)}
        self._dirty_composed_paths.update(changed)
        self.revision += 1
        return changed

    def detach_l3_calibration(self, layer_id: str) -> set[str]:
        """Atomically detach an L3 calibration overlay and restore exact underlying nominal values."""
        if layer_id not in self._l3_overlays:
            return set()
        before = self.compose(validate_bounds=False)
        tx = self.clone()
        del tx._l3_overlays[layer_id]
        after = tx.compose(validate_bounds=True)

        self._l3_overlays = tx._l3_overlays
        changed = {k for k in set(before) | set(after) if before.get(k, _MISSING) != after.get(k, _MISSING)}
        self._dirty_composed_paths.update(changed)
        self.revision += 1
        return changed

    # ------------------------------------------------------------------
    # Composition & Provenance Resolution
    # ------------------------------------------------------------------

    def compose(self, validate_bounds: bool = True) -> dict[str, Any]:
        """Resolve effective parameter state: L1_stub < L2_domain (author order) < L3_cal (author order) < L0_sacred."""
        resolved: dict[str, Any] = {}
        resolved.update(copy.deepcopy(self._l1_stub_defaults))
        for layer in self._l2_sublayers.values():
            if layer.active:
                resolved.update(copy.deepcopy(layer.opinions))
        for layer in self._l3_overlays.values():
            if layer.active:
                resolved.update(copy.deepcopy(layer.opinions))
        resolved.update(copy.deepcopy(self._sacred_l0))

        if validate_bounds:
            for k, bound in self._l1_bounds.items():
                if k in resolved:
                    bound.validate_value(resolved[k])
        return resolved

    def resolve_with_provenance(self, key_path: str) -> tuple[Any, str]:
        """Return (effective_value, winning_layer_source) in exact reverse composition order."""
        if key_path in self._sacred_l0:
            return copy.deepcopy(self._sacred_l0[key_path]), "L0_SACRED_FACTS"
        for lid, layer in reversed(list(self._l3_overlays.items())):
            if layer.active and key_path in layer.opinions:
                return copy.deepcopy(layer.opinions[key_path]), f"{lid}(L3_SIM2REAL_CALIBRATION)"
        for lid, layer in reversed(list(self._l2_sublayers.items())):
            if layer.active and key_path in layer.opinions:
                return copy.deepcopy(layer.opinions[key_path]), f"{lid}(L2_DOMAIN_OPINIONS)"
        if key_path in self._l1_stub_defaults:
            return copy.deepcopy(self._l1_stub_defaults[key_path]), "L1_STUB_DEFAULTS"
        raise KeyError(f"Key path '{key_path}' not authored in any active LCG layer.")

    def pop_dirty_paths(self) -> set[str]:
        dirty = set(self._dirty_composed_paths)
        self._dirty_composed_paths.clear()
        return dirty
