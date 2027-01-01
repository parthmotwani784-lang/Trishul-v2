"""VISHNU test path setup.

Makes the baseline research modules (research/backtesting) and the src
namespace package (src/vishnu, src/trishul, src/night_backtester) importable
without installing anything.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(_ROOT / "research" / "backtesting"), str(_ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
