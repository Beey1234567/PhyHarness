"""Vendor-neutral BYO-Solver MCP bridge contracts for external physics backends."""

from adapters.generic_mcp_byos.mcp_bridge import (
    ExternalEMMCPAdapter,
    ExternalSIPIMCPAdapter,
    GenericBYOSConfig,
    MCPInvoker,
)

__all__ = [
    "ExternalEMMCPAdapter",
    "ExternalSIPIMCPAdapter",
    "GenericBYOSConfig",
    "MCPInvoker",
]
