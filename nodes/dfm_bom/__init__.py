"""DFM & Real-Time BOM Cost / Supply-Chain Verification Swimlane."""

from schemas.hardware_ir import HardwareIR


def summarize_bom_cost_usd(ir: HardwareIR) -> dict[str, object]:
    """Compute orderable BOM count and estimated unit cost (excluding printed PCB structures)."""
    orderable = [c for c in ir.components if not c.exclude_from_bom and not c.is_printed_structure]
    missing_price = [c.refdes for c in orderable if c.unit_cost_usd is None]
    total_usd = round(sum(c.unit_cost_usd or 0.0 for c in orderable), 4)
    return {
        "orderable_line_count": len(orderable),
        "excluded_printed_or_dnp_count": len(ir.components) - len(orderable),
        "known_cost_usd": total_usd,
        "missing_price_refdes": missing_price,
    }
