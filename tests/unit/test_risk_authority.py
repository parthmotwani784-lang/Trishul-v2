import json
import os
import platform
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from hashlib import sha256
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from time import perf_counter_ns

import pytest

from trishul.contracts.decision import TradeSignal
from trishul.contracts.execution import ExecutionReport
from trishul.contracts.firm import DrawdownLimit, FirmBinding, FirmObservation, FirmRule
from trishul.contracts.identity import (
    AccountIdentity,
    AccountSnapshot,
    SessionIdentity,
    StrategyIdentity,
)
from trishul.contracts.market import InstrumentSpec
from trishul.contracts.risk import (
    BudgetConfig,
    CurrencyConversion,
    RiskRequest,
    SizingInputs,
    SyntheticApproval,
)
from trishul.contracts.types import canonical_bytes, utc_datetime
from trishul.firm_intelligence import rule_digest
from trishul.risk_authority import ledger as storage
from trishul.risk_authority.authorization import authorize
from trishul.risk_authority.ledger import CandidateLedger, Exposure, UnsupportedLedger
from trishul.risk_authority.sizing import size_position

NOW = utc_datetime("2026-01-05T12:00:00Z")
OPEN = NOW - timedelta(seconds=5)
EXPIRY = NOW + timedelta(minutes=2)
DIGEST = sha256(b"synthetic Phase 5 fixture").hexdigest()
ZERO = Decimal(0)


class FixedClock:
    def now_utc(self) -> datetime:
        return NOW

    def monotonic_ns(self) -> int:
        return 0


def portfolio(request: RiskRequest, account_cap: str = "10000", shared_cap: str = "20000"):
    return BudgetConfig(
        schema_version=1,
        session=request.session,
        rule_digest=request.binding.rule_digest,
        currency="USD",
        account_revision="1",
        portfolio_id="fixture-portfolio",
        portfolio_revision="1",
        account_limit=Decimal(account_cap),
        portfolio_limit=Decimal(shared_cap),
    )


def request_for(intent: str = "intent", account_id: str = "account-a") -> RiskRequest:
    account = AccountIdentity(
        schema_version=1,
        environment="offline",
        broker_id="fixture-broker",
        server_id="fixture-server",
        account_id=account_id,
    )
    session = SessionIdentity(
        schema_version=1, account=account, session_id="fixture-session", fencing_token=1
    )
    strategy = StrategyIdentity(
        schema_version=1, strategy_id="fixture-strategy", revision="1", artifact_digest=DIGEST
    )
    signal = TradeSignal(
        schema_version=1,
        kind="trade_signal",
        signal_id="fixture-signal",
        environment="offline",
        strategy=strategy,
        instrument_id="EURUSD",
        side="buy",
        observed_at=NOW,
        expires_at=EXPIRY,
    )
    snapshot = AccountSnapshot(
        schema_version=1,
        kind="account_snapshot",
        snapshot_id="fixture-snapshot",
        account=account,
        session=session,
        observed_at=NOW,
        expires_at=EXPIRY,
        currency="USD",
        balance=Decimal("10000"),
        equity=Decimal("10000"),
        available_margin=Decimal("9000"),
    )
    instrument = InstrumentSpec(
        schema_version=1,
        instrument_id="EURUSD",
        canonical_symbol="EURUSD",
        valuation_account=account,
        observed_at=NOW,
        expires_at=EXPIRY,
        quote_currency="USD",
        tick_size=Decimal("0.0001"),
        point_size=Decimal("0.00001"),
        tick_value=Decimal("10"),
        tick_value_currency="USD",
        quantity_step=Decimal("0.01"),
        minimum_quantity=Decimal("0.1"),
        display_pip=Decimal("0.0001"),
    )
    sizing = SizingInputs(
        schema_version=1,
        instrument=instrument,
        conversion=None,
        entry=Decimal("1.10000"),
        stop=Decimal("1.09910"),
        max_quantity=Decimal("2"),
        spread_buffer=Decimal("0.00005"),
        slippage_buffer=Decimal("0.00005"),
        round_trip_fee_per_lot=Decimal(2),
        fixed_fee=Decimal(2),
        observed_at=NOW,
        expires_at=EXPIRY,
        source_digest=DIGEST,
        provenance="synthetic",
    )
    rule = FirmRule.model_validate(
        {
            "schema_version": 1,
            "revision": "1",
            "effective_from": "2025-01-01T00:00:00Z",
            "effective_until": None,
            "currency": "USD",
            "daily": None,
            "max_age_seconds": 120,
            "overall": {
                "schema_version": 1,
                "basis": "equity",
                "high_water": "static",
                "unit": "amount",
                "threshold": "20000",
                "equality": "breach_on_equal",
            },
            "scope": {
                "schema_version": 1,
                "firm_id": "fixture-firm",
                "program_id": "fixture",
                "phase_id": "1",
            },
            "source": {
                "schema_version": 1,
                "reference": "Synthetic fixture",
                "digest": DIGEST,
                "verification": "synthetic",
            },
            "reset": {
                "schema_version": 1,
                "zone": "UTC",
                "tzdata_version": "2026.6",
                "hour": 0,
                "minute": 0,
                "fold": "reject",
                "gap": "reject",
            },
            "cash_flows": "neutralize",
            "fees": "net",
        }
    )
    binding = FirmBinding(
        schema_version=1,
        account=account,
        scope=rule.scope,
        currency="USD",
        rule_digest=rule_digest(rule),
        opened_at=OPEN,
    )
    observations = tuple(
        FirmObservation(
            schema_version=1,
            binding=binding,
            sequence=sequence,
            event_at=at,
            received_at=at,
            gross_balance=Decimal("10000"),
            floating_pnl=ZERO,
            cumulative_cash_flow=ZERO,
            cumulative_fees=ZERO,
        )
        for sequence, at in enumerate((OPEN, NOW), 1)
    )
    approval = SyntheticApproval(
        schema_version=1,
        approval_id="fixture-approval",
        artifact_digest=DIGEST,
        strategy=strategy,
        session=session,
        rule_digest=binding.rule_digest,
        instrument_digest=sha256(canonical_bytes(instrument)).hexdigest(),
        effective_from=OPEN,
        expires_at=EXPIRY,
        provenance="synthetic",
    )
    return RiskRequest(
        schema_version=1,
        intent_id=intent,
        session=session,
        signal=signal,
        snapshot=snapshot,
        sizing=sizing,
        approval=approval,
        rule=rule,
        binding=binding,
        observations=observations,
        risk_ceiling=Decimal(250),
        requested_at=NOW,
        expires_at=EXPIRY,
    )


def with_rule(
    request: RiskRequest, limit: DrawdownLimit, *, floating_pnl: str = "0"
) -> RiskRequest:
    rule = request.rule.model_copy(update={"overall": limit})
    binding = request.binding.model_copy(update={"rule_digest": rule_digest(rule)})
    first, last = request.observations
    return request.model_copy(
        update={
            "rule": rule,
            "binding": binding,
            "approval": request.approval.model_copy(update={"rule_digest": binding.rule_digest}),
            "observations": (
                first.model_copy(update={"binding": binding}),
                last.model_copy(update={"binding": binding, "floating_pnl": Decimal(floating_pnl)}),
            ),
        }
    )


def initialize(
    path: Path, request: RiskRequest, *, account_cap="10000", shared_cap="20000", busy_ms=200
):
    ledger = CandidateLedger(path, FixedClock(), busy_ms=busy_ms)
    ledger.initialize()
    assert ledger.register(portfolio(request, account_cap, shared_cap)).status == "committed"
    return ledger


def synthetic_report(request: RiskRequest, status: str, **change: object) -> ExecutionReport:
    return ExecutionReport.model_validate(
        {
            "schema_version": 1,
            "kind": "execution_report",
            "report_id": f"fixture-{status}",
            "intent_id": request.intent_id,
            "session": request.session,
            "instrument_id": "EURUSD",
            "side": "buy",
            "broker_order_id": "fixture-order" if status != "unknown" else None,
            "broker_event_id": f"fixture-{status}" if status != "unknown" else None,
            "status": status,
            "requested_quantity": "2",
            "fill_quantity": None,
            "fill_price": None,
            "cumulative_quantity": "0" if status != "unknown" else None,
            "event_at": NOW if status != "unknown" else None,
            "received_at": NOW,
        }
        | change
    )


@pytest.mark.parametrize("side", ["buy", "sell"])
def test_fx_tick_units_rounding_and_costs(side):
    sizing = request_for().sizing
    if side == "sell":
        sizing = sizing.model_copy(update={"stop": Decimal("1.10090")})
    with localcontext() as ambient:
        ambient.prec = 2
        result = size_position(sizing, side, "USD", Decimal("205.99"), NOW)
    assert result.size
    assert result.size.quantity == Decimal("1.99")
    assert result.size.reserved_amount == Decimal("204.98")


def test_jpy_conversion_and_phase_two_account_valuation():
    request = request_for()
    instrument = request.sizing.instrument.model_copy(
        update={
            "instrument_id": "USDJPY",
            "canonical_symbol": "USDJPY",
            "quote_currency": "JPY",
            "tick_value_currency": "JPY",
            "tick_size": Decimal("0.001"),
            "tick_value": Decimal(100),
        }
    )
    conversion = CurrencyConversion(
        schema_version=1,
        source_currency="JPY",
        account_currency="USD",
        account_per_source=Decimal("0.0067"),
        observed_at=NOW,
        expires_at=EXPIRY,
        source_digest=DIGEST,
        provenance="synthetic",
    )
    sizing = request.sizing.model_copy(
        update={
            "instrument": instrument,
            "conversion": conversion,
            "entry": Decimal("150.1"),
            "stop": Decimal("150.0"),
            "spread_buffer": ZERO,
            "slippage_buffer": ZERO,
        }
    )
    request = request.model_copy(
        update={
            "sizing": sizing,
            "signal": request.signal.model_copy(update={"instrument_id": "USDJPY"}),
            "approval": request.approval.model_copy(
                update={"instrument_digest": sha256(canonical_bytes(instrument)).hexdigest()}
            ),
        }
    )
    result = authorize(request, portfolio(request), ZERO, ZERO, NOW)
    assert result.commit and result.commit.decision.instrument
    assert result.commit.reservation.reserved_amount == Decimal(140)
    assert result.commit.decision.instrument.tick_value == Decimal("0.67")
    assert result.commit.decision.instrument.tick_value_currency == "USD"
    assert request.sizing.instrument.tick_value_currency == "JPY"
    assert (
        size_position(
            sizing.model_copy(update={"conversion": None}), "buy", "USD", Decimal(140), NOW
        ).reason
        == "missing_conversion"
    )
    assert (
        size_position(
            sizing.model_copy(
                update={"conversion": conversion.model_copy(update={"account_currency": "EUR"})}
            ),
            "buy",
            "USD",
            Decimal(140),
            NOW,
        ).reason
        == "missing_conversion"
    )


def test_xau_display_pip_and_point_never_replace_tick():
    sizing = request_for().sizing
    instrument = sizing.instrument.model_copy(
        update={
            "instrument_id": "XAUUSD",
            "canonical_symbol": "XAUUSD",
            "display_pip": Decimal("0.10"),
            "point_size": Decimal("0.001"),
            "tick_size": Decimal("0.01"),
            "tick_value": Decimal(1),
        }
    )
    sizing = sizing.model_copy(
        update={
            "instrument": instrument,
            "entry": Decimal("2700"),
            "stop": Decimal("2699"),
            "spread_buffer": Decimal("0.02"),
            "slippage_buffer": Decimal("0.01"),
        }
    )
    result = size_position(sizing, "buy", "USD", Decimal(212), NOW)
    assert result.size and result.size.quantity == 2 and result.size.reserved_amount == 212


@pytest.mark.parametrize("cap, reason", [("12.19", "headroom"), ("12.2", "clear")])
def test_no_minimum_uplift(cap, reason):
    result = size_position(request_for().sizing, "buy", "USD", Decimal(cap), NOW)
    assert result.reason == reason


def test_missing_tick_stale_metadata_wrong_direction_and_bounded_volume():
    sizing = request_for().sizing
    missing = sizing.instrument.model_copy(update={"tick_size": None})
    assert (
        size_position(
            sizing.model_copy(update={"instrument": missing}), "buy", "USD", Decimal(1000), NOW
        ).reason
        == "missing_metadata"
    )
    assert size_position(sizing, "buy", "USD", Decimal(1000), EXPIRY).reason == "missing_metadata"
    assert size_position(sizing, "sell", "USD", Decimal(1000), NOW).reason == "invalid_stop"
    result = size_position(
        sizing.model_copy(update={"max_quantity": Decimal("1.234")}),
        "buy",
        "USD",
        Decimal(1000),
        NOW,
    )
    assert result.size and result.size.quantity == Decimal("1.23")


@pytest.mark.parametrize(
    "field", ["strategy", "session", "rule_digest", "instrument_digest", "expired"]
)
def test_approval_binds_identity_and_freshness(field):
    request = request_for()
    changes = {
        "strategy": {
            "strategy": request.signal.strategy.model_copy(update={"artifact_digest": "0" * 64})
        },
        "session": {"session": request.session.model_copy(update={"fencing_token": 2})},
        "rule_digest": {"rule_digest": "0" * 64},
        "instrument_digest": {"instrument_digest": "0" * 64},
        "expired": {"expires_at": NOW},
    }
    bad = request.model_copy(
        update={"approval": request.approval.model_copy(update=changes[field])}
    )
    assert authorize(bad, portfolio(request), ZERO, ZERO, NOW).reason == (
        "stale_evidence" if field == "expired" else "scope_mismatch"
    )


@pytest.mark.parametrize("equality, expected", [("breach_on_equal", "1.99"), ("breach_above", "2")])
def test_drawdown_and_existing_exposure_remain_distinct(equality, expected):
    request = request_for()
    assert request.rule.overall
    limit = request.rule.overall.model_copy(
        update={"equality": equality, "threshold": Decimal(250)}
    )
    request = with_rule(request, limit, floating_pnl="-30")
    result = authorize(request, portfolio(request), Decimal(14), ZERO, NOW)
    assert result.commit and result.commit.intent.quantity == Decimal(expected)


def test_unavailable_or_breached_firm_replay_always_denies():
    request = request_for()
    budget = portfolio(request)
    empty = request.model_copy(update={"observations": ()})
    assert authorize(empty, budget, ZERO, ZERO, NOW).reason == "firm_unavailable"
    assert request.rule.overall
    limit = request.rule.overall.model_copy(update={"threshold": Decimal(10)})
    breached = with_rule(request, limit, floating_pnl="-10")
    assert authorize(breached, portfolio(breached), ZERO, ZERO, NOW).reason == "firm_breach"


def test_account_registration_pins_the_effective_rule_revision(tmp_path):
    original = request_for()
    ledger = initialize(tmp_path / "ledger.sqlite", original)
    assert original.rule.overall
    changed = with_rule(
        original, original.rule.overall.model_copy(update={"threshold": Decimal("19999")})
    )
    assert ledger.register(portfolio(changed)).status == "conflict"
    assert ledger.reserve(changed).reason == "scope_mismatch"
    assert ledger.reserve(original).status == "committed"


def test_atomic_records_replay_conflict_and_auditing(tmp_path):
    path = tmp_path / "ledger.sqlite"
    request = request_for()
    ledger = initialize(path, request)
    first = ledger.reserve(request)
    assert first.status == "committed"
    assert ledger.reserve(request).intent == first.intent
    conflict = request.model_copy(update={"risk_ceiling": Decimal(251)})
    assert ledger.reserve(conflict).status == "conflict"
    assert ledger.reconcile(conflict).status == "conflict"
    expected = Exposure(Decimal(206), ZERO)
    assert ledger.balances(request.session.account) == (expected, expected)
    with closing(sqlite3.connect(path)) as db:
        for table in ("reservations", "intents", "outbox", "conflicts"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone() == (1,)
        assert db.execute("SELECT typeof(reserved), reserved FROM reservations").fetchone() == (
            "text",
            "206",
        )


@pytest.mark.parametrize(
    "table, action",
    [
        ("reservations", "INSERT"),
        ("intents", "INSERT"),
        ("outbox", "INSERT"),
        ("accounts", "UPDATE"),
        ("portfolios", "UPDATE"),
    ],
)
def test_failure_at_each_reservation_write_rolls_back(tmp_path, table, action):
    path = tmp_path / "ledger.sqlite"
    request = request_for()
    ledger = initialize(path, request)
    with closing(sqlite3.connect(path, autocommit=True)) as db:
        db.execute(
            f"CREATE TRIGGER fail BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT, 'fixture'); END"
        )
    assert ledger.reserve(request).status == "unknown"
    restarted = CandidateLedger(path, FixedClock())
    assert restarted.reconcile(request).status == "absent"
    assert restarted.balances(request.session.account) == (Exposure(ZERO, ZERO),) * 2
    with closing(sqlite3.connect(path)) as db:
        for table in ("reservations", "intents", "outbox"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)


@pytest.mark.parametrize(
    "table, action",
    [
        ("reservations", "UPDATE"),
        ("broker_events", "INSERT"),
        ("accounts", "UPDATE"),
        ("portfolios", "UPDATE"),
    ],
)
def test_failure_at_each_fill_write_rolls_back(tmp_path, table, action):
    path = tmp_path / "ledger.sqlite"
    request = request_for()
    ledger = initialize(path, request)
    assert ledger.reserve(request).status == "committed"
    with closing(sqlite3.connect(path, autocommit=True)) as db:
        db.execute(
            f"CREATE TRIGGER fail BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT, 'fixture'); END"
        )
    fill = synthetic_report(
        request, "partial_fill", fill_quantity="0.5", fill_price="1.1", cumulative_quantity="0.5"
    )
    assert ledger.apply_report(fill).status == "unknown"
    expected = Exposure(Decimal(206), ZERO)
    assert CandidateLedger(path, FixedClock()).balances(request.session.account) == (
        expected,
        expected,
    )
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM broker_events").fetchone() == (0,)
        assert db.execute("SELECT status FROM reservations").fetchone() == ("reserved",)


@pytest.mark.parametrize("phase, expected", [("before", "absent"), ("after", "replayed")])
def test_real_process_exit_commit_boundary(tmp_path, phase, expected):
    path = tmp_path / "ledger.sqlite"
    request = request_for()
    initialize(path, request)
    result = subprocess.run(
        [sys.executable, "-I", "-B", __file__, "--crash", phase, str(path)],
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 77, result.stderr
    restarted = CandidateLedger(path, FixedClock())
    assert restarted.reconcile(request).status == expected
    exposure = Exposure(Decimal(206) if phase == "after" else ZERO, ZERO)
    assert restarted.balances(request.session.account) == (exposure, exposure)


def test_ambiguous_commit_needs_reconciliation(tmp_path, monkeypatch):
    request = request_for()
    path = tmp_path / "ledger.sqlite"
    ledger = initialize(path, request)
    original = storage._commit

    def lose_confirmation(db):
        original(db)
        raise sqlite3.OperationalError("synthetic lost confirmation")

    monkeypatch.setattr(storage, "_commit", lose_confirmation)
    result = ledger.reserve(request)
    assert result.status == "unknown" and result.intent is None
    restarted = CandidateLedger(path, FixedClock())
    assert restarted.reconcile(request).status == "replayed"
    assert restarted.balances(request.session.account)[0].reserved == 206


@pytest.mark.parametrize("shared", [False, True])
def test_concurrent_connections_observe_account_and_portfolio_caps(tmp_path, shared):
    path = tmp_path / "ledger.sqlite"
    first = request_for("intent-a")
    second = request_for("intent-b", "account-b" if shared else "account-a")
    ledger = initialize(path, first, account_cap="10000" if shared else "104", shared_cap="104")
    if shared:
        assert ledger.register(portfolio(second, shared_cap="104")).status == "committed"
    start = Barrier(2)

    def submit(request):
        local = CandidateLedger(path, FixedClock())
        start.wait(timeout=5)
        return local.reserve(request)

    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(submit, [first, second]))
    assert sorted(item.status for item in result) == ["committed", "denied"]
    assert ledger.balances(first.session.account)[1] == Exposure(Decimal(104), ZERO)


def test_busy_and_invalid_schema_fail_closed(tmp_path):
    request = request_for()
    path = tmp_path / "ledger.sqlite"
    ledger = initialize(path, request, busy_ms=5)
    with closing(sqlite3.connect(path, autocommit=True)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        result = ledger.reserve(request)
        assert result.status == "busy" and result.intent is None
        lock.execute("ROLLBACK")
        lock.execute("PRAGMA user_version=2")
    assert ledger.reserve(request).status == "unknown"
    with pytest.raises(UnsupportedLedger):
        ledger.initialize()
    other = tmp_path / "foreign.sqlite"
    with closing(sqlite3.connect(other, autocommit=True)) as db:
        db.execute("CREATE TABLE foreign_data(id INT)")
    with pytest.raises(UnsupportedLedger):
        CandidateLedger(other, FixedClock()).initialize()


def test_negative_stored_exposure_cannot_fund_a_reservation(tmp_path):
    request = request_for()
    path = tmp_path / "ledger.sqlite"
    ledger = initialize(path, request, account_cap="100")
    with closing(sqlite3.connect(path, autocommit=True)) as db:
        db.execute("UPDATE accounts SET reserved = '-500'")
    assert ledger.reserve(request).status == "unknown"
    assert ledger.balances(request.session.account) is None
    assert ledger.reconcile(request).status == "absent"


def test_partial_fills_cancel_unknown_ack_and_duplicate_events(tmp_path):
    request = request_for()
    path = tmp_path / "ledger.sqlite"
    ledger = initialize(path, request)
    assert ledger.reserve(request).status == "committed"
    unknown = synthetic_report(request, "unknown")
    assert ledger.apply_report(unknown).status == "committed"
    restarted = CandidateLedger(path, FixedClock())
    assert restarted.reserve(request_for("other-intent")).reason == "unresolved_ack"
    assert restarted.balances(request.session.account)[0] == Exposure(Decimal(206), ZERO)
    fill = synthetic_report(
        request, "partial_fill", fill_quantity="0.5", fill_price="1.1", cumulative_quantity="0.5"
    )
    assert restarted.apply_report(fill).status == "committed"
    assert (
        restarted.apply_report(fill.model_copy(update={"report_id": "different-receipt"})).status
        == "replayed"
    )
    assert (
        restarted.apply_report(fill.model_copy(update={"fill_price": Decimal("1.10001")})).status
        == "conflict"
    )
    assert restarted.balances(request.session.account)[0] == Exposure(Decimal(153), Decimal(53))
    cancel = synthetic_report(request, "canceled", cumulative_quantity="0.5")
    assert (
        restarted.apply_report(cancel.model_copy(update={"cumulative_quantity": ZERO})).status
        == "denied"
    )
    assert restarted.apply_report(cancel).status == "committed"
    assert restarted.apply_report(cancel).status == "replayed"
    assert restarted.balances(request.session.account) == (Exposure(ZERO, Decimal(53)),) * 2


def test_fenced_reports_account_scoping_and_conservation(tmp_path):
    first = request_for()
    second = request_for(account_id="account-b")
    path = tmp_path / "ledger.sqlite"
    ledger = initialize(path, first)
    assert ledger.register(portfolio(second)).status == "committed"
    assert ledger.reserve(first).status == ledger.reserve(second).status == "committed"
    fill = synthetic_report(
        first, "filled", fill_quantity="2", fill_price="1.1", cumulative_quantity="2"
    )
    wrong = fill.model_copy(
        update={"session": first.session.model_copy(update={"fencing_token": 2})}
    )
    assert ledger.apply_report(wrong).reason == "scope_mismatch"
    assert ledger.apply_report(fill).status == "committed"
    assert (
        ledger.apply_report(fill.model_copy(update={"session": second.session})).status
        == "committed"
    )
    assert ledger.balances(first.session.account) == (
        Exposure(ZERO, Decimal(206)),
        Exposure(ZERO, Decimal(412)),
    )


def _crash(phase: str, path: Path) -> None:
    normal = storage._commit

    def stop(db):
        if phase == "after":
            normal(db)
        os._exit(77)

    storage._commit = stop
    CandidateLedger(path, FixedClock()).reserve(request_for())
    raise RuntimeError("Crash boundary was not reached")


def _benchmark() -> None:
    def workload(root: Path, workers: int) -> dict[str, object]:
        path = root / f"benchmark-{workers}.sqlite"
        initial = request_for()
        assert initial.rule.overall
        limit = initial.rule.overall.model_copy(update={"threshold": Decimal(1_000_000)})
        initial = with_rule(initial, limit)
        ledger = initialize(path, initial, account_cap="1000000", shared_cap="2000000", busy_ms=500)
        requests = tuple(
            initial.model_copy(update={"intent_id": f"benchmark-{i}"}) for i in range(500)
        )

        def time_one(request):
            start = perf_counter_ns()
            result = ledger.reserve(request)
            return perf_counter_ns() - start, result.status

        # Use a separate, unmeasured warm-up key.
        assert ledger.reserve(initial).status == "committed"
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(time_one, requests))
        timings = sorted(duration for duration, _ in results)
        outcomes = {status: sum(item == status for _, item in results) for _, status in results}
        quantiles = {
            f"p{q}": round(timings[ceil(len(timings) * q / 100) - 1] / 1e6, 3)
            for q in (50, 95, 99, 100)
        }
        return {
            "workers": workers,
            "requests": len(requests),
            "outcomes": outcomes,
            "ms": quantiles,
        }

    with TemporaryDirectory(prefix="trishul-risk-benchmark-") as folder:
        print(
            json.dumps(
                {
                    "platform": platform.platform(),
                    "cpu": platform.processor(),
                    "cpus": os.cpu_count(),
                    "python": platform.python_version(),
                    "sqlite": sqlite3.sqlite_version,
                    "workloads": [workload(Path(folder), workers) for workers in (1, 4)],
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--crash"]:
        _crash(sys.argv[2], Path(sys.argv[3]))
    elif sys.argv[1:] == ["--benchmark"]:
        _benchmark()
    else:
        raise SystemExit("Use --benchmark")
