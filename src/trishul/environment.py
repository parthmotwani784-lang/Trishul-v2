"""Explicit environment selection for the offline foundation."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class OfflineConfig:
    mode: Literal["offline"] = "offline"


def select_environment(mode: str | None) -> OfflineConfig:
    """Require an explicit offline selection before enabling the foundation."""
    if mode != "offline":
        raise ValueError("An explicit offline environment is required")
    return OfflineConfig()
