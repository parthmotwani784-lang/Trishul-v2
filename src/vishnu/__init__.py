"""VISHNU strategy research and qualification package.

VISHNU owns offline strategy qualification: dataset and feature qualification,
frozen V11 integration through supported adapters, screening and validation,
robustness and prop-firm compatibility, strategy artifact and approval
lifecycle, and integration-readiness interfaces.

VISHNU does not modify the frozen V11 engine, Night Backtester, A24 runtime,
TRISHUL or ROLEX. It produces qualification evidence only and never grants
execution or broker-dispatch authority.
"""

from __future__ import annotations

__version__ = "vishnu-research-v1.0"
VISHNU_ENGINE_VERSION: str = __version__

__all__ = ["__version__", "VISHNU_ENGINE_VERSION"]
