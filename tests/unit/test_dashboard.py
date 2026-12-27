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

from trishul.contracts.firm import FirmRule
from trishul.contracts.guardian import GuardianState
from trishul.contracts.identity import AccountSnapshot
from trishul.contracts.ruleswatcher import SourceHealth
from trishul.dashboard.adapters import project_account, project_firm_rule
from trishul.dashboard.models import AccountView
from trishul.dashboard.service import DashboardService, Principal
from trishul.dashboard.synthetic import SyntheticSource
from trishul.dashboard.terminal import SCRIPT_HASH, financial, status
from trishul.dashboard.web import CredentialStore, make_server, render_dashboard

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


def test_embedded_terminal_marks_stale_account_values_and_leaves_exposure_unknown() -> None:
    service = DashboardService(SyntheticSource())
    principal = Principal("viewer", frozenset({"accounts", "risk"}), frozenset({"synthetic-alpha"}))
    snapshot = service.view(principal, at=NOW).model_copy(update={"read_freshness": "stale"})
    html = render_dashboard(snapshot, embedded=True)
    assert "Stale snapshot. Displayed values are last observed." in html
    assert "Account equity</div><div class='metric'>9,975.25 USD" in html
    assert "Account net P&amp;L</div><div class='metric'>10.25 USD" in html
    assert "Portfolio risk exposure</div><div class='metric'>Unknown" in html
    assert "synthetic-beta" not in html
    assert "Historical series unavailable" in html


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
        for path in ("/?ignored=1", "/api/v1/snapshot?ignored=1", "/api/v1/snapshot/extra"):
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
