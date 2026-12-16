"""Loopback-only read-only HTTP viewer using the Python standard library."""

from __future__ import annotations

import base64
import binascii
import hmac
import json
from datetime import UTC, datetime
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

from .models import DashboardSnapshot
from .service import DashboardService, Principal


class CredentialStore:
    """In-memory scoped credentials supplied outside source control."""

    def __init__(self, entries: dict[str, tuple[str, Principal]]):
        if not entries or any(
            not username or len(token) < 16 or principal.name != username
            for username, (token, principal) in entries.items()
        ):
            raise ValueError("external scoped dashboard credentials required")
        self._entries = dict(entries)

    def authenticate(self, header: str | None) -> Principal | None:
        if not header or not header.startswith("Basic "):
            return None
        try:
            raw = base64.b64decode(header[6:], validate=True).decode("utf-8")
            username, token = raw.split(":", 1)
        except ValueError, UnicodeDecodeError, binascii.Error:
            return None
        entry = self._entries.get(username)
        return entry[1] if entry and hmac.compare_digest(token, entry[0]) else None


def _value(value: object) -> str:
    return "Unknown" if value is None else escape(str(value))


def _table(headers: tuple[str, ...], rows: tuple[tuple[object, ...], ...]) -> str:
    head = "".join(f"<th>{escape(item)}</th>" for item in headers)
    body = (
        "".join(
            "<tr>" + "".join(f"<td>{_value(cell)}</td>" for cell in row) + "</tr>" for row in rows
        )
        or f"<tr><td colspan='{len(headers)}'>No authorized data</td></tr>"
    )
    return f"<div class='table-wrap'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def render_dashboard(snapshot: DashboardSnapshot) -> str:
    """Escape all adapter-supplied text; show unknown values explicitly."""
    modules = _table(
        ("Module", "Health", "Detail", "Source"),
        tuple((m.name, m.health, m.detail, m.provenance) for m in snapshot.modules),
    )
    accounts = _table(
        (
            "Account alias",
            "Balance",
            "Equity",
            "Realized P&L",
            "Net P&L",
            "Floating delta",
            "Margin",
            "Risk exposure",
            "Drawdown",
            "Guardian",
            "Risk",
            "Freshness",
        ),
        tuple(
            (
                a.key,
                a.balance,
                a.equity,
                a.realized_pnl,
                a.net_pnl,
                a.floating_delta,
                a.available_margin,
                a.exposure_risk,
                "; ".join(f"{d.rule_key}: {d.loss}/{d.allowance}" for d in a.drawdowns) or None,
                a.guardian_mode,
                a.risk_state,
                a.freshness,
            )
            for a in snapshot.accounts
        ),
    )
    rules = _table(
        ("Firm", "Revision", "Daily", "Overall", "Reset", "Watcher", "Source"),
        tuple(
            (r.label, r.revision, r.daily, r.overall, r.reset, r.watcher_health, r.source_health)
            for r in snapshot.rules
        ),
    )
    strategies = _table(
        ("Strategy", "Revision", "Research", "Review", "Evidence"),
        tuple(
            (s.key, s.revision, s.research_status, s.approval_status, s.evidence_digest)
            for s in snapshot.strategies
        ),
    )
    jobs = _table(
        ("Job", "Status", "Completed", "Total", "Morning report", "Source"),
        tuple(
            (j.key, j.status, j.completed, j.total, j.morning_report_digest, j.provenance)
            for j in snapshot.research_jobs
        ),
    )
    coverage = _table(
        ("Dataset", "Timeframe", "Start", "End", "Completeness", "Source"),
        tuple(
            (c.dataset, c.timeframe, c.start, c.end, c.completeness, c.provenance)
            for c in snapshot.coverage
        ),
    )
    audit = _table(
        ("Event", "Time", "Category", "Outcome", "Account alias", "Correlation"),
        tuple(
            (a.event_key, a.at, a.category, a.outcome, a.account_key, a.correlation)
            for a in snapshot.audit
        ),
    )
    execution = _table(
        ("Status", "Submission latency ms", "First-last skew ms", "ACK"),
        (
            (
                snapshot.execution.status,
                snapshot.execution.submission_latency_ms,
                snapshot.execution.first_last_skew_ms,
                snapshot.execution.acknowledgement_state,
            ),
        ),
    )
    perf = snapshot.performance
    performance = _table(
        ("CPU %", "RAM bytes", "Disk bytes", "p95 ms", "As of"),
        ((perf.cpu_percent, perf.ram_bytes, perf.disk_bytes, perf.p95_ms, perf.as_of),),
    )
    status = escape(snapshot.read_freshness)
    sections = (
        ("overview", "System overview and module health", modules),
        ("accounts", "Multi-account monitoring", accounts),
        ("rules", "Prop firm rules and RulesWatcher", rules),
        ("research", "VISHNU research and review queue", strategies),
        ("jobs", "Night Backtester and morning reports", jobs),
        ("execution", "SHIVA execution monitoring", execution),
        ("coverage", "Historical data coverage", coverage),
        ("performance", "System performance", performance),
        ("audit", "Audit log", audit),
    )
    nav = "".join(f"<a href='#{key}'>{escape(title)}</a>" for key, title, _ in sections)
    panels = "".join(
        f"<section id='{key}'><h2>{escape(title)}</h2>{content}</section>"
        for key, title, content in sections
    )
    css = """
    :root{color-scheme:dark;font-family:system-ui,sans-serif;background:#0b1220;color:#e6eef7}
    body{margin:0;line-height:1.5}header{padding:2rem max(2rem,5vw);background:#111d30;border-bottom:1px solid #30445d}
    h1{margin:.2rem 0;font-size:2rem}h2{margin-top:0;font-size:1.2rem}p{color:#b7c7d9}
    nav{display:flex;gap:.8rem;overflow:auto;padding:1rem max(2rem,5vw);background:#0d1727;position:sticky;top:0}
    nav a{white-space:nowrap;color:#8dd8f8;text-decoration:none}main{padding:1.5rem max(2rem,5vw)}
    section{background:#132238;border:1px solid #29415b;border-radius:12px;padding:1.2rem;margin-bottom:1.2rem}
    .table-wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:.9rem}
    th,td{text-align:left;border-bottom:1px solid #2d435a;padding:.6rem;white-space:nowrap}th{color:#9bd9ef}
    .badge{display:inline-block;padding:.3rem .7rem;border-radius:999px;background:#334155;color:#e2e8f0}
    .note{font-size:.9rem}a{color:#8dd8f8}
    """
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>TRISHUL V2 · Control Plane</title><style>" + css + "</style></head><body>"
        "<header><p>TRISHUL V2 / OFFLINE FOUNDATION</p><h1>Control Plane</h1>"
        f"<span class='badge'>Snapshot {status}</span> "
        f"<span class='badge'>Portfolio exposure: {_value(snapshot.portfolio_exposure_risk)}</span>"
        "<p class='note'>Read-only monitoring. Synthetic values are labeled; unknown values are not zero.</p>"
        "<a href='/'>Refresh view</a></header><nav>"
        + nav
        + "</nav><main>"
        + panels
        + "</main></body></html>"
    )


def make_server(
    service: DashboardService,
    credentials: CredentialStore,
    *,
    port: int = 0,
) -> HTTPServer:
    """Bind only to loopback. No mutation route or trading-system dependency."""
    if not 0 <= port <= 65535:
        raise ValueError("invalid local dashboard port")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return  # Never log authorization headers, aliases or query strings.

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
            )
            if code == 401:
                self.send_header("WWW-Authenticate", 'Basic realm="TRISHUL read-only"')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            principal = credentials.authenticate(self.headers.get("Authorization"))
            if principal is None:
                self._send(401, b"Authentication required", "text/plain; charset=utf-8")
                return
            route = urlsplit(self.path)
            if route.query or route.fragment or route.path not in {"/", "/api/v1/snapshot"}:
                self._send(404, b"Not found", "text/plain; charset=utf-8")
                return
            try:
                snapshot = service.view(principal, at=datetime.now(UTC))
            except ValueError, OSError:
                self._send(503, b"Snapshot unavailable", "text/plain; charset=utf-8")
                return
            if route.path == "/api/v1/snapshot":
                body = json.dumps(
                    snapshot.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
                ).encode()
                self._send(200, body, "application/json; charset=utf-8")
            else:
                self._send(200, render_dashboard(snapshot).encode(), "text/html; charset=utf-8")

        def do_POST(self) -> None:
            self._send(405, b"Read-only endpoint", "text/plain; charset=utf-8")

        do_PUT = do_POST
        do_PATCH = do_POST
        do_DELETE = do_POST

    return HTTPServer(("127.0.0.1", port), Handler)
