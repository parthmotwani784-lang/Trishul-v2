"""Dashboard-local scope, bounds and recipient-safe evidence projections."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from trishul.a24.lifecycle import Authorization, Receipt
from trishul.dashboard.models import AuditView, CoverageView, ExecutionEventView, HistoryPoint
from trishul.dashboard.service import ALL_SCOPES, DashboardService, Principal
from trishul.dashboard.synthetic import SyntheticSource
from trishul.offline.observer import Evidence, FixtureObserver

NOW = datetime(2026, 1, 1, 12, tzinfo=UTC)


@pytest.mark.parametrize(
    "field, ceiling",
    (
        ("modules", 64),
        ("accounts", 1000),
        ("rules", 500),
        ("strategies", 500),
        ("research_jobs", 100),
        ("coverage", 500),
        ("audit", 1000),
    ),
)
def test_snapshot_rejects_oversized_collections_without_truncation(field, ceiling):
    snapshot = SyntheticSource().read_snapshot(NOW)
    item = getattr(snapshot, field)[0]
    # Exact-capacity valid account aliases remain distinct.
    rows = tuple(
        item.model_copy(update={"key": f"display-{index}"}) if field == "accounts" else item
        for index in range(ceiling)
    )
    within = type(snapshot).model_validate({**snapshot.model_dump(), field: rows})
    assert len(getattr(within, field)) == ceiling
    with pytest.raises(ValidationError) as rejected:
        type(snapshot).model_validate({**snapshot.model_dump(), field: (*rows, item)})
    assert any(
        error["type"] == "too_long" and error["loc"] == (field,)
        for error in rejected.value.errors()
    )
    source = SimpleNamespace(
        read_snapshot=lambda at: snapshot.model_copy(update={field: (*rows, item)})
    )
    with pytest.raises(ValidationError):
        DashboardService(source).view(Principal("review", ALL_SCOPES, frozenset({"*"})), at=NOW)


def test_runtime_execution_projection_uses_receipt_fields_without_native_identity(
    monkeypatch, mock_clock
):
    session = SimpleNamespace(account="private-account")
    intent = SimpleNamespace(
        instrument_id="XAUUSD",
        strategy=SimpleNamespace(revision="reviewed-r1"),
        side="buy",
    )
    report = SimpleNamespace(
        session=session,
        received_at=NOW,
        status="filled",
        fill_quantity=Decimal("2"),
        fill_price=Decimal("2500"),
    )
    auth = Authorization(1, "display-one", NOW, NOW, intent, None)
    receipt = Receipt(1, auth, SimpleNamespace(report=report, evidence_digest="a" * 64))
    monkeypatch.setattr(
        "trishul.offline.observer.history", lambda ledger, accounts: (auth, receipt)
    )
    ledger = SimpleNamespace(guardian_state=lambda session: None, balances=lambda account: None)
    observer = FixtureObserver(
        ledger, {"display-one": "private-account"}, mock_clock, notifications=None
    )
    evidence = observer._read()
    assert len(evidence.executions) == 1
    event = evidence.executions[0]
    assert event.account_key == "display-one" and event.instrument == "XAUUSD"
    assert event.strategy_revision == "reviewed-r1" and event.protective is False
    assert event.quantity == Decimal("2") and event.fill_price == Decimal("2500")
    assert "private-account" not in event.model_dump_json()


def test_history_notifications_and_execution_never_expand_account_scope():
    snapshot = SyntheticSource().read_snapshot(NOW)
    snapshot = snapshot.model_copy(
        update={
            "executions": tuple(
                ExecutionEventView(
                    event_key=alias,
                    at=NOW,
                    account_key=alias,
                    state="filled",
                    provenance="synthetic_fixture",
                )
                for alias in ("synthetic-alpha", "synthetic-beta")
            ),
        }
    )
    source = SimpleNamespace(read_snapshot=lambda at: snapshot)
    view = DashboardService(source).view(
        Principal("one-account", ALL_SCOPES, frozenset({"synthetic-alpha"})),
        at=NOW,
    )
    assert len(view.account_history) == 24
    assert {point.account_key for point in view.account_history} == {"synthetic-alpha"}
    assert len(view.executions) == 1
    assert view.notifications == ()  # The fixture notification belongs to beta.
    assert "synthetic-beta" not in view.model_dump_json()
    assert view.portfolio_exposure_risk is None


def test_separate_scopes_hide_history_drawdowns_execution_and_notifications():
    view = DashboardService(SyntheticSource()).view(
        Principal("accounts", frozenset({"accounts"}), frozenset({"*"})),
        at=NOW,
    )
    assert view.account_history and all(point.drawdown is None for point in view.account_history)
    assert all(account.drawdowns == () for account in view.accounts)
    assert all(account.exposure_currency is None for account in view.accounts)
    assert view.executions == () and view.notifications == ()
    no_accounts = DashboardService(SyntheticSource()).view(
        Principal("overview", frozenset({"overview"}), frozenset({"*"})),
        at=NOW,
    )
    assert no_accounts.account_history == ()


def test_normalized_completeness_zero_unknown_and_bounds():
    for value in (Decimal("0"), Decimal("1"), None):
        row = CoverageView(
            dataset="fixture", timeframe="M1", completeness=value, provenance="synthetic_fixture"
        )
        assert row.completeness == value
    with pytest.raises(ValidationError):
        CoverageView(
            dataset="fixture",
            timeframe="M1",
            completeness=Decimal("100"),
            provenance="synthetic_fixture",
        )
    snapshot = SyntheticSource().read_snapshot(NOW)
    with pytest.raises(ValidationError, match="future account history"):
        type(snapshot).model_validate(
            {
                **snapshot.model_dump(),
                "account_history": [
                    snapshot.account_history[0].model_copy(
                        update={"at": NOW + timedelta(seconds=1)}
                    )
                ],
            }
        )
    with pytest.raises(ValidationError):
        type(snapshot).model_validate(
            {
                **snapshot.model_dump(),
                "account_history": snapshot.account_history * 11,
            }
        )


def test_history_rejects_nonfinite_values_unordered_points_and_currency_changes():
    for value in (Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")):
        with pytest.raises(ValidationError):
            HistoryPoint(
                account_key="display",
                at=NOW,
                currency="USD",
                equity=value,
                provenance="synthetic_fixture",
            )
    snapshot = SyntheticSource().read_snapshot(NOW)
    first, second = snapshot.account_history[:2]
    for points in (
        (second, first),
        (first, first),
        (first, second.model_copy(update={"currency": "EUR"})),
    ):
        with pytest.raises(ValidationError, match="history must be ordered"):
            type(snapshot).model_validate({**snapshot.model_dump(), "account_history": points})


@pytest.mark.asyncio
async def test_runtime_notifications_use_durable_safe_evidence(tmp_path, mock_clock, monkeypatch):
    audit = AuditView(
        event_key="safe-event",
        at=NOW,
        category="execution",
        outcome="filled",
        account_key="display-one",
        provenance="synthetic_fixture",
    )
    observer = FixtureObserver(
        SimpleNamespace(),
        {"display-one": SimpleNamespace()},
        mock_clock,
        notifications=tmp_path / "notifications.sqlite",
    )
    evidence = Evidence(NOW, (audit,), ())
    monkeypatch.setattr(observer, "_read_if_changed", lambda: evidence)
    try:
        # No recipient configuration is required for read-only evidence projection.
        await observer._publish_page(evidence)
        views = await observer._notification_views(evidence)
        assert len(views) == 1
        row = views[0]
        assert row.account_key == "display-one" and row.category == "execution_reconciled"
        assert row.severity == "P2" and row.state == "pending"
        assert row.attempt_count == 0
        assert set(row.model_dump()) == {
            "event_key",
            "at",
            "account_key",
            "category",
            "severity",
            "state",
            "module",
            "attempt_count",
            "next_retry_at",
            "provenance",
        }
        payload = row.model_dump_json()
        assert "recipient" not in payload and "address" not in payload
        snapshot = await observer.refresh()
        assert snapshot.source_mode == "synthetic_runtime"
        assert snapshot.evidence_as_of == NOW
        assert snapshot.account_history == ()
        assert snapshot.notifications == views
    finally:
        await observer.stop()


@pytest.mark.asyncio
async def test_notification_projection_failure_is_visible_separately_from_delivery_health(
    monkeypatch,
    mock_clock,
):
    observer = FixtureObserver(SimpleNamespace(), {}, mock_clock, notifications=None)
    monkeypatch.setattr(observer, "_read_if_changed", lambda: Evidence(NOW, (), ()))

    async def healthy_delivery():
        return "healthy"

    async def failed_projection(evidence):
        raise OSError("synthetic read failure")

    monkeypatch.setattr(observer, "notification_health", healthy_delivery)
    monkeypatch.setattr(observer, "_notification_views", failed_projection)
    snapshot = await observer.refresh()
    module = next(item for item in snapshot.modules if item.name == "Notifications")
    assert module.health == "degraded"
    assert module.detail == "Dashboard notification evidence projection unavailable"
    assert snapshot.notifications == ()
