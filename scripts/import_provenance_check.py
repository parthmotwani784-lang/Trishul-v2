"""Import provenance check for Phase 7.7 rolling-account research.

Verifies that trishul.risk_authority modules are loaded from the intended
research worktree (TRISHUL-p77-rolling-routing/src), not from a different
worktree or installed package. Prevents cross-worktree contamination that
could invalidate test results.

Usage:
    python scripts/import_provenance_check.py

Exits 0 if all modules resolve to the expected worktree, non-zero otherwise.
"""

from __future__ import annotations

import sys
from pathlib import Path

EXPECTED_SRC = Path(__file__).resolve().parents[1] / "src"

MODULES = [
    "trishul.risk_authority.ledger",
    "trishul.risk_authority.policy_ledger",
    "trishul.risk_authority.guardian",
    "trishul.risk_authority.prepared_accounts",
]


def check_provenance() -> list[str]:
    """Return list of error messages if any module resolves incorrectly."""
    errors: list[str] = []
    for mod_name in MODULES:
        try:
            mod = __import__(mod_name, fromlist=["x"])
        except ImportError as exc:
            errors.append(f"{mod_name}: import failed: {exc}")
            continue
        mod_file = getattr(mod, "__file__", None)
        if mod_file is None:
            errors.append(f"{mod_name}: no __file__ attribute (namespace package?)")
            continue
        mod_path = Path(mod_file).resolve()
        expected = EXPECTED_SRC.resolve()
        # Use pathlib's is_relative_to for correct cross-platform comparison
        try:
            mod_path.relative_to(expected)
        except ValueError:
            errors.append(
                f"{mod_name}: resolved to {mod_path}, expected under {expected}"
            )
        else:
            print(f"OK   {mod_name} -> {mod_path}")
    return errors


def main() -> int:
    errors = check_provenance()
    if errors:
        print(f"\nFAIL: {len(errors)} module(s) resolved outside expected worktree:")
        for e in errors:
            print(f"  - {e}")
        print(f"\nExpected src: {EXPECTED_SRC}")
        print(f"sys.path entries containing 'trishul' or 'TradingProjects':")
        for p in sys.path:
            if "trishul" in p.lower() or "tradingprojects" in p.lower():
                print(f"  {p}")
        return 1
    print(f"\nPASS: all {len(MODULES)} modules resolve to {EXPECTED_SRC.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
