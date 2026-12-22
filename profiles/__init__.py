"""Built-in capability profiles packaged inside PhyHarness."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

PROFILES_DIR = Path(__file__).resolve().parent


def load_profile(name: str) -> dict[str, Any]:
    """Load a built-in profile YAML by stem (e.g. 'lite_ai_hardware', 'pro_wireless_device', 'ultra_multiphysics')."""
    fname = name if name.endswith(".yaml") else f"{name}.yaml"
    path = PROFILES_DIR / fname
    if not path.exists():
        raise FileNotFoundError(f"Unknown PhyHarness profile '{name}' (expected {path}).")
    return dict(yaml.safe_load(path.read_text(encoding="utf-8")))


__all__ = ["PROFILES_DIR", "load_profile"]
