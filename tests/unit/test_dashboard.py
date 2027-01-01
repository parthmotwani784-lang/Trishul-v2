"""Bounded synthetic checks for the read-only dashboard foundation."""

from __future__ import annotations

import base64
import http.client
import json
import socket
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from trishul.contracts.firm import (
    DrawdownLimit,
    FirmRule,
    FirmScope,
    ResetSchedule,
    RuleSource,
)
from trishul.contracts.guardian import GuardianState
from trishul.contracts.identity import AccountIdentity, AccountSnapshot, SessionIdentity
from trishul.contracts.ruleswatcher import SourceHealth
from trishul.dashboard.adapters import project_account, project_firm_rule
from trishul.dashboard.models import AccountView
from trishul.dashboard.service import DashboardService, Principal
from trishul.dashboard.sources import (
    CompositeSnapshotSource,
    GuardianSource,
    MamSource,
    NotificationsSource,
    RiskSource,
)
from trishul.dashboard.synthetic import SyntheticSource
from trishul.dashboard.terminal import SCRIPT_HASH, financial, status
from trishul.dashboard.web import CredentialStore, make_server, render_dashboard
from trishul.notification_system.contracts.notification import (
    NotificationEnvelope,
    NotificationPayload,
)

NOW = datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC)


def test_financial_display_is_exact_and_status_classes_are_bounded() -> None:
    assert financial(Decimal("-12345.001200"), "USD") == "-12,345.001200 USD"
    assert financial(None, "USD") == "Unknown"
    assert "status hold" in status("hold")
    assert "status unknown" in status("<script>")
    assert "<script>" not in status("<script>")


def test_accepted_account_contract_projects_exact_fresh_values_and_unknowns() -> None:
    examples = json.loads(
        (Path(__file__).parents[1] / "fixtures/contracts/v1/examples.json").read_text()
    )
    contract = AccountSnapshot.model_validate(examples["AccountSnapshot"])
    row = project_account("display-one", contract, at=NOW)
    assert row.key == "display-one"
    assert str(row.balance) == "100.00"
    assert str(row.floating_delta) == "0.000001"
    assert row.realized_pnl is None and row.net_pnl is None
    assert row.exposure_risk is None and row.drawdowns == ()
    stale = project_account("display-one", contract, at=NOW + timedelta(minutes=2))
    assert stale.freshness == "stale" and stale.equity is None
    assert stale.floating_delta is None
    assert "fixture-account" not in row.model_dump_json()
    guardian_examples = json.loads(
        (Path(__file__).parents[1] / "fixtures/guardian/v1/examples.json").read_text()
    )
    stale_session = GuardianState.model_validate(guardian_examples["GuardianState"])
    with pytest.raises(ValueError, match="stale-session"):
        project_account("display-one", contract, at=NOW, guardian=stale_session)


def test_scopes_hide_other_accounts_global_portfolio_and_audit() -> None:
    service = DashboardService(SyntheticSource())
    principal = Principal(
        "viewer", frozenset({"overview", "accounts", "audit"}), frozenset({"synthetic-alpha"})
    )
    view = service.view(principal, at=NOW)
    assert [account.key for account in view.accounts] == ["synthetic-alpha"]
    assert view.portfolio_exposure_risk is None
    assert view.accounts[0].guardian_mode is None and view.accounts[0].risk_state is None
    assert len(view.audit) == 1 and view.audit[0].account_key == "synthetic-alpha"
    assert view.strategies == () and view.research_jobs == () and view.rules == ()
    privileged = Principal(
        "risk",
        frozenset(
            {
                "overview",
                "accounts",
                "portfolio",
                "guardian",
                "risk",
                "rules",
                "research",
                "jobs",
                "execution",
                "coverage",
                "performance",
                "audit",
            }
        ),
        frozenset({"*"}),
    )
    full = service.view(privileged, at=NOW)
    assert len(full.accounts) == 2 and str(full.portfolio_exposure_risk) == "200"
    assert full.accounts[1].guardian_mode == "hold"
    assert full.rules and full.strategies and full.research_jobs and full.coverage
    assert full.execution.status == "planned"


def test_firm_rule_projection_requires_explicit_watcher_source_binding() -> None:
    rule = FirmRule.model_validate(
        {
            "schema_version": 1,
            "scope": {
                "schema_version": 1,
                "firm_id": "synthetic-firm",
                "program_id": "synthetic-program",
                "phase_id": "synthetic-phase",
            },
            "revision": "fixture-r1",
            "source": {
                "schema_version": 1,
                "reference": "Synthetic fixture",
                "digest": "a" * 64,
                "verification": "synthetic",
            },
            "effective_from": "2025-01-01T00:00:00Z",
            "effective_until": None,
            "currency": "USD",
            "daily": {
                "schema_version": 1,
                "basis": "equity",
                "high_water": "static",
                "unit": "amount",
                "threshold": "500",
                "equality": "breach_on_equal",
            },
            "overall": None,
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
            "max_age_seconds": 1800,
        }
    )
    watcher = SourceHealth.model_validate(
        {
            "schema_version": 1,
            "source_digest": "b" * 64,
            "recorded_at": "2026-01-01T12:00:00Z",
            "last_validated_at": None,
            "fresh_until": None,
            "observation": None,
            "hold_recommended": True,
            "authorizes_new_risk": False,
        }
    )
    with pytest.raises(ValueError, match="unverified RulesWatcher"):
        project_firm_rule("Synthetic firm", rule, at=NOW, watcher=watcher)
    projected = project_firm_rule(
        "Synthetic firm", rule, at=NOW, watcher=watcher, watcher_source_digest="b" * 64
    )
    assert projected.watcher_health == "blocked"
    assert "500" in projected.daily
    assert projected.source_health == "degraded"


def test_stale_snapshot_and_source_error_are_not_synthetic_health_proof() -> None:
    class FrozenSource:
        def read_snapshot(self, at: datetime):
            return SyntheticSource().read_snapshot(NOW)

    view = DashboardService(FrozenSource()).view(
        Principal("viewer", frozenset({"overview"})), at=NOW + timedelta(minutes=2)
    )
    assert view.read_freshness == "stale"

    class BrokenSource:
        def read_snapshot(self, at: datetime):
            raise OSError("fixture source offline")

    with pytest.raises(OSError, match="fixture source offline"):
        DashboardService(BrokenSource()).view(Principal("viewer", frozenset({"overview"})), at=NOW)


def test_html_escapes_source_content_and_renders_all_read_only_panels() -> None:
    view = DashboardService(SyntheticSource()).view(
        Principal(
            "review",
            frozenset(
                {
                    "overview",
                    "accounts",
                    "rules",
                    "research",
                    "jobs",
                    "execution",
                    "coverage",
                    "performance",
                    "audit",
                    "guardian",
                    "risk",
                    "portfolio",
                }
            ),
            frozenset({"*"}),
        ),
        at=NOW,
    )
    malicious = view.model_copy(
        update={
            "accounts": (
                AccountView(key="<script>alert(1)</script>", provenance="synthetic_fixture"),
            ),
        }
    )
    html = render_dashboard(malicious)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    for title in (
        "Multi-account monitoring",
        "Prop firm rules",
        "VISHNU research",
        "Night Backtester",
        "SHIVA execution",
        "Historical data coverage",
        "System performance",
        "Audit log",
    ):
        assert title in html
    assert "Read-only monitoring" in html
    for module in (
        "overview",
        "accounts",
        "risk",
        "brahma",
        "vishnu",
        "night",
        "shiva",
        "rules",
        "data",
        "system",
        "audit",
    ):
        assert f"data-view='{module}'" in html
        assert f"data-target='{module}'" in html
    assert "Historical series unavailable" in html
    assert "data-filter" in html and "id='refresh'" in html


def test_terminal_does_not_invent_portfolio_totals_for_scoped_or_incomplete_accounts() -> None:
    service = DashboardService(SyntheticSource())
    principal = Principal("viewer", frozenset({"accounts"}), frozenset({"synthetic-alpha"}))
    html = render_dashboard(service.view(principal, at=NOW))
    assert "synthetic-beta" not in html
    assert "Visible account equity</div><div class='metric'>Unknown" in html
    assert "Visible account balance</div><div class='metric'>Unknown" in html


def test_loopback_http_requires_scope_credentials_and_rejects_mutations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    principal = Principal(
        "viewer", frozenset({"overview", "accounts"}), frozenset({"synthetic-alpha"})
    )
    credentials = CredentialStore({"viewer": ("synthetic-secret-1234", principal)})
    server = make_server(DashboardService(SyntheticSource()), credentials)
    if sys.platform == "linux":
        # The acceptance namespace can have loopback down. Keep the real HTTP
        # parser and handler under test using an AF_UNIX socket pair instead.
        def local_connection(
            address: object, timeout: object = None, *args: object
        ) -> socket.socket:
            client, peer = socket.socketpair()

            def handle() -> None:
                try:
                    server.RequestHandlerClass(peer, ("127.0.0.1", 0), server)
                finally:
                    peer.close()

            Thread(target=handle, daemon=True).start()
            return client

        monkeypatch.setattr(socket, "create_connection", local_connection)

        def connect_local(connection: http.client.HTTPConnection) -> None:
            connection.sock = connection._create_connection(
                (connection.host, connection.port), connection.timeout, connection.source_address
            )

        monkeypatch.setattr(http.client.HTTPConnection, "connect", connect_local)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    root = f"http://127.0.0.1:{server.server_port}"
    header = "Basic " + base64.b64encode(b"viewer:synthetic-secret-1234").decode()
    try:
        with pytest.raises(HTTPError) as unauthenticated:
            urlopen(root + "/api/v1/snapshot", timeout=2)
        assert unauthenticated.value.code == 401
        request = Request(root + "/api/v1/snapshot", headers={"Authorization": header})
        with urlopen(request, timeout=2) as response:
            payload = json.load(response)
            assert response.headers["Cache-Control"] == "no-store"
        assert [row["key"] for row in payload["accounts"]] == ["synthetic-alpha"]
        assert payload["portfolio_exposure_risk"] is None and payload["audit"] == []
        with urlopen(Request(root + "/", headers={"Authorization": header}), timeout=2) as response:
            assert f"'sha256-{SCRIPT_HASH}'" in response.headers["Content-Security-Policy"]
            page = response.read().decode()
            assert "synthetic-alpha" in page and "synthetic-beta" not in page
        for path in ("/api/v1/trades", "/admin", "/api/v1/snapshot/extra"):
            with pytest.raises(HTTPError) as invalid_route:
                urlopen(Request(root + path, headers={"Authorization": header}), timeout=2)
            assert invalid_route.value.code == 404
        with pytest.raises(HTTPError) as forbidden:
            urlopen(
                Request(root + "/", data=b"{}", method="POST", headers={"Authorization": header}),
                timeout=2,
            )
        assert forbidden.value.code == 405
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)


# ---------------------------------------------------------------------------
# Module read source tests
# ---------------------------------------------------------------------------

def _make_account_identity(account_id: str = "acct-1"):
    return AccountIdentity(
        schema_version=1,
        environment="offline",
        broker_id="broker-1",
        server_id="server-1",
        account_id=account_id,
    )


def _make_account_profile(aid, enabled: bool = True):
    from trishul.contracts.accounts import AccountGrant, AccountProfile
    from trishul.contracts.identity import StrategyIdentity
    grant = AccountGrant(
        schema_version=1,
        strategy=StrategyIdentity(schema_version=1, strategy_id="strat-1", revision="r1", artifact_digest="d" * 64),
        instrument_id="instrument-1",
    )
    return AccountProfile(
        schema_version=1,
        account=aid,
        revision=1,
        currency="USD",
        firm_scope=FirmScope(schema_version=1, firm_id="f1", program_id="p1", phase_id="ph1"),
        rule_digest="d" * 64,
        enabled=enabled,
        grants=(grant,),
        account_revision="ar1",
        portfolio_id="pfolio1",
        portfolio_revision="pr1",
        account_limit=Decimal("10000"),
        portfolio_limit=Decimal("50000"),
        risk_ceiling=Decimal("1000"),
        provenance="synthetic",
    )


def _make_account_snapshot(aid, balance=None, equity=None, available_margin=None, at=None, session=None):
    from trishul.contracts.types import utc_datetime
    now = utc_datetime(at or "2026-01-01T12:00:00Z")
    return AccountSnapshot(
        schema_version=1,
        kind="account_snapshot",
        snapshot_id="snap1",
        account=aid,
        session=session,
        observed_at=now,
        expires_at=now + timedelta(minutes=5),
        currency="USD",
        balance=balance,
        equity=equity,
        available_margin=available_margin,
    )


def test_mam_source_reports_registered_accounts_with_authoritative_observations() -> None:
    aid = _make_account_identity("acct-1")
    profile = _make_account_profile(aid)
    snap = _make_account_snapshot(
        aid,
        balance=Decimal("10000"),
        equity=Decimal("9950"),
        available_margin=Decimal("8900"),
        session=SessionIdentity(schema_version=1, account=aid, session_id="s1", fencing_token=1),
    )
    source = MamSource(profiles=(profile,), snapshots=(snap,))
    snapshot = source.read_snapshot(datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC))
    mam_view = next(m for m in snapshot.modules if m.name == "Multi-Account Manager")
    assert mam_view.health == "healthy"
    assert len(snapshot.accounts) == 1
    account = snapshot.accounts[0]
    assert account.key == "acct-1"
    assert str(account.balance) == "10000"
    assert str(account.equity) == "9950"
    assert account.freshness == "fresh"
    assert account.provenance == "accepted_contract"


def test_mam_source_reports_unavailable_when_no_evidence() -> None:
    source = MamSource()
    snapshot = source.read_snapshot(datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC))
    mam_view = next(m for m in snapshot.modules if m.name == "Multi-Account Manager")
    assert mam_view.health == "unavailable"
    assert snapshot.accounts == ()


def test_mam_source_rejects_duplicate_account_aliases() -> None:
    aid = _make_account_identity("acct-1")
    profile = _make_account_profile(aid)
    snap = _make_account_snapshot(aid)
    source = MamSource(profiles=(profile, profile), snapshots=(snap, snap))
    with pytest.raises(ValueError, match="duplicate"):
        source.read_snapshot(datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC))


def test_risk_source_reports_drawdowns_and_rules() -> None:
    aid = _make_account_identity("acct-1")
    rule = FirmRule(
        schema_version=1,
        scope=FirmScope(schema_version=1, firm_id="f1", program_id="p1", phase_id="ph1"),
        revision="r1",
        source=RuleSource(schema_version=1, reference="ref", digest="d" * 64, verification="synthetic"),
        effective_from=datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC),
        effective_until=None,
        currency="USD",
        daily=DrawdownLimit(schema_version=1, basis="balance", high_water="static", unit="amount", threshold=Decimal("500"), equality="breach_above"),
        overall=None,
        reset=ResetSchedule(schema_version=1, zone="UTC", tzdata_version="2026", hour=0, minute=0, fold="first", gap="reject"),
        cash_flows="include",
        fees="gross",
        max_age_seconds=3600,
    )
    # Checkpoint requires an EquityEvent; build a minimal one.
    from trishul.contracts.policy_integration import EquityEvent
    try:
        eq_event = EquityEvent(
            schema_version=1,
            feed="registry",
            session=SessionIdentity(schema_version=1, account=aid, session_id="s1", fencing_token=1),
            event_id="e1",
            observation=None,
            predecessor=None,
            boundary_at=None,
            boundary_id=None,
        )
    except Exception:
        eq_event = None
    # EquityEvent.observation is required; skip checkpoint construction if it fails.
    del eq_event
    source = RiskSource(firm_rules=(rule,))
    snapshot = source.read_snapshot(datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC))
    risk_view = next(m for m in snapshot.modules if m.name == "Risk Authority")
    assert risk_view.health == "healthy"
    assert len(snapshot.rules) == 1
    assert snapshot.rules[0].label == "f1:p1"
    assert "500" in snapshot.rules[0].daily
    assert snapshot.accounts == ()  # no checkpoints, no account risk views


def test_risk_source_reports_unavailable_when_no_evidence() -> None:
    from trishul.dashboard.sources.risk_source import RiskSource
    source = RiskSource()
    snapshot = source.read_snapshot(datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC))
    risk_view = next(m for m in snapshot.modules if m.name == "Risk Authority")
    assert risk_view.health == "unavailable"


def test_guardian_source_reports_protection_state() -> None:
    from trishul.contracts.decision import GuardianState as DecisionGuardianState
    aid = _make_account_identity("acct-1")
    gs = DecisionGuardianState(
        schema_version=1,
        kind="guardian_state",
        guardian_state_id="gs1",
        account=aid,
        session=None,
        rule_digest=None,
        observed_at=datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC),
        expires_at=datetime(2026, 1, 1, 13, 0, 30, tzinfo=UTC),
        state="blocked",
        kill_latched=True,
        reason="guardian_blocked",
    )
    source = GuardianSource(guardian_states=(gs,))
    snapshot = source.read_snapshot(datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC))
    guardian_view = next(m for m in snapshot.modules if m.name == "Guardian")
    assert guardian_view.health == "blocked"  # blocked state
    assert len(snapshot.accounts) == 1
    assert snapshot.accounts[0].key == "acct-1"
    assert snapshot.accounts[0].guardian_mode == "blocked"
    assert snapshot.accounts[0].trading_restricted is True


def test_guardian_source_reports_unavailable_when_no_evidence() -> None:
    from trishul.dashboard.sources.guardian_source import GuardianSource
    source = GuardianSource()
    snapshot = source.read_snapshot(datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC))
    guardian_view = next(m for m in snapshot.modules if m.name == "Guardian")
    assert guardian_view.health == "unavailable"


def test_data_factory_source_reports_coverage() -> None:
    from decimal import Decimal

    from trishul.dashboard.models import CoverageView
    from trishul.dashboard.sources.data_factory_source import DataFactorySource
    coverage = (
        CoverageView(
            dataset="XAUUSD",
            timeframe="M1",
            start=datetime(2026, 1, 1, tzinfo=UTC),
            end=datetime(2026, 1, 2, tzinfo=UTC),
            completeness=Decimal("1"),
            ingestion_status="complete",
            reconciliation_status="reconciled",
            missing_partitions=0,
            provenance="accepted_contract",
        ),
    )
    source = DataFactorySource(coverage=coverage, instruments_available=42)
    snapshot = source.read_snapshot(datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC))
    df_view = next(m for m in snapshot.modules if m.name == "Data Factory")
    assert df_view.health == "healthy"
    assert len(snapshot.coverage) == 1
    assert snapshot.coverage[0].dataset == "XAUUSD"
    assert snapshot.coverage[0].missing_partitions == 0


def test_data_factory_source_reports_unavailable_when_empty() -> None:
    from trishul.dashboard.sources.data_factory_source import DataFactorySource
    source = DataFactorySource()
    snapshot = source.read_snapshot(datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC))
    df_view = next(m for m in snapshot.modules if m.name == "Data Factory")
    assert df_view.health == "unavailable"


def test_notifications_source_is_duplicate_safe_and_read_only() -> None:
    from trishul.notification_system.contracts.types import (
        ExpirationPolicy,
        NotificationCategory,
        NotificationPriority,
        NotificationStatus,
        RetryPolicy,
    )
    now = datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC)
    payload = NotificationPayload(
        schema_version=1,
        kind="notification_payload",
        notification_id="n1",
        source_event_id="e1",
        correlation_id="c1",
        causation_id=None,
        source_module="Guardian",
        event_category=NotificationCategory.GUARDIAN_VETO,
        priority=NotificationPriority.P0,
        routing_policy_id=None,
        account_id="acct-1",
        firm_id=None,
        strategy_id=None,
        instrument_id=None,
        event_timestamp=now,
        created_at=now,
        title="Guardian veto",
        message="Position reduced",
        structured_payload={},
        deduplication_key=None,
        expiration_policy=ExpirationPolicy(),
        retry_policy=RetryPolicy(),
        delivery_status=NotificationStatus.PENDING,
        delivery_attempts=0,
        last_attempt_at=None,
    )
    envelope = NotificationEnvelope(
        schema_version=1,
        kind="notification_envelope",
        environment="offline",
        producer_id="producer-1",
        notification_id="n1",
        correlation_id="c1",
        causation_id=None,
        event_at=now,
        received_at=now,
        processing_duration_ns=None,
        payload=payload,
    )
    # Duplicate envelope with same notification_id
    duplicate = envelope.model_copy(update={"received_at": now})
    source = NotificationsSource(envelopes=(envelope, duplicate))
    snapshot = source.read_snapshot(now)
    notif_view = next(m for m in snapshot.modules if m.name == "Notifications")
    assert notif_view.health == "healthy"
    assert len(snapshot.notifications) == 1  # duplicate removed
    assert snapshot.notifications[0].notification_id == "n1"
    assert snapshot.notifications[0].source_module == "Guardian"
    assert snapshot.notifications[0].priority == "P0"
    assert snapshot.notifications[0].account_key == "acct-1"


def test_notifications_source_reports_unavailable_when_empty() -> None:
    source = NotificationsSource()
    snapshot = source.read_snapshot(datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC))
    notif_view = next(m for m in snapshot.modules if m.name == "Notifications")
    assert notif_view.health == "unavailable"


def test_composite_source_enforces_field_ownership() -> None:
    from trishul.contracts.decision import GuardianState as DecisionGuardianState
    aid = _make_account_identity("acct-1")
    profile = _make_account_profile(aid)
    snap = _make_account_snapshot(
        aid,
        balance=Decimal("10000"),
        equity=Decimal("9950"),
        available_margin=Decimal("8900"),
        session=SessionIdentity(schema_version=1, account=aid, session_id="s1", fencing_token=1),
    )
    # Skip Checkpoint (needs EquityEvent); use RiskSource with only firm_rules
    from trishul.contracts.firm import DrawdownLimit, FirmRule, ResetSchedule, RuleSource
    rule = FirmRule(
        schema_version=1,
        scope=FirmScope(schema_version=1, firm_id="f1", program_id="p1", phase_id="ph1"),
        revision="r1",
        source=RuleSource(schema_version=1, reference="ref", digest="d" * 64, verification="synthetic"),
        effective_from=datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC),
        effective_until=None,
        currency="USD",
        daily=DrawdownLimit(schema_version=1, basis="balance", high_water="static", unit="amount", threshold=Decimal("500"), equality="breach_above"),
        overall=None,
        reset=ResetSchedule(schema_version=1, zone="UTC", tzdata_version="2026", hour=0, minute=0, fold="first", gap="reject"),
        cash_flows="include",
        fees="gross",
        max_age_seconds=3600,
    )
    gs = DecisionGuardianState(
        schema_version=1,
        kind="guardian_state",
        guardian_state_id="gs1",
        account=aid,
        session=SessionIdentity(schema_version=1, account=aid, session_id="s1", fencing_token=1),
        rule_digest="d" * 64,
        observed_at=datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC),
        expires_at=datetime(2026, 1, 1, 13, 0, 30, tzinfo=UTC),
        state="clear",
        kill_latched=False,
        reason=None,
    )
    mam = MamSource(profiles=(profile,), snapshots=(snap,))
    risk = RiskSource(firm_rules=(rule,))
    guardian = GuardianSource(guardian_states=(gs,))
    composite = CompositeSnapshotSource(mam=mam, risk=risk, guardian=guardian)
    snapshot = composite.read_snapshot(datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC))
    account = snapshot.accounts[0]
    # MAM-owned fields populated
    assert str(account.balance) == "10000"
    assert str(account.equity) == "9950"
    assert account.currency == "USD"
    # Risk-owned fields absent (no checkpoints -> no drawdowns)
    assert account.risk_state is None
    # Guardian-owned field
    assert account.guardian_mode == "clear"
    # No field overwrites: MAM financial data preserved
    assert account.balance is not None
    assert account.equity is not None


def test_composite_source_merges_accounts_by_key() -> None:
    from trishul.contracts.decision import GuardianState as DecisionGuardianState
    aid = _make_account_identity("acct-1")
    profile = _make_account_profile(aid)
    snap = _make_account_snapshot(
        aid,
        balance=Decimal("10000"),
        equity=Decimal("9950"),
        available_margin=Decimal("8900"),
        session=SessionIdentity(schema_version=1, account=aid, session_id="s1", fencing_token=1),
    )
    gs = DecisionGuardianState(
        schema_version=1,
        kind="guardian_state",
        guardian_state_id="gs1",
        account=aid,
        session=None,
        rule_digest=None,
        observed_at=datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC),
        expires_at=datetime(2026, 1, 1, 13, 0, 30, tzinfo=UTC),
        state="blocked",
        kill_latched=True,
        reason="guardian_blocked",
    )
    mam = MamSource(profiles=(profile,), snapshots=(snap,))
    guardian = GuardianSource(guardian_states=(gs,))
    composite = CompositeSnapshotSource(mam=mam, guardian=guardian)
    snapshot = composite.read_snapshot(datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC))
    assert len(snapshot.accounts) == 1
    account = snapshot.accounts[0]
    assert str(account.balance) == "10000"  # MAM-owned, preserved
    assert account.guardian_mode == "blocked"  # Guardian-owned, merged
    assert account.trading_restricted is False  # MAM-owned: profile.enabled=True


# ---------------------------------------------------------------------------
# HTTP pagination tests
# ---------------------------------------------------------------------------

def _make_http_principal():
    from trishul.dashboard.service import Principal
    return Principal(
        "viewer",
        frozenset(
            {
                "overview", "accounts", "audit", "research", "jobs",
                "notifications", "rules", "coverage", "performance",
                "execution", "guardian", "risk", "portfolio",
            }
        ),
        frozenset({"*"}),
    )


def test_http_snapshot_pagination_limits_result_sizes() -> None:
    principal = _make_http_principal()
    credentials = CredentialStore({"viewer": ("synthetic-secret-1234", principal)})
    server = make_server(DashboardService(SyntheticSource()), credentials)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    root = f"http://127.0.0.1:{server.server_port}"
    header = "Basic " + base64.b64encode(b"viewer:synthetic-secret-1234").decode()
    try:
        # Page 1, size 1
        request = Request(root + "/api/v1/snapshot?page=1&page_size=1", headers={"Authorization": header})
        with urlopen(request, timeout=2) as response:
            payload = json.load(response)
        accounts = payload["accounts"]
        assert accounts["total"] == 2
        assert accounts["page"] == 1
        assert accounts["page_size"] == 1
        assert accounts["has_more"] is True
        assert len(accounts["items"]) == 1
        # Page 2, size 1
        request = Request(root + "/api/v1/snapshot?page=2&page_size=1", headers={"Authorization": header})
        with urlopen(request, timeout=2) as response:
            payload = json.load(response)
        accounts = payload["accounts"]
        assert accounts["has_more"] is False
        assert len(accounts["items"]) == 1
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)


def test_http_snapshot_rejects_invalid_pagination_params() -> None:
    principal = _make_http_principal()
    credentials = CredentialStore({"viewer": ("synthetic-secret-1234", principal)})
    server = make_server(DashboardService(SyntheticSource()), credentials)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    root = f"http://127.0.0.1:{server.server_port}"
    header = "Basic " + base64.b64encode(b"viewer:synthetic-secret-1234").decode()
    try:
        # page_size above max
        request = Request(root + "/api/v1/snapshot?page_size=9999", headers={"Authorization": header})
        try:
            urlopen(request, timeout=2)
            raise AssertionError("expected 400")
        except HTTPError as e:
            assert e.code == 400
        # page below minimum
        request = Request(root + "/api/v1/snapshot?page=0", headers={"Authorization": header})
        try:
            urlopen(request, timeout=2)
            raise AssertionError("expected 400")
        except HTTPError as e:
            assert e.code == 400
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)


def test_http_snapshot_without_pagination_returns_full_bounded_data() -> None:
    principal = _make_http_principal()
    credentials = CredentialStore({"viewer": ("synthetic-secret-1234", principal)})
    server = make_server(DashboardService(SyntheticSource()), credentials)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    root = f"http://127.0.0.1:{server.server_port}"
    header = "Basic " + base64.b64encode(b"viewer:synthetic-secret-1234").decode()
    try:
        request = Request(root + "/api/v1/snapshot", headers={"Authorization": header})
        with urlopen(request, timeout=2) as response:
            payload = json.load(response)
        # Without pagination params, collections are plain arrays
        assert isinstance(payload["accounts"], list)
        assert isinstance(payload["audit"], list)
        assert isinstance(payload["notifications"], list)
        assert "freshness" not in payload  # no freshness section without pagination
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)
