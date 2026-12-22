"""Universal Multi-Physics Hardware Intermediate Representation (Hardware IR).

Reserves six first-class physical domain slots from v0.1:
1. electrical_pins   (DC/digital/power/OTP semantics)
2. em_rf_ports       (RF/mmWave/antenna/SI/PI ports & matching paradigm)
3. thermal_props     (heat dissipation, TIM, convection surfaces)
4. acoustic_zones    (speaker cavities, microphone ports, vibration ribs)
5. optical_ports     (optical waveguides, transceivers, ambient light sensors)
6. compliance_tags   (EIRP, SAR, creepage/clearance, ESD/EMC regulatory rules)

Also models multi-board interconnects (FPC/cable harnesses), A/B surface permissions,
and exact PCB geometry needed by deterministic pathology hooks & frozen-zone hash locks.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal
import uuid

from pydantic import BaseModel, Field, model_validator


class NetRole(str, Enum):
    """Semantic electrical/EM role of a net (decouples rules from project net naming)."""

    SMPS_SWITCH_NODE = "smps_switch"
    POWER_RAIL = "power"
    POWER_FEEDBACK = "feedback"
    RF_FEED = "rf_feed"
    RF_RADIATOR = "radiator"
    HIGH_SPEED_DIFF = "high_speed_diff"
    CLOCK = "clock"
    ANALOG_SENSITIVE = "analog_sensitive"
    GROUND = "ground"
    GENERAL = "general"


class FidelityLevel(str, Enum):
    L1_CALIBRATED_SCHEMATIC = "L1"
    L2_MOM_COARSE_EM = "L2"
    L3_FULL_3D_SIGN_OFF = "L3"


class SurfacePermission(str, Enum):
    A_SURFACE_READONLY = "A_SURFACE_READONLY"
    B_SURFACE_NEGOTIABLE = "B_SURFACE_NEGOTIABLE"
    FROZEN_GOLDEN_ZONE = "FROZEN_GOLDEN_ZONE"


class BoundingBox3D(BaseModel):
    """Axis-aligned 3D bounding box in millimeters."""

    box_id: str
    owner_lane: str
    permission: SurfacePermission = SurfacePermission.B_SURFACE_NEGOTIABLE
    x_min_mm: float
    y_min_mm: float
    z_min_mm: float
    x_max_mm: float
    y_max_mm: float
    z_max_mm: float
    description: str = ""

    @model_validator(mode="after")
    def _validate_bounds(self) -> "BoundingBox3D":
        if self.x_min_mm > self.x_max_mm or self.y_min_mm > self.y_max_mm or self.z_min_mm > self.z_max_mm:
            raise ValueError(f"Invalid 3D bounding box ordering for {self.box_id}")
        return self

    def intersects(self, other: "BoundingBox3D", margin_mm: float = 0.0) -> bool:
        return not (
            self.x_max_mm + margin_mm < other.x_min_mm
            or self.x_min_mm - margin_mm > other.x_max_mm
            or self.y_max_mm + margin_mm < other.y_min_mm
            or self.y_min_mm - margin_mm > other.y_max_mm
            or self.z_max_mm + margin_mm < other.z_min_mm
            or self.z_min_mm - margin_mm > other.z_max_mm
        )


# ---------------------------------------------------------------------------
# Six Universal Physical Domain Slots
# ---------------------------------------------------------------------------


class ElectricalPin(BaseModel):
    """Slot 1: Electrical & IC pin-level semantic contract."""

    board_id: str = "MAIN"
    refdes: str
    pin_number: str
    pin_name: str
    net_name: str
    direction: Literal["IN", "OUT", "BIDIR", "POWER_IN", "POWER_OUT", "GND", "RF", "NC"]
    voltage_domain_v: float | None = None
    max_current_ma: float | None = None
    requires_pullup: bool = False
    otp_default_mode: str | None = Field(
        default=None,
        description="Factory OTP default behavior (e.g. 'OPEN_DRAIN_DO_NOT_TIE_TO_RAIL', 'NC_PER_TABLE_3_9').",
    )
    verified_against_datasheet: bool = False


class EMRFPort(BaseModel):
    """Slot 2: RF / mmWave / Antenna / High-Speed / Power-Electronics EM port definition."""

    board_id: str = "MAIN"
    port_id: str
    net_name: str
    freq_min_ghz: float = Field(ge=0.0, description="Supports 0.0 GHz (0 Hz DC) for SMPS/PDN causal extraction.")
    freq_max_ghz: float = Field(gt=0.0)
    z0_ohm: float = Field(default=50.0, gt=0.0)
    structure_kind: Literal[
        "sub6_lumped_matching",
        "mmwave_distributed_feed",
        "planar_antenna_array",
        "custom_3d_radiator",
        "highspeed_diff_pair",
        "pdn_power_rail",
        "smps_power_loop",
        "isolated_hv_moat",
        "cispr_lisn_port",
    ]
    requires_vendor_pdk_s2p: bool = False
    s11_target_db: float | None = None
    isolation_target_db: float | None = None
    target_role: Literal["Layout", "Circuit"] = "Layout"


class ThermalProperty(BaseModel):
    """Slot 3: Electro-thermal dissipation, potting, and enclosure radiation boundary slot."""

    refdes_or_zone: str
    tdp_w: float = Field(ge=0.0)
    max_junction_temp_c: float = 105.0
    tim_conductivity_w_mk: float | None = Field(
        default=None,
        description="Thermal interface material conductivity (e.g. >= 3.0 W/(m*K) silicone pad).",
    )
    ambient_temp_c: float = 25.0
    enclosure_surface_area_cm2: float | None = Field(default=None, gt=0.0)
    surface_emissivity: float | None = Field(default=None, ge=0.0, le=1.0)
    max_touch_temp_c: float | None = Field(default=None, description="e.g. 77.0 C per IEC 62368-1 plastic shell.")
    potting_conductivity_w_mk: float | None = Field(default=None, gt=0.0)
    potting_er: float | None = Field(default=None, ge=1.0)
    potting_shore_hardness: str | None = Field(
        default=None,
        description="Elastomer softness for MLCC/QFN stress relief (e.g. '55 Shore 00').",
    )


class MagneticAssembly(BaseModel):
    """Slot 7: 3D Magnetics, planar transformer & electrostatic Faraday shield contract."""

    refdes: str
    board_id: str = "MAIN"
    core_geometry: str = Field(description="e.g. EQ22, RM8, PQ2016")
    core_material: str = Field(default="MnZn_PC95", description="Soft ferrite grade")
    ae_mm2: float = Field(gt=0.0, description="Effective magnetic cross-section A_e (mm^2)")
    air_gap_mm: float = Field(default=0.0, ge=0.0)
    b_sat_hot_t: float = Field(default=0.38, gt=0.0, description="Saturation flux density at 100 C (Tesla)")
    primary_turns: int = Field(gt=0)
    secondary_turns: int = Field(gt=0)
    interleaving_stack: str = Field(default="P-S-P-S", description="Winding layer order, e.g. P1-S1-Sh-P2-S2-P3")
    faraday_shield_layers: int = Field(default=0, ge=0)
    shield_thickness_um: float = Field(default=18.0, gt=0.0)
    shield_radial_setback_mm: float = Field(default=0.0, ge=0.0)
    target_lm_uh: float = Field(gt=0.0)
    max_llk_uh: float | None = Field(default=None, gt=0.0)
    max_cps_pf: float | None = Field(default=None, gt=0.0)
    max_core_loss_w: float | None = Field(default=None, gt=0.0)


class AcousticZone(BaseModel):
    """Slot 4: Electro-acoustic cavity & vibration isolation slot (extensible)."""

    zone_id: str
    kind: Literal["speaker_cavity", "mic_port", "vibration_rib", "keepout"]
    bbox: BoundingBox3D
    target_spl_db: float | None = None
    notes: str = ""


class OpticalPort(BaseModel):
    """Slot 5: Photonics / optical transceiver / optical sensor slot (extensible)."""

    port_id: str
    kind: Literal["optical_waveguide", "photodiode", "vcsel_laser", "ambient_light_sensor"]
    wavelength_nm: float = Field(gt=0.0)
    coupling_loss_budget_db: float | None = None
    fov_keepout_deg: float | None = None


class ComplianceTag(BaseModel):
    """Slot 6: Regulatory & safety compliance metadata."""

    rule_id: str
    standard: str = Field(description="e.g. FCC 15.255, ETSI EN 305 550, IEC 62368-1")
    metric: str
    limit_expression: str
    veto_power: bool = True


# ---------------------------------------------------------------------------
# Primary-Source Component, Multi-Board Interconnect, Stackup & PCB Geometry
# ---------------------------------------------------------------------------


class ComponentSpec(BaseModel):
    """Physical component with primary-source datasheet forensic provenance."""

    refdes: str
    mpn: str = Field(description="Exact orderable manufacturer part number (no family-only strings).")
    manufacturer: str = ""
    board_id: str = "MAIN"
    footprint_name: str
    package_family: Literal["BGA", "QFN", "HotRod_QFN", "VSON", "LGA", "SMD_PASSIVE", "CONNECTOR", "PRINTED_PCB", "OTHER"] = "OTHER"
    pin_count: int = Field(ge=0)
    pitch_mm: float | None = None
    bga_grid_shape: tuple[int, int] | None = None
    bga_depopulation_count: int = Field(default=0, ge=0)
    asymmetric_side_pin_counts: tuple[int, int, int, int] | None = Field(
        default=None,
        description="For non-symmetric QFN/HotRod packages, e.g. (8, 5, 8, 5).",
    )
    epad_size_mm: tuple[float, float] | None = None
    epad_thermal_via_count: int = Field(default=0, ge=0)
    position_mm: tuple[float, float] | None = Field(
        default=None,
        description="Optional 2D placement centroid (x_mm, y_mm) on board for 3D EM/PI spatial cache & coupling checks.",
    )
    rotation_deg: float = 0.0
    layer: str = "F.Cu"
    height_mm: float | None = Field(default=None, ge=0.0)
    pin1_polarity_verified: bool = False
    is_printed_structure: bool = Field(
        default=False,
        description="True for microstrip antennas, fiducials, test pads — must be exclude_from_bom=True.",
    )
    exclude_from_bom: bool = False
    datasheet_doc_id: str | None = None
    datasheet_pdf_sha256: str | None = None
    datasheet_page_refs: list[int] = Field(default_factory=list)
    dual_modal_verified: bool = False
    otp_verified: bool = True
    lcsc_or_distributor_sku: str | None = None
    unit_cost_usd: float | None = None
    lifecycle_status: Literal["ACTIVE", "NRND", "OBSOLETE", "UNVERIFIED"] = "ACTIVE"
    sample_pack_cost_usd: float | None = Field(
        default=None,
        ge=0.0,
        description="Prototype small-pack procurement cost (guards against hidden lab-pack traps).",
    )
    second_source_mpn: str | None = None
    voltage_rating_v: float | None = Field(default=None, gt=0.0)
    power_rating_w: float | None = Field(default=None, gt=0.0)
    em_role: Literal["Layout", "Circuit", "Exclude"] = "Circuit"
    has_circuit_model: bool = True


class InterBoardLink(BaseModel):
    """Multi-board cable / FPC / board-to-board connector contract."""

    link_id: str
    board_a: str
    connector_a: str
    board_b: str
    connector_b: str
    pin_count: int = Field(gt=0)
    pitch_mm: float = Field(gt=0.0)
    cable_type: Literal["shielded_ground_backed_fpc", "unshielded_ffc", "coax", "btb_mezzanine"]
    orientation: Literal["Type-A_same_side", "Type-D_opposite_side", "direct"] = "Type-D_opposite_side"
    length_mm: float = Field(gt=0.0)
    pin_map_verified_1to1: bool = False
    notes: str = ""


class StackupLayer(BaseModel):
    """Single copper or dielectric layer in a PCB stackup."""

    name: str
    kind: Literal["copper", "dielectric", "soldermask"]
    thickness_mm: float = Field(gt=0.0)
    material: str = "FR4"
    er: float | None = None
    tan_delta: float | None = None
    copper_roughness_um: float | None = None


class TraceSegment(BaseModel):
    """2D copper trace segment on a named PCB layer with stable physical object identity."""

    object_id: str = Field(default_factory=lambda: f"tr_{uuid.uuid4().hex[:12]}")
    net_name: str
    layer: str
    x1_mm: float
    y1_mm: float
    x2_mm: float
    y2_mm: float
    width_mm: float = Field(gt=0.0)
    is_rf: bool = False
    is_high_speed: bool = False
    is_power: bool = False
    net_role: NetRole | None = None
    mitered_or_curved: bool = False


class Via(BaseModel):
    """Plated through-hole or microvia with stable physical object identity."""

    object_id: str = Field(default_factory=lambda: f"via_{uuid.uuid4().hex[:12]}")
    net_name: str
    x_mm: float
    y_mm: float
    drill_mm: float = Field(gt=0.0)
    pad_mm: float = Field(gt=0.0)
    start_layer: str = "F.Cu"
    end_layer: str = "B.Cu"
    is_blind_or_buried: bool = False
    antipad_clearance_mm: float | None = Field(
        default=None,
        description="Declared inner-plane antipad clearance (mm); required > 0 when crossing foreign inner planes.",
    )


class IsolationMoat(BaseModel):
    """Reinforced high-voltage isolation keepout corridor (e.g. IEC 62368-1 >= 6.4 mm)."""

    moat_id: str
    x_min_mm: float
    y_min_mm: float
    x_max_mm: float
    y_max_mm: float
    required_creepage_mm: float = Field(default=6.4, gt=0.0)
    standard: str = "IEC 62368-1"


class FeedbackSenseCheck(BaseModel):
    """Closed-loop SMPS feedback sensing location metadata (guards against post-filter phase collapse)."""

    regulator_ref: str
    feedback_net: str
    sampled_after_post_filter: bool = False
    post_filter_resonant_khz: float | None = None
    loop_crossover_khz: float | None = None


class PlaneZone(BaseModel):
    """Rectangular reference ground or power copper pour region."""

    zone_id: str
    net_name: str
    layer: str
    x_min_mm: float
    y_min_mm: float
    x_max_mm: float
    y_max_mm: float


class PCBGeometry(BaseModel):
    """Structured PCB layout snapshot consumed by deterministic hooks & frozen-zone locks."""

    board_id: str = "MAIN"
    board_outline_mm: tuple[float, float] = (42.0, 42.0)
    surface_finish: Literal["HASL", "ENIG", "ImAg", "OSP"] = "ENIG"
    min_trace_width_mm: float = 0.10
    min_clearance_mm: float = 0.10
    min_drill_mm: float = 0.20
    stackup: list[StackupLayer] = Field(default_factory=list)
    traces: list[TraceSegment] = Field(default_factory=list)
    vias: list[Via] = Field(default_factory=list)
    planes: list[PlaneZone] = Field(default_factory=list)
    isolation_moats: list[IsolationMoat] = Field(default_factory=list)
    feedback_sense_checks: list[FeedbackSenseCheck] = Field(default_factory=list)


class HardwareIR(BaseModel):
    """Root versioned Intermediate Representation stored on the Typed Physical Blackboard."""

    project_id: str
    revision: str = "rev0.1"
    profile_name: Literal[
        "lite_ai_hardware", "pro_wireless_device", "power_ai_hardware", "ultra_multiphysics"
    ] = "pro_wireless_device"
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    # Spatial contracts (A-surface read-only + B-surface negotiable + frozen golden zones)
    spatial_boxes: list[BoundingBox3D] = Field(default_factory=list)
    components: list[ComponentSpec] = Field(default_factory=list)
    inter_board_links: list[InterBoardLink] = Field(default_factory=list)
    boards: dict[str, PCBGeometry] = Field(default_factory=dict)

    # Seven universal physical domain slots
    electrical_pins: list[ElectricalPin] = Field(default_factory=list)
    em_rf_ports: list[EMRFPort] = Field(default_factory=list)
    thermal_props: list[ThermalProperty] = Field(default_factory=list)
    acoustic_zones: list[AcousticZone] = Field(default_factory=list)
    optical_ports: list[OpticalPort] = Field(default_factory=list)
    compliance_tags: list[ComplianceTag] = Field(default_factory=list)
    magnetics: list[MagneticAssembly] = Field(default_factory=list)

    # Arbitrary structured metadata (e.g., stackup preset name, target fab tier)
    metadata: dict[str, Any] = Field(default_factory=dict)
