import argparse
import hashlib
import json
import platform
import runpy
import sqlite3
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
parser.add_argument("out", type=Path)
args = parser.parse_args()
driver = args.source.resolve() / "docs/research/phase-07-7-closure/root_cause_experiments.py"
probe = runpy.run_path(str(driver))
profile = probe["transaction_trial"]
with tempfile.TemporaryDirectory(prefix="p77-profile-") as folder:
    root = Path(folder)
    rows = [profile(root / f"single-{i}.sqlite", 1, False, False) for i in range(5)]
    from trishul.risk_authority import policy_ledger
    from trishul.risk_authority.exposure_index import generation

    ledger, items, books, parts, env, offers = probe["seed"](root / "domain.sqlite", 5, False)
    account = offers[0].request.session.account
    cache = probe["PreparedAccounts"](ledger)
    assert cache.refresh(account)
    original = cache.current(account)
    assert original is not None
    with ledger._connect() as db:
        before = generation(db)
    with patch.object(
        policy_ledger, "account_exposure", wraps=policy_ledger.account_exposure
    ) as read:
        assert cache.refresh(account)
        warm_reads = read.call_count
        changes = probe["BENCH"]["maintain"](ledger, items, books, parts, env)
        assert all(change["status"] == "committed" for change in changes)
        unaffected = cache.current(account) == original
        assert unaffected and cache.refresh(account)
        refreshed_reads = read.call_count - warm_reads
        assert cache.current(account) == original
    with ledger._connect() as db:
        after = generation(db)
    assert before < after and warm_reads == 0 and refreshed_reads == 1
    domain = dict(
        ready_state_retained=unaffected,
        generation_before=before,
        generation_after=after,
        warm_exposure_reads=warm_reads,
        exposure_reads_after_unrelated_maintenance=refreshed_reads,
    )
data = {
    "source": subprocess.check_output(
        ["git", "-C", str(args.source), "rev-parse", "HEAD"], text=True
    ).strip(),
    "driver_sha256": hashlib.sha256(driver.read_bytes()).hexdigest(),
    "sqlite": sqlite3.sqlite_version,
    "python": platform.python_version(),
    "classification": "non-isolated / instrumented",
    "trials": rows,
    "independent_domain": domain,
}
args.out.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
