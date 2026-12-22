"""Unified multi-state verification verdict enum for deterministic hardware gates.

Replaces error-prone boolean-only checks so missing evidence, non-finite solver metrics,
and unexecuted hooks can NEVER silently return PASS.
"""

from __future__ import annotations

from enum import Enum


class VerificationStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    BLOCKED = "BLOCKED"
    INCOMPLETE = "INCOMPLETE"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    WAIVED = "WAIVED"
    INVALID = "INVALID"
