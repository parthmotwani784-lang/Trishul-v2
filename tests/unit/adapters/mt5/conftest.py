"""Pytest configuration for MT5 adapter tests.

Ensures the ``src`` layout package is importable without installing it,
and that no test accidentally imports or initializes MetaTrader5.
"""

import sys
from pathlib import Path

# Make `trishul` importable from the src layout.
SRC = Path(__file__).resolve().parents[4] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


# Install an import hook that raises if any test imports MetaTrader5.
class _Meta5Blocker:
    def find_spec(self, name, path=None, target=None):
        if name == "MetaTrader5" or (name or "").startswith("MetaTrader5."):
            raise ImportError(
                "MetaTrader5 is blocked in offline adapter tests; use MockTransport"
            )
        return None


sys.meta_path.insert(0, _Meta5Blocker())
