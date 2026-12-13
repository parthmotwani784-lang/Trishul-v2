"""Verify restartable reconstruction beyond the former event cap in a synthetic file."""

import argparse
import json
import runpy
import tempfile
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from typing import Any

from trishul.contracts.firm import FirmObservation
from trishul.contracts.rule_evidence import record_digest
from trishul.firm_intelligence import evaluate
from trishul.risk_authority.checkpoints import legacy_result
from trishul.risk_authority.guardian import GuardianLedger

ROOT = Path(__file__).resolve().parents[1]


def extend_fixture(ledger: Any, ready: Any, scope: Any, total: int) -> list[FirmObservation]:
    key = record_digest(scope.binding.account)
    initial = ready.checkpoint.latest
    mark = initial.observation.model_dump(mode="json")
    sample = initial.model_dump(mode="json")
    mark_at = initial.observation.event_at
    original = ready.enrollment.legacy_binding
    first = FirmObservation(
        schema_version=1,
        binding=original,
        sequence=1,
        event_at=original.opened_at,
        received_at=original.opened_at,
        gross_balance=initial.observation.gross_balance,
        floating_pnl=initial.observation.floating_pnl,
        cumulative_cash_flow=initial.observation.cash_flow,
        cumulative_fees=initial.observation.fees,
    )
    rest = FirmObservation(
        schema_version=1,
        binding=original,
        sequence=2,
        event_at=mark_at,
        received_at=mark_at,
        gross_balance=initial.observation.gross_balance,
        floating_pnl=initial.observation.floating_pnl,
        cumulative_cash_flow=initial.observation.cash_flow,
        cumulative_fees=initial.observation.fees,
    )
    reference = [first, rest]
    previous = record_digest(initial)
    with ledger._connect() as db:
        db.execute("BEGIN IMMEDIATE")
        for index in range(3, total + 1):
            identity = f"fixture-event-{index}"
            payload: bytes = json.dumps(
                sample
                | {
                    "event_id": identity,
                    "predecessor": previous,
                    "observation": mark | {"sequence": index},
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("ascii")
            digest = sha256(payload).hexdigest()
            db.execute(
                "INSERT INTO integration_records VALUES('EquityEvent',?,?)", (digest, payload)
            )
            db.execute(
                "INSERT INTO integration_events VALUES(?,?,?,?)", (key, index, identity, digest)
            )
            reference.append(rest.model_copy(update={"sequence": index}))
            previous = digest
        db.execute("COMMIT")
    return reference


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--events", type=int, default=50003)
    parser.add_argument("--guardian", action="store_true")
    args = parser.parse_args()
    if not 3 <= args.events <= 100000:
        raise ValueError("Event count outside bounded fixture range")
    fixture = runpy.run_path(str(ROOT / "tests/unit/test_policy_integration.py"))
    kit = fixture["prepare"]()
    with tempfile.TemporaryDirectory(prefix="trishul-rebuild-test-") as folder:
        path = Path(folder) / "verified.sqlite"
        ledger, clock = fixture["open_ledger"](path, (kit,))
        if args.guardian:
            ledger = GuardianLedger(path, clock, ledger.trust)
            assert ledger.enable_guardian().status == "committed"
        ready = fixture["install"](ledger, clock, kit)
        guardian_state = None
        if args.guardian:
            test = runpy.run_path(str(ROOT / "tests/unit/test_guardian.py"))
            test["healthy"](ledger, ready)
            assert test["control"](ledger, ready, "kill", "long-replay-kill").status == "committed"
            guardian_state = ledger.guardian_state(ready.request.session)
        reference = extend_fixture(ledger, ready, kit.scope, args.events)
        began = perf_counter()
        assert ledger.begin_checkpoint_rebuild(kit.scope).status == "committed"
        batches, reopens = 0, 0
        while True:
            result = ledger.step_checkpoint_rebuild(kit.scope, limit=1024)
            assert result.status == "committed", result
            batches += 1
            if batches % 10 == 0:
                if args.guardian:
                    ledger = GuardianLedger(path, clock, ledger.trust)
                else:
                    ledger, _ = fixture["open_ledger"](path, (kit,), clock)
                reopens += 1
            if result.reason == "rebuild_ready_for_review":
                break
        tested = ledger.preview_checkpoint_rebuild(kit.scope)
        assert tested.latest.observation.sequence == args.events
        elapsed = perf_counter() - began
        before = perf_counter()
        oracle = evaluate(kit.request.rule, kit.request.binding, reference, clock.at)
        actual = legacy_result(tested)
        assert (actual.status, actual.daily, actual.overall) == (
            oracle.status,
            oracle.daily,
            oracle.overall,
        )
        oracle_elapsed = perf_counter() - before
        signed = fixture["signed"](tested, record_digest(kit.scope), "long-rebuild-proof")
        assert ledger.rebuild_checkpoint(kit.scope, signed, "owner-proposer").status == "committed"
        assert ledger.hold(kit.scope)[1] == "checkpoint_reconciled_requires_reset"
        if guardian_state is not None:
            assert ledger.guardian_state(ready.request.session) == guardian_state
            assert guardian_state.mode == "kill"
        print(
            json.dumps(
                {
                    "events": args.events,
                    "batch_limit": 1024,
                    "batches": batches,
                    "reopens": reopens,
                    "rebuild_seconds": elapsed,
                    "full_oracle_seconds": oracle_elapsed,
                    "parity": True,
                    "reviewed_commit": True,
                    "reset_still_required": True,
                    "guardian_latch_preserved": guardian_state is not None,
                }
            )
        )


if __name__ == "__main__":
    main()
