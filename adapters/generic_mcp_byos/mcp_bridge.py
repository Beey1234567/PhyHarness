"""Vendor-Neutral BYO-Solver (Bring-Your-Own-Solver) MCP Bridge Templates.

Design Principles:
- 100% vendor-neutral open protocol: contains zero proprietary SDK bindings or tool names.
- Bring-Your-Own-Solver (BYOS): connects PhyHarness to any user-hosted open-source or
  private workstation physics solver exposed via MCP / JSON-RPC.
- Zero hardcoded local paths or credentials: configured solely via environment variables.
- Hard-wrapped with SolverCapabilities negotiation, Cross-Tool Semantic Audit,
  Pre-Solver Hygiene, and Post-Solver Physical Sanity Gates.
"""

from __future__ import annotations

import os
from typing import Any, Callable

from pydantic import BaseModel, Field

from adapters.base import AdapterHealth, SimulationRequest, SimulationResult, SolverAdapter
from hooks.pre_solver_hygiene import (
    run_cross_tool_semantic_audit,
    run_post_solver_sanity_check,
    run_pre_solver_hygiene_check,
)
from schemas.hardware_ir import FidelityLevel, HardwareIR
from schemas.verification import VerificationStatus


class GenericBYOSConfig(BaseModel):
    """Environment-driven BYOS configuration (never commit local paths or secrets)."""

    circuit_mcp_endpoint: str = Field(default_factory=lambda: os.getenv("PHYHARNESS_CIRCUIT_MCP_URL", ""))
    em_mcp_endpoint: str = Field(default_factory=lambda: os.getenv("PHYHARNESS_EM_MCP_URL", ""))
    sipi_mcp_endpoint: str = Field(default_factory=lambda: os.getenv("PHYHARNESS_SIPI_MCP_URL", ""))
    em3d_mcp_endpoint: str = Field(default_factory=lambda: os.getenv("PHYHARNESS_EM3D_MCP_URL", ""))
    pcb_cli_bin: str = Field(default_factory=lambda: os.getenv("PHYHARNESS_KICAD_CLI", "kicad-cli"))
    default_planar_em_engine: str = "planar_mom_2p5d"
    require_surface_roughness_above_ghz: float = 24.0


MCPInvoker = Callable[[str, str, dict[str, Any]], dict[str, Any]]


def _invoke_safely(invoker: MCPInvoker, server: str, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Turn a transport failure into a failed result so callers always get a status back."""
    try:
        return invoker(server, tool, arguments)
    except Exception as exc:
        return {"success": False, "error_message": f"MCP call '{tool}' failed: {type(exc).__name__}: {exc}"}


class ExternalEMMCPAdapter(SolverAdapter):
    """Vendor-neutral MCP bridge for external planar EM + EM-circuit co-simulation backends."""

    adapter_name = "external_em_mcp_byos"
    supported_fidelities = {
        FidelityLevel.L1_CALIBRATED_SCHEMATIC,
        FidelityLevel.L2_MOM_COARSE_EM,
        FidelityLevel.L3_FULL_3D_SIGN_OFF,
    }
    supported_analyses = {
        "rf_matching_sp",
        "rf_2port_sp",
        "mom_planar_antenna",
        "3d_fem_radome",
    }
    supported_dimensions = {"2D_circuit", "2.5D_MoM", "3D_EM"}
    supported_input_formats = {"hardware_ir", "odb++", "step"}

    def __init__(
        self,
        config: GenericBYOSConfig | None = None,
        mcp_invoker: MCPInvoker | None = None,
    ) -> None:
        self.config = config or GenericBYOSConfig()
        self.mcp_invoker = mcp_invoker

    def health_check(self, public_sanitized: bool = True) -> AdapterHealth:
        configured = bool(self.config.em_mcp_endpoint) or self.mcp_invoker is not None
        return AdapterHealth(
            adapter_name=self.adapter_name,
            ready=configured,
            version="BYOS-EM-MCP-Contract-v0.2",
            license_mode="BYOS (User-Provided Local/Open Solver)",
            endpoint_or_path="[REDACTED_BYOS_ENDPOINT]" if public_sanitized else self.config.em_mcp_endpoint,
            notes="Set PHYHARNESS_EM_MCP_URL or inject an MCPInvoker to execute external EM solves.",
        )

    def build_mcp_payload(self, request: SimulationRequest) -> dict[str, Any]:
        """Translate Solver-Agnostic SimulationRequest into a neutral MCP call payload."""
        max_f = max(request.freq_ghz) if request.freq_ghz else float(request.parameters.get("max_freq_ghz", 64.0))
        return {
            "tool": "em_run_analysis",
            "arguments": {
                "request_id": request.request_id,
                "analysis_type": request.analysis_type,
                "engine": request.parameters.get("engine", self.config.default_planar_em_engine),
                "odb_archive": request.full_odb_path or "<REQUIRED_FULL_BOARD_ODB>",
                "freq_ghz": request.freq_ghz,
                "cells_per_wavelength": request.parameters.get(
                    "cells_per_wavelength", 20 if request.fidelity == FidelityLevel.L3_FULL_3D_SIGN_OFF else 15
                ),
                "surface_roughness_model": (
                    "Huray" if max_f >= self.config.require_surface_roughness_above_ghz else "Smooth"
                ),
                "include_dc_0hz": bool(request.parameters.get("has_dc_0hz_point", True)),
                "role_swap_cosim": bool(request.parameters.get("role_swap_cosim", False)),
                "enclosure_cutout_bbox_mm": request.cutout_enclosure_bbox_mm,
            },
        }

    def run_simulation(
        self,
        request: SimulationRequest,
        ir_for_audit: HardwareIR | None = None,
    ) -> SimulationResult:
        cap_err = self.validate_request(request)
        if cap_err is not None:
            return SimulationResult(
                request_id=request.request_id,
                adapter_name=self.adapter_name,
                fidelity=request.fidelity,
                analysis_type=request.analysis_type,
                success=False,
                status=VerificationStatus.BLOCKED,
                error_message=cap_err,
            )

        # 1. Cross-tool semantic audit (Layout vs Circuit role — zero ghost components)
        if ir_for_audit is not None:
            role_audit = run_cross_tool_semantic_audit(ir_for_audit)
            if not role_audit.passed:
                return SimulationResult(
                    request_id=request.request_id,
                    adapter_name=self.adapter_name,
                    fidelity=request.fidelity,
                    analysis_type=request.analysis_type,
                    success=False,
                    status=VerificationStatus.BLOCKED,
                    error_message=f"Blocked by Cross-Tool Semantic Audit: {role_audit.violations}",
                )

        # 2. Pre-Solver Hygiene Hook
        max_f = max(request.freq_ghz) if request.freq_ghz else float(request.parameters.get("max_freq_ghz", 64.0))
        pre = run_pre_solver_hygiene_check(
            fidelity=request.fidelity,
            analysis_type=request.analysis_type,
            max_freq_ghz=max_f,
            cells_per_wavelength=float(
                request.parameters.get("cells_per_wavelength", 20 if request.fidelity == FidelityLevel.L3_FULL_3D_SIGN_OFF else 15)
            ),
            surface_roughness_enabled=bool(
                request.parameters.get("surface_roughness_enabled", max_f >= self.config.require_surface_roughness_above_ghz)
            ),
            port_deembedding_enabled=bool(request.parameters.get("port_deembedding_enabled", True)),
            uses_full_board_odb=bool(request.full_odb_path),
            dc_ir_power_pin_only=bool(request.parameters.get("dc_ir_power_pin_only", True)),
            has_dc_0hz_point=bool(request.parameters.get("has_dc_0hz_point", True)),
        )
        if not pre.passed:
            return SimulationResult(
                request_id=request.request_id,
                adapter_name=self.adapter_name,
                fidelity=request.fidelity,
                analysis_type=request.analysis_type,
                success=False,
                status=VerificationStatus.BLOCKED,
                error_message=f"Blocked by Pre-Solver Hygiene Hook: {pre.violations}",
            )

        payload = self.build_mcp_payload(request)
        if self.mcp_invoker is None:
            return SimulationResult(
                request_id=request.request_id,
                adapter_name=self.adapter_name,
                fidelity=request.fidelity,
                analysis_type=request.analysis_type,
                success=False,
                status=VerificationStatus.INCOMPLETE,
                error_message=(
                    "External BYOS MCP invoker is not attached in protocol template mode. "
                    f"Prepared sanitized MCP payload for tool '{payload['tool']}'."
                ),
            )

        raw = _invoke_safely(self.mcp_invoker, "em_solver", payload["tool"], payload["arguments"])
        result = SimulationResult(
            request_id=request.request_id,
            adapter_name=self.adapter_name,
            fidelity=request.fidelity,
            analysis_type=request.analysis_type,
            success=bool(raw.get("success", False)),
            freq_ghz=raw.get("freq_ghz", []),
            s11_complex=raw.get("s11_complex", []),
            s21_complex=raw.get("s21_complex", []),
            metrics=raw.get("metrics", {}),
            max_singular_value=raw.get("max_singular_value"),
            max_reciprocity_error=raw.get("max_reciprocity_error"),
            mesh_delta_s=raw.get("mesh_delta_s"),
            artifact_paths=raw.get("artifact_paths", []),
            error_message=raw.get("error_message"),
        )

        # 3. Output-schema + Post-Solver Physical Sanity Gate (Passivity, Reciprocity, Mesh Convergence)
        result = self.validate_result(request, result)
        if not result.success:
            return result

        post = run_post_solver_sanity_check(
            result,
            require_mesh_convergence=(request.fidelity == FidelityLevel.L3_FULL_3D_SIGN_OFF),
        )
        if not post.passed:
            result.success = False
            result.status = post.status
            result.error_message = f"Rejected by Post-Solver Sanity Gate: {post.violations}"
        return result


class ExternalSIPIMCPAdapter(SolverAdapter):
    """Vendor-neutral MCP bridge for full-board 3D PI (DC-IR / AC PDN) & SI (PA-SI) backends."""

    adapter_name = "external_sipi_mcp_byos"
    supported_fidelities = {FidelityLevel.L2_MOM_COARSE_EM, FidelityLevel.L3_FULL_3D_SIGN_OFF}
    supported_analyses = {"3d_dc_ir", "3d_ac_pdn", "pa_si_eye"}
    supported_dimensions = {"3D_PCB"}
    supported_input_formats = {"odb++"}

    def __init__(self, config: GenericBYOSConfig | None = None, mcp_invoker: MCPInvoker | None = None) -> None:
        self.config = config or GenericBYOSConfig()
        self.mcp_invoker = mcp_invoker

    def health_check(self, public_sanitized: bool = True) -> AdapterHealth:
        configured = bool(self.config.sipi_mcp_endpoint) or self.mcp_invoker is not None
        return AdapterHealth(
            adapter_name=self.adapter_name,
            ready=configured,
            version="BYOS-SIPI-MCP-Contract-v0.2",
            license_mode="BYOS (User-Provided Local/Open Solver)",
            endpoint_or_path="[REDACTED_BYOS_ENDPOINT]" if public_sanitized else self.config.sipi_mcp_endpoint,
            notes="Enforces Full-Board ODB++ import & strict Power-Pin-Only DC-IR boundary conditions.",
        )

    def run_simulation(self, request: SimulationRequest) -> SimulationResult:
        cap_err = self.validate_request(request)
        if cap_err is not None:
            return SimulationResult(
                request_id=request.request_id,
                adapter_name=self.adapter_name,
                fidelity=request.fidelity,
                analysis_type=request.analysis_type,
                success=False,
                status=VerificationStatus.BLOCKED,
                error_message=cap_err,
            )

        pre = run_pre_solver_hygiene_check(
            fidelity=request.fidelity,
            analysis_type=request.analysis_type,
            max_freq_ghz=max(request.freq_ghz) if request.freq_ghz else 10.0,
            cells_per_wavelength=float(request.parameters.get("cells_per_wavelength", 20.0)),
            surface_roughness_enabled=bool(request.parameters.get("surface_roughness_enabled", True)),
            port_deembedding_enabled=True,
            uses_full_board_odb=bool(request.full_odb_path),
            dc_ir_power_pin_only=bool(request.parameters.get("dc_ir_power_pin_only", True)),
            has_dc_0hz_point=bool(request.parameters.get("has_dc_0hz_point", True)),
        )
        if not pre.passed:
            return SimulationResult(
                request_id=request.request_id,
                adapter_name=self.adapter_name,
                fidelity=request.fidelity,
                analysis_type=request.analysis_type,
                success=False,
                status=VerificationStatus.BLOCKED,
                error_message=f"Blocked by Pre-Solver Hygiene Hook: {pre.violations}",
            )

        if self.mcp_invoker is None:
            return SimulationResult(
                request_id=request.request_id,
                adapter_name=self.adapter_name,
                fidelity=request.fidelity,
                analysis_type=request.analysis_type,
                success=False,
                status=VerificationStatus.INCOMPLETE,
                error_message=(
                    f"External BYOS SI/PI MCP invoker not attached; full-board ODB++ pre-flight checks PASSED "
                    f"for analysis '{request.analysis_type}'."
                ),
            )

        raw = _invoke_safely(
            self.mcp_invoker, "sipi_solver", f"sipi_run_{request.analysis_type}", request.model_dump()
        )
        result = SimulationResult(
            request_id=request.request_id,
            adapter_name=self.adapter_name,
            fidelity=request.fidelity,
            analysis_type=request.analysis_type,
            success=bool(raw.get("success", False)),
            freq_ghz=raw.get("freq_ghz", []),
            metrics=raw.get("metrics", {}),
            max_singular_value=raw.get("max_singular_value"),
            max_reciprocity_error=raw.get("max_reciprocity_error"),
            mesh_delta_s=raw.get("mesh_delta_s"),
            artifact_paths=raw.get("artifact_paths", []),
            error_message=raw.get("error_message"),
        )
        result = self.validate_result(request, result)
        if not result.success:
            return result

        # S-parameters only exist for the AC analyses; DC-IR and eye results have none.
        has_s_params = request.analysis_type == "3d_ac_pdn" or result.max_singular_value is not None
        post = run_post_solver_sanity_check(
            result,
            is_passive_network=has_s_params,
            is_reciprocal_network=has_s_params,
            require_mesh_convergence=(
                has_s_params and request.fidelity == FidelityLevel.L3_FULL_3D_SIGN_OFF
            ),
        )
        if not post.passed:
            result.success = False
            result.status = post.status
            result.error_message = f"Rejected by Post-Solver Sanity Gate: {post.violations}"
        return result
