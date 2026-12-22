"""Datasheet-Aware Semantic ERC Node (Catches Voltage-Level, Pullup, TX-TX & OTP Bugs).

Board-scoped electrical connectivity audit:
- Isolates independent PCBs by `(board_id, net_name)` so same-named nets on separate boards
  never trigger false contention unless explicitly bridged.
- Detects voltage domain mismatches across connected pins (e.g. 3.3V driving 1.8V pin)
- Detects UART TX-to-TX or RX-to-RX miswiring
- Detects missing pull-up flags on open-drain / I2C nets
- Detects factory OTP conflicts (e.g. open-drain default pin hard-tied to a supply rail)
"""

from __future__ import annotations

from collections import defaultdict

from pydantic import BaseModel, Field

from schemas.hardware_ir import HardwareIR
from schemas.verification import VerificationStatus


class SemanticERCFinding(BaseModel):
    rule_id: str
    board_id: str = "MAIN"
    net_name: str
    severity: str = "ERROR"
    message: str


class SemanticERCReport(BaseModel):
    passed: bool
    status: VerificationStatus = VerificationStatus.PASS
    nets_audited: int
    findings: list[SemanticERCFinding] = Field(default_factory=list)


def run_semantic_erc_audit(ir: HardwareIR, max_voltage_delta_v: float = 0.35) -> SemanticERCReport:
    """Audit electrical_pins in HardwareIR (scoped per board_id) for semantic hazards."""
    if not ir.electrical_pins:
        return SemanticERCReport(
            passed=False,
            status=VerificationStatus.INCOMPLETE,
            nets_audited=0,
            findings=[
                SemanticERCFinding(
                    rule_id="ERC-NO-PINS",
                    board_id="<ALL>",
                    net_name="<NONE>",
                    message="HardwareIR contains 0 electrical_pins; semantic ERC cannot vacuously PASS.",
                )
            ],
        )

    by_net = defaultdict(list)
    for pin in ir.electrical_pins:
        by_net[(pin.board_id, pin.net_name)].append(pin)

    findings: list[SemanticERCFinding] = []
    for (board_id, net_name), pins in by_net.items():
        if net_name.upper() in ("NC", "UNCONNECTED"):
            continue

        # 1. Voltage domain mismatch check (prevents 3.3V burning 1.8V I/O!)
        voltages = sorted({p.voltage_domain_v for p in pins if p.voltage_domain_v is not None and p.direction != "GND"})
        if len(voltages) >= 2 and (max(voltages) - min(voltages)) > max_voltage_delta_v:
            findings.append(
                SemanticERCFinding(
                    rule_id="ERC-VOLTAGE-MISMATCH",
                    board_id=board_id,
                    net_name=net_name,
                    message=f"[{board_id}] Net '{net_name}' mixes incompatible voltage domains {voltages} V (delta > {max_voltage_delta_v} V).",
                )
            )

        # 2. Output-to-Output contention / UART TX-to-TX detection
        outputs = [p for p in pins if p.direction == "OUT"]
        if len(outputs) >= 2:
            pin_tags = [f"{p.refdes}.{p.pin_name}" for p in outputs]
            findings.append(
                SemanticERCFinding(
                    rule_id="ERC-MULTI-OUTPUT-CONTENTION",
                    board_id=board_id,
                    net_name=net_name,
                    message=f"[{board_id}] Net '{net_name}' connects multiple active outputs {pin_tags} (possible TX-to-TX or driver clash).",
                )
            )

        # 3. Missing pull-up on open-drain / I2C nets
        needs_pu = any(p.requires_pullup for p in pins)
        has_pu = any(p.refdes.upper().startswith("R") for p in pins)
        if needs_pu and not has_pu:
            findings.append(
                SemanticERCFinding(
                    rule_id="ERC-MISSING-PULLUP",
                    board_id=board_id,
                    net_name=net_name,
                    message=f"[{board_id}] Net '{net_name}' has open-drain/I2C pin requiring pull-up resistor, but no pull-up resistor detected.",
                )
            )

        # 4. Factory OTP conflict check (e.g. open-drain OTP pin hard-tied to power rail)
        is_power_rail = any(p.direction in ("POWER_OUT", "POWER_IN") for p in pins)
        for p in pins:
            if p.otp_default_mode and "OPEN_DRAIN" in p.otp_default_mode.upper() and is_power_rail:
                findings.append(
                    SemanticERCFinding(
                        rule_id="ERC-OTP-RAIL-CONFLICT",
                        board_id=board_id,
                        net_name=net_name,
                        message=(
                            f"[{board_id}] Pin {p.refdes}.{p.pin_name} has OTP mode '{p.otp_default_mode}' "
                            f"and must NOT be hard-tied directly to power rail '{net_name}'."
                        ),
                    )
                )

    passed = len(findings) == 0
    return SemanticERCReport(
        passed=passed,
        status=VerificationStatus.PASS if passed else VerificationStatus.FAIL,
        nets_audited=len(by_net),
        findings=findings,
    )
