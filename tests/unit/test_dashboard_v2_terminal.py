"""Presentation security and correctness over already authorized evidence."""

from datetime import UTC, datetime
from decimal import Decimal

from trishul.dashboard.models import AccountView, DrawdownView, ExecutionEventView, NotificationView
from trishul.dashboard.service import ALL_SCOPES, DashboardService, Principal
from trishul.dashboard.synthetic import SyntheticSource
from trishul.dashboard.terminal import account_total, render_dashboard

NOW = datetime(2026, 12, 18, 12, tzinfo=UTC)


def snapshot():
    return DashboardService(SyntheticSource()).view(
        Principal("review", ALL_SCOPES, frozenset({"*"})), at=NOW
    )


def test_new_terminal_escapes_attribute_and_event_injection() -> None:
    hostile = "alias' onclick='alert(1)'><img src=x onerror=alert(1)>"
    view = snapshot().model_copy(
        update={
            "accounts": (AccountView(key=hostile, provenance="synthetic_fixture"),),
            "executions": (
                ExecutionEventView(
                    event_key=hostile,
                    at=NOW,
                    account_key=hostile,
                    state=hostile,
                    instrument=hostile,
                    provenance="synthetic_fixture",
                ),
            ),
            "notifications": (
                NotificationView(
                    event_key=hostile,
                    at=NOW,
                    account_key=hostile,
                    category=hostile,
                    severity="P0",
                    state=hostile,
                    module=hostile,
                    provenance="synthetic_fixture",
                ),
            ),
        }
    )
    html = render_dashboard(view)
    assert "<img" not in html
    assert "onclick='alert" not in html
    assert "&lt;img" in html and "&#x27;" in html
    assert html.count("<script>") == 1


def test_currency_incompatibility_and_missing_pnl_never_become_totals() -> None:
    view = snapshot()
    accounts = list(view.accounts)
    accounts[1] = accounts[1].model_copy(update={"currency": "EUR"})
    mixed = view.model_copy(update={"accounts": tuple(accounts)})
    assert account_total(mixed, "balance") is None
    missing = view.model_copy(
        update={
            "accounts": (
                view.accounts[0].model_copy(update={"realized_pnl": None}),
                *view.accounts[1:],
            )
        }
    )
    assert account_total(missing, "realized_pnl") is None
    zeros = tuple(a.model_copy(update={"net_pnl": Decimal(0)}) for a in view.accounts)
    assert account_total(view.model_copy(update={"accounts": zeros}), "net_pnl") == 0


def test_scope_filter_precedes_charts_events_and_account_selector() -> None:
    view = DashboardService(SyntheticSource()).view(
        Principal(
            "limited", frozenset({"accounts", "notifications"}), frozenset({"synthetic-alpha"})
        ),
        at=NOW,
    )
    html = render_dashboard(view)
    assert "synthetic-beta" not in html
    assert "synthetic-notification-1" not in html
    assert "data-series='synthetic-alpha'" in html
    assert "Drawdown requires complete" in html
    assert "Visible account equity</div><div class='metric'>Unknown" in html


def test_modes_and_missing_history_have_explicit_evidence_labels() -> None:
    fixture = snapshot()
    html = render_dashboard(fixture)
    assert "Synthetic fixture data" in html
    assert "100%" in html
    assert "24 source observations" in html
    runtime = fixture.model_copy(
        update={
            "source_mode": "synthetic_runtime",
            "account_history": (),
            "read_freshness": "stale",
        }
    )
    page = render_dashboard(runtime)
    assert "Synthetic runtime-generated evidence" in page
    assert "Historical series unavailable" in page
    assert "Read only · stale" in page
    assert "status planned" not in page


def test_absent_notifications_and_undefined_utilization_are_not_zero() -> None:
    view = snapshot()
    account = view.accounts[0].model_copy(
        update={
            "drawdowns": (
                DrawdownView(
                    rule_key="zero-allowance", loss=Decimal(0), allowance=Decimal(0), breached=True
                ),
            )
        }
    )
    page = render_dashboard(view.model_copy(update={"accounts": (account,), "notifications": ()}))
    assert "Notifications Unknown" in page
    assert "Limit used: Unknown%" in page
    assert "class='bar breach'></div>" in page
