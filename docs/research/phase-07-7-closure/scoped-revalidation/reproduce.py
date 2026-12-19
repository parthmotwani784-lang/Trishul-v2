"""Emit deterministic shadow decisions and existing transaction counts using synthetic fixtures."""

import argparse
import hashlib
import json
import runpy
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[4]
SOURCES = (
    "scripts/p77_guardian_shadow.py",
    "scripts/benchmark_integrated_guardian.py",
    "tests/integration/test_p77_guardian_shadow.py",
    "tests/unit/test_guardian.py",
    "tests/unit/test_policy_integration.py",
    "docs/research/phase-07-7-closure/root_cause_experiments.py",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if sys.version_info[:3] != (3, 14, 11) or not sys._is_gil_enabled():
        parser.error("Use standard CPython 3.14.11 with locked dependencies")
    sys.path.insert(0, str(ROOT / "src"))
    cases = runpy.run_path(str(ROOT / SOURCES[2]))
    transaction = runpy.run_path(str(ROOT / SOURCES[-1]))["transaction_trial"]
    with TemporaryDirectory(prefix="trishul-shadow-") as folder:
        path = Path(folder)
        evidence = []
        for name, expected in cases["CASES"]:
            item = cases["scenario"](path / (name + ".sqlite"), name)
            assert item["comparison"]["reason"] == expected, item["comparison"]
            evidence.append(item)
        evidence.append(cases["scenario"](path / "numeric.sqlite", "liability"))
        group = transaction(path / "bounded.sqlite", 3, True, True, group_limit=2)
        independent = transaction(path / "independent.sqlite", 3, False, True)
    output = {
        "classification": "synthetic deterministic correctness evidence",
        "runtime_anchor": "baa673119bcd19a94f5c4fab12ce80e7c4908263",
        "python": ".".join(str(n) for n in sys.version_info[:3]),
        "sqlite": sqlite3.sqlite_version,
        "source_sha256_lf": {
            name: hashlib.sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for name in SOURCES
        },
        "shadow_cases": evidence,
        "transaction_cases": [
            {
                "shared_accounts": trial["accounts"],
                "requested_max_group_size": trial["requested_max_group_size"],
                "outcomes": trial["outcomes"],
                "write_transactions": trial["writer"]["write_transactions"],
                "exact_liability_and_reopen_checked": True,
            }
            for trial in (group, independent)
        ],
    }
    args.output.write_text(
        json.dumps(output, indent=2, default=str) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
