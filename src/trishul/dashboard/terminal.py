"""Dependency-free read-only terminal over an authorized, bounded snapshot."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime
from decimal import Decimal
from html import escape

from .models import DashboardSnapshot
from .terminal_assets import CSS, SCRIPT

SCRIPT_HASH = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()


def value(item: object) -> str:
    return "Unknown" if item is None else escape(str(item), quote=True)


def financial(item: Decimal | None, currency: str | None = None) -> str:
    """Group exact decimals, preserving zero, precision and source currency."""
    if item is None:
        return "Unknown"
    amount = format(item, ",f")
    return f"{amount} {currency}" if currency is not None else amount


def status(item: str | None) -> str:
    label = "unknown" if item is None else item
    style = (
        label
        if label
        in {
            "healthy",
            "fresh",
            "completed",
            "unavailable",
            "stale",
            "hold",
            "planned",
            "degraded",
            "blocked",
            "running",
            "failed",
        }
        else "unknown"
    )
    return f"<span class='status {style}'>{value(label)}</span>"


def stamp(at: datetime | None) -> str:
    if at is None:
        return "Unknown"
    return f"<time datetime='{value(at.isoformat())}' title='{value(at.isoformat())}'>{value(at.strftime('%d %b %Y %H:%M:%S UTC'))}</time>"


def digest(reference: str | None) -> str:
    if reference is None:
        return "Unknown"
    if len(reference) <= 18:
        return value(reference)
    return f"<details class='evidence'><summary class='mono'>{value(reference[:12])}…</summary><p class='mono'>{value(reference)}</p></details>"


def empty(title: str, reason: str) -> str:
    return f"<div class='empty-state'><span>{value(title)}</span><details class='evidence'><summary>Evidence</summary><p>{value(reason)}</p></details></div>"


def panel(title: str, content: str, detail: str = "") -> str:
    return f"<div class='panel'><div class='panel-head'><h3>{value(title)}</h3>{detail}</div>{content}</div>"


def metric(label: str, amount: object, detail: str) -> str:
    tone = " negative" if isinstance(amount, str) and amount.startswith("-") else ""
    return f"<div class='card'><div class='label' title='{value(detail)}'>{value(label)}</div><div class='metric{tone}'>{value(amount)}</div></div>"


def table(
    headers: tuple[str, ...],
    rows: tuple[tuple[object, ...], ...],
    *,
    account_column: int | None = None,
    time_column: int | None = None,
) -> str:
    technical = {
        "Event",
        "Source",
        "Provenance",
        "As of",
        "Diagnostic",
        "Correlation",
        "Exposure unit",
        "Currency",
        "Free margin",
        "Exposure",
        "Risk",
        "Strategy",
        "Direction",
        "Protective",
        "Module",
        "Attempts",
        "Next retry",
        "Detail",
        "Report digest",
        "Evidence digest",
    }
    # Risk tables keep their financial exposure and risk state as primary values.
    if "Account alias" in headers and "Balance" not in headers:
        technical -= {"Exposure", "Exposure unit", "Risk"}
    if "Health" in headers:
        technical.discard("Module")
    if "Research" in headers:
        technical.discard("Strategy")
    primary = [i for i, h in enumerate(headers) if h not in technical]
    metadata = [i for i, h in enumerate(headers) if h in technical]
    head = "".join(
        f"<th scope='col' aria-sort='none'><button type='button' title='Sort by {value(headers[i])}'>{value(headers[i])}</button></th>"
        for i in primary
    ) + ("<th scope='col'>Evidence</th>" if metadata else "")

    def cell(h: str, c: object) -> str:
        if isinstance(c, datetime):
            return stamp(c)
        if h in {
            "Health",
            "Guardian",
            "Freshness",
            "Watcher",
            "Source health",
            "Status",
            "State",
        } and (isinstance(c, str) or c is None):
            return status(c)
        if ("digest" in h.lower() or h in {"Job", "Event", "Correlation", "Strategy"}) and (
            isinstance(c, str) or c is None
        ):
            return digest(c)
        return value(c)

    body = []
    for row in rows:
        alias = (row[account_column] or "global") if account_column is not None else "global"
        at = row[time_column] if time_column is not None else None
        when = f" data-at='{value(at.isoformat())}'" if isinstance(at, datetime) else ""
        cells = []
        for i in primary:
            h, c = headers[i], row[i]
            text = cell(h, c)
            sort = c.isoformat() if isinstance(c, datetime) else c
            if h in {"Balance", "Equity", "Net P&L", "Free margin", "Exposure"} and isinstance(
                c, str
            ):
                sort = c.split()[0].replace(",", "")
            cells.append(f"<td data-label='{value(h)}' data-sort='{value(sort)}'>{text}</td>")
        if metadata:
            details = "".join(
                f"<dt>{value(headers[i])}</dt><dd>{cell(headers[i], row[i])}</dd>" for i in metadata
            )
            cells.append(
                f"<td class='evidence-cell' data-label='Evidence'><details class='evidence'><summary>Details</summary><dl>{details}</dl></details></td>"
            )
        body.append(f"<tr data-row data-account='{value(alias)}'{when}>" + "".join(cells) + "</tr>")
    no_match = f"<tr data-no-match><td colspan='{len(primary) + bool(metadata)}'>No matching authorized evidence in this snapshot.</td></tr>"
    dated = " data-dated" if time_column is not None else ""
    sort_options = "".join(
        f"<option value='{position}:{direction}'>{value(headers[index])} ({label})</option>"
        for position, index in enumerate(primary)
        for direction, label in (("asc", "ascending"), ("desc", "descending"))
    )
    return f"<div data-table{dated}><label class='mobile-sort'{' hidden' if len(rows) < 2 else ''}>Sort <select data-mobile-sort aria-label='Sort rows'><option value=''>Choose column</option>{sort_options}</select></label><div class='table-wrap'><table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}{no_match}</tbody></table></div><div class='pagination'{' hidden' if len(rows) <= 10 else ''}><span data-page>{len(rows)} rows</span><button data-prev type='button' aria-label='Previous page'>Previous</button><button data-next type='button' aria-label='Next page'>Next</button></div></div>"


def account_total(snapshot: DashboardSnapshot, field: str) -> Decimal | None:
    # Preserve baseline authorization semantics: partial scope has no portfolio totals.
    if not snapshot.accounts or snapshot.portfolio_exposure_risk is None:
        return None
    amounts = [getattr(account, field) for account in snapshot.accounts]
    currencies = {account.currency for account in snapshot.accounts}
    if None in amounts or len(currencies) != 1 or None in currencies:
        return None
    return sum(amounts, Decimal(0))


def history(snapshot: DashboardSnapshot, field: str, title: str) -> str:
    """Render individual currency-labelled series; never aggregate or interpolate gaps."""
    charts = []
    for account in snapshot.accounts:
        points = [p for p in snapshot.account_history if p.account_key == account.key]
        currencies = {p.currency for p in points}
        amounts = [getattr(p, field) for p in points]
        if len(points) < 2 or len(currencies) != 1 or any(v is None for v in amounts):
            continue
        vals = [v for v in amounts if v is not None]
        low, high = min(vals), max(vals)
        extent = high - low or Decimal(1)
        start, end = points[0].at.timestamp(), points[-1].at.timestamp()
        duration = end - start
        if duration <= 0:
            continue
        coords = " ".join(
            f"{65 + (p.at.timestamp() - start) * 620 / duration:.2f},{170 - float((v - low) / extent) * 130:.2f}"
            for p, v in zip(points, vals, strict=True)
        )
        detail_rows = "".join(
            f"<tr><td>{stamp(p.at)}</td><td>{value(financial(v, p.currency))}</td></tr>"
            for p, v in zip(points, vals, strict=True)
        )
        plot_points = value(
            json.dumps(
                [(p.at.timestamp(), str(v)) for p, v in zip(points, vals, strict=True)],
                separators=(",", ":"),
            )
        )
        charts.append(
            f"<div data-series='{value(account.key)}' data-points='{plot_points}'><div class='series-label'>{value(account.key)} · {value(next(iter(currencies)))}</div><svg class='chart' viewBox='0 0 720 210' role='img' aria-label='{value(title)} for {value(account.key)}'><path class='axis' fill='none' d='M65 25V175H690 M65 105H690 M65 40H690'/><text data-high x='3' y='43'>{value(format(high, ',.2f'))}</text><text data-low x='3' y='172'>{value(format(low, ',.2f'))}</text><polyline points='{coords}' fill='none' stroke='#55d7db' stroke-width='2'/><text data-start x='65' y='199'>{value(points[0].at.strftime('%d %b %H:%M'))}</text><text data-end x='540' y='199'>{value(points[-1].at.strftime('%d %b %H:%M'))} UTC</text></svg><div data-chart-note class='sub'></div><details class='evidence'><summary>{len(points)} source observations · exact values</summary><p>{value(points[0].provenance)}</p><div class='table-wrap'><table><thead><tr><th>UTC observation</th><th>{value(title)}</th></tr></thead><tbody>{detail_rows}</tbody></table></div></details></div>"
        )
    return (
        "<div class='panel-body'><label class='chart-range'>Range <select data-chart-range aria-label='Chart time range'><option value='all'>Full snapshot</option><option value='6'>Last 6 hours</option><option value='12'>Last 12 hours</option><option value='24'>Last 24 hours</option></select></label>"
        + "".join(charts)
        + "<details class='evidence chart-caption'><summary>Chart evidence</summary><p>Individual account observations; no currency conversion or inferred trading permissions. Range ends at latest source observation. Axis labels are approximate; source values above retain their full precision.</p></details></div>"
        if charts
        else empty(
            "Historical series unavailable",
            f"{title} requires complete, currency-labelled account observations. This source supplies no usable history.",
        )
    )


def render_dashboard(snapshot: DashboardSnapshot) -> str:
    """All dynamic text is escaped; all records have already passed server scoping."""
    filters = "<input class='table-filter' data-filter type='search' placeholder='Search this page' aria-label='Search this page'>"
    accounts = table(
        (
            "Account alias",
            "Currency",
            "Balance",
            "Equity",
            "Net P&L",
            "Free margin",
            "Exposure",
            "Exposure unit",
            "Guardian",
            "Risk",
            "Freshness",
            "As of",
        ),
        tuple(
            (
                a.key,
                a.currency,
                financial(a.balance, a.currency),
                financial(a.equity, a.currency),
                financial(a.net_pnl, a.currency),
                financial(a.available_margin, a.currency),
                financial(a.exposure_risk),
                a.exposure_currency,
                a.guardian_mode,
                a.risk_state,
                a.freshness,
                a.as_of,
            )
            for a in snapshot.accounts
        ),
        account_column=0,
    )
    risk_accounts = table(
        (
            "Account alias",
            "Guardian",
            "Risk",
            "Exposure",
            "Exposure unit",
            "Freshness",
            "As of",
            "Source",
        ),
        tuple(
            (
                a.key,
                a.guardian_mode,
                a.risk_state,
                financial(a.exposure_risk),
                a.exposure_currency,
                a.freshness,
                a.as_of,
                a.provenance,
            )
            for a in snapshot.accounts
        ),
        account_column=0,
    )
    module_table = table(
        ("Module", "Health", "Detail", "As of", "Source"),
        tuple((m.name, m.health, m.detail, m.as_of, m.provenance) for m in snapshot.modules),
    )
    audits = table(
        ("Event", "Time", "Category", "Outcome", "Account alias", "Correlation", "Source"),
        tuple(
            (a.event_key, a.at, a.category, a.outcome, a.account_key, a.correlation, a.provenance)
            for a in snapshot.audit
        ),
        account_column=4,
        time_column=1,
    )
    execution_rows = table(
        (
            "Event",
            "Time",
            "Account alias",
            "State",
            "Instrument",
            "Strategy",
            "Direction",
            "Filled quantity",
            "Fill price",
            "Protective",
            "Source",
        ),
        tuple(
            (
                e.event_key,
                e.at,
                e.account_key,
                e.state,
                e.instrument,
                e.strategy_revision,
                e.side,
                e.quantity,
                e.fill_price,
                e.protective,
                e.provenance,
            )
            for e in snapshot.executions
        ),
        account_column=2,
        time_column=1,
    )
    notifications = table(
        (
            "Event",
            "Time",
            "Account alias",
            "Severity",
            "Category",
            "Module",
            "State",
            "Attempts",
            "Next retry",
            "Source",
        ),
        tuple(
            (
                n.event_key,
                n.at,
                n.account_key,
                n.severity,
                n.category,
                n.module,
                n.state,
                n.attempt_count,
                n.next_retry_at,
                n.provenance,
            )
            for n in snapshot.notifications
        ),
        account_column=2,
        time_column=1,
    )
    gauge_rows = []
    for a in snapshot.accounts:
        for d in a.drawdowns:
            ratio = d.loss * 100 / d.allowance if d.allowance > 0 else None
            width = max(Decimal(0), min(Decimal(100), ratio)) if ratio is not None else 0
            fill = f"<span style='width:{width}%'></span>" if ratio is not None else ""
            gauge_rows.append(
                f"<div class='gauge' data-account-card='{value(a.key)}'><div class='label'>{value(a.key)} · {value(d.rule_key)}</div><div class='metric'>{value(financial(d.loss, a.currency))} / {value(financial(d.allowance, a.currency))}</div><div class='bar{' breach' if d.breached else ''}'>{fill}</div><div class='gauge-footer'><span class='sub'>Remaining {value(financial(d.allowance - d.loss, a.currency))}</span><details class='evidence'><summary>Evidence</summary><p>Limit used: {value(format(ratio, '.2f') if ratio is not None else None)}% · Breached: {value(d.breached)} · {value(a.provenance)}</p></details></div></div>"
            )
    gauges = (
        "<div class='panel-body grid gauges'>" + "".join(gauge_rows) + "</div>"
        if gauge_rows
        else empty(
            "Risk allowance unavailable",
            "No authoritative drawdown allowance projection in this snapshot. Account Guardian state appears separately below.",
        )
    )
    cards = []
    for a in snapshot.accounts:
        details = "".join(
            f"<dt>{value(k)}</dt><dd>{value(v)}</dd>"
            for k, v in (
                ("Currency", a.currency),
                ("Realized P&L", financial(a.realized_pnl, a.currency)),
                ("Equity − balance", financial(a.floating_delta, a.currency)),
                ("Free margin", financial(a.available_margin, a.currency)),
                ("Exposure", financial(a.exposure_risk, a.exposure_currency)),
                ("Exposure unit", a.exposure_currency),
                ("Open positions", a.position_count),
                ("Reserved entries", a.reservation_count),
                ("Risk state", a.risk_state),
            )
        )
        cards.append(
            f"<details class='evidence account-detail' data-account-card='{value(a.key)}'><summary>{value(a.key)} · Guardian {status(a.guardian_mode)}</summary><dl><dt>Balance</dt><dd>{value(financial(a.balance, a.currency))}</dd><dt>Equity</dt><dd>{value(financial(a.equity, a.currency))}</dd>{details}<dt>Freshness</dt><dd>{status(a.freshness)}</dd><dt>As of</dt><dd>{stamp(a.as_of)}</dd><dt>Provenance</dt><dd>{value(a.provenance)}</dd></dl><p>Firm stage, strategy assignment, trading-day progress and profit target require authoritative account mapping evidence.</p></details>"
        )
    currency = snapshot.accounts[0].currency if snapshot.accounts else None
    kpis = (
        "<div class='grid kpis' data-aggregate>"
        + metric(
            "Visible account equity",
            financial(account_total(snapshot, "equity"), currency),
            "Authorized accounts · same currency",
        )
        + metric(
            "Visible account balance",
            financial(account_total(snapshot, "balance"), currency),
            "Authorized accounts · same currency",
        )
        + metric("Monitored accounts", len(snapshot.accounts), "Only authorized aliases")
        + metric(
            "Accounts on hold",
            sum(a.guardian_mode in {"hold", "killed"} for a in snapshot.accounts)
            if snapshot.accounts
            and snapshot.read_freshness == "fresh"
            and all(
                a.guardian_mode is not None and a.freshness == "fresh" for a in snapshot.accounts
            )
            else None,
            "Authoritative account state · not process health",
        )
        + metric(
            "Realized P&L",
            financial(account_total(snapshot, "realized_pnl"), currency),
            "Complete compatible source values only",
        )
        + metric(
            "Net P&L",
            financial(account_total(snapshot, "net_pnl"), currency),
            "No missing value substituted with zero",
        )
        + metric(
            "Equity minus balance",
            financial(account_total(snapshot, "floating_delta"), currency),
            "Snapshot delta; not an inferred trade result",
        )
        + metric(
            "Open positions",
            sum(a.position_count for a in snapshot.accounts if a.position_count is not None)
            if snapshot.accounts
            and snapshot.read_freshness == "fresh"
            and all(
                a.position_count is not None and a.freshness == "fresh" for a in snapshot.accounts
            )
            else None,
            "Count only when every authorized account supplies evidence",
        )
        + "</div>"
    )
    risk = (
        panel("Account risk gauges", gauges)
        + panel("Guardian & risk states", risk_accounts, filters)
        + panel("Drawdown history", history(snapshot, "drawdown", "Drawdown"))
        + panel(
            "Risk-event timeline",
            table(
                ("Time", "Account alias", "Category", "Outcome", "Correlation"),
                tuple(
                    (a.at, a.account_key, a.category, a.outcome, a.correlation)
                    for a in snapshot.audit
                    if any(term in a.category.lower() for term in ("risk", "guardian", "protect"))
                ),
                account_column=1,
                time_column=0,
            ),
        )
        + empty(
            "Process evidence is separate",
            "Account Guardian state does not establish Guardian or Risk Authority process health. No warning thresholds or trading permissions are calculated here.",
        )
    )
    execution_status = table(
        ("Status", "Submission latency ms", "First-last skew ms", "ACK", "Source"),
        (
            (
                "unavailable"
                if snapshot.execution.status == "planned"
                else snapshot.execution.status,
                snapshot.execution.submission_latency_ms,
                snapshot.execution.first_last_skew_ms,
                snapshot.execution.acknowledgement_state,
                snapshot.execution.provenance,
            ),
        ),
    )
    strategies = table(
        ("Strategy", "Revision", "Research", "Review", "Evidence digest", "Source"),
        tuple(
            (
                s.key,
                s.revision,
                s.research_status,
                s.approval_status,
                s.evidence_digest,
                s.provenance,
            )
            for s in snapshot.strategies
        ),
    )
    jobs = table(
        ("Job", "Status", "Completed", "Total", "As of", "Diagnostic", "Report digest", "Source"),
        tuple(
            (
                j.key,
                j.status,
                j.completed,
                j.total,
                j.as_of,
                j.diagnostic,
                j.morning_report_digest,
                j.provenance,
            )
            for j in snapshot.research_jobs
        ),
    )
    reports = []
    for j in snapshot.research_jobs:
        job_ratio = j.completed * 100 / j.total if j.total else None
        progress = (
            f"<div class='bar'><span style='width:{job_ratio}%'></span></div>"
            if job_ratio is not None
            else ""
        )
        reports.append(
            f"<div class='report'><div class='report-heading'>{digest(j.key)}{status(j.status)}</div><div class='sub'>{value(j.completed)} / {value(j.total)} evaluated</div>{progress}<details class='evidence'><summary>Report evidence</summary>{digest(j.morning_report_digest)}<p>{value(j.diagnostic)}</p><p>{value(j.provenance)}</p><p>Ranked candidates, report body, ETA, worker resource usage and robustness metrics require a bounded reviewed report projection.</p></details></div>"
        )
    rules = table(
        ("Firm", "Revision", "Daily", "Overall", "Reset", "Watcher", "Source health", "Provenance"),
        tuple(
            (
                r.label,
                r.revision,
                r.daily,
                r.overall,
                r.reset,
                r.watcher_health,
                r.source_health,
                r.provenance,
            )
            for r in snapshot.rules
        ),
    )
    coverage = table(
        ("Dataset", "Timeframe", "Start", "End", "Completeness", "Source"),
        tuple(
            (
                c.dataset,
                c.timeframe,
                c.start,
                c.end,
                f"{c.completeness * 100:f}%" if c.completeness is not None else None,
                c.provenance,
            )
            for c in snapshot.coverage
        ),
    )
    completeness = (
        "<div class='panel-body'>"
        + "".join(
            f"<div class='report'><strong>{value(c.dataset)} · {value(c.timeframe)}</strong><div class='sub'>{stamp(c.start)} → {stamp(c.end)}</div>"
            + (
                f"<div class='bar'><span style='width:{c.completeness * 100}%'></span></div><span class='sub'>{value(c.completeness * 100)}% · {value(c.provenance)}</span>"
                if c.completeness is not None
                else "<p class='muted'>Completeness unknown</p>"
            )
            + "</div>"
            for c in snapshot.coverage
        )
        + "</div>"
    )
    p = snapshot.performance
    performance = table(
        ("CPU %", "RAM bytes", "Disk bytes", "p95 ms", "As of", "Source"),
        ((p.cpu_percent, p.ram_bytes, p.disk_bytes, p.p95_ms, p.as_of, p.provenance),),
    )
    workflow = "".join(
        panel(
            title,
            "<div class='panel-body'><div class='flow-grid'>"
            + "".join(
                f"<a class='flow-node' href='#{target}'><strong>{value(name)}</strong><span>{value(detail)}</span></a>"
                for name, target, detail in nodes
            )
            + f"</div><details class='evidence flow-line'><summary>Evidence</summary><p>{value(path)}</p></details></div>",
        )
        for title, nodes, path in (
            (
                "Research",
                (
                    ("Data Factory", "data", "Versioned data and provenance"),
                    (
                        "VISHNU / Night Backtester",
                        "vishnu",
                        "Candidates, validation and research reports",
                    ),
                    (
                        "Lifecycle & independent review",
                        "vishnu",
                        "Research approval is not execution authorization",
                    ),
                ),
                "Data → causal features → candidate evaluation → validation → independent review. Execution promotion remains a separate owner gate.",
            ),
            (
                "Execution & protection",
                (
                    (
                        "BRAHMA / A24",
                        "brahma",
                        "Data coordination → shared features → approved immutable strategy signals",
                    ),
                    (
                        "Risk Authority / Guardian",
                        "risk",
                        "Decision Engine → account eligibility → atomic risk reservation and durable intent",
                    ),
                    (
                        "SHIVA / reconciliation",
                        "shiva",
                        "Fixture execution → authenticated fixture witness → reconciled feedback",
                    ),
                ),
                "Guardian retains the separate reviewed protective path. Reconciliation updates account strategy state; the original strategy version retains position and exit ownership.",
            ),
            (
                "Monitoring",
                (
                    (
                        "Notification System",
                        "notifications",
                        "Committed events → durable local delivery evidence",
                    ),
                    ("Dashboard", "overview", "Scoped snapshots; read-only monitoring"),
                    (
                        "A24 integrated runtime",
                        "system",
                        "Offline supervision and independent observer refresh",
                    ),
                ),
                "Runtime evidence → monitoring projections and notifications. Dashboard requests do not authorize risk, orders, protection or strategy promotion.",
            ),
        )
    )
    brahma = (
        empty(
            "Feed telemetry unavailable",
            "Instrument coverage, spread, feed heartbeat, session metadata and account-rule mappings require bounded source-specific projections. Accepted module implementation does not prove a connected feed.",
        )
        + "<details class='evidence panel-body'><summary>BRAHMA evidence</summary><p>A24: market-data coordination, sequencing, normalization, freshness and account-rule information. BRAHMA has no independent prediction or execution authority. Process evidence is available on System Health.</p></details>"
    )
    journal = panel("Trade Journal · execution evidence", execution_rows, filters) + empty(
        "Closed-trade analytics unavailable",
        "Fill receipts do not establish complete entry/exit pairing, realized P&L, fees or reasons. Win rate, profit factor and expectancy are withheld until a complete account-scoped trade journal contract exists.",
    )
    overview = (
        kpis
        + panel("Accounts", accounts)
        + "<div class='grid split'><div>"
        + panel("Drawdown & remaining allowance", gauges)
        + panel("Recent executions", execution_rows)
        + panel("Recent notifications", notifications)
        + "</div><div>"
        + panel("System status", module_table)
        + panel("Research jobs", jobs)
        + "</div></div>"
        + "<details class='panel history-details'><summary>Equity history</summary>"
        + history(snapshot, "equity", "Equity")
        + "</details>"
    )
    views = (
        (
            "overview",
            "Overview",
            "◈",
            "Command Centre",
            "Portfolio overview",
            "Account health, risk evidence and research operations in one scoped view.",
            overview,
        ),
        (
            "workflow",
            "System Workflow",
            "⌘",
            "Command Centre",
            "System workflow",
            "Accepted source relationships, lifecycle gates and monitoring boundaries.",
            workflow,
        ),
        (
            "notifications",
            "Notifications",
            "◉",
            "Command Centre",
            "Notifications centre",
            "Durable delivery evidence with recipient-safe summaries.",
            panel("Notification events", notifications, filters)
            + empty(
                "Delivery state is observational",
                "Resend, acknowledge, dismiss and cancel operations are unavailable. Unknown effects retain their existing reconciliation requirements.",
            ),
        ),
        (
            "accounts",
            "Accounts",
            "▣",
            "Trading Operations",
            "Multi-account monitoring",
            "Compare authorized account snapshots and open account details.",
            panel("Account comparison", accounts, filters)
            + panel("Account details", "".join(cards))
            + "<div class='grid equal'>"
            + panel("Account equity history", history(snapshot, "equity", "Equity"))
            + panel("Balance history", history(snapshot, "balance", "Balance"))
            + "</div>",
        ),
        (
            "risk",
            "Risk / Guardian",
            "◇",
            "Trading Operations",
            "Risk and Guardian",
            "Authoritative account states, drawdown utilization and independent protection.",
            risk,
        ),
        (
            "shiva",
            "SHIVA",
            "⇄",
            "Trading Operations",
            "SHIVA execution",
            "Read-only execution receipts, uncertainty and reconciliation evidence.",
            panel("Execution outcomes", execution_rows, filters)
            + "<details class='panel history-details' data-aggregate><summary>Execution source evidence · all authorized accounts</summary>"
            + execution_status
            + "</details>"
            + empty(
                "Execution analytics require measured evidence",
                "Order inventory, pending effects, latency percentiles, slippage and reconciliation detail remain unavailable without complete scoped projections. Fixture measurements never qualify production performance.",
            ),
        ),
        (
            "journal",
            "Trade Journal",
            "≡",
            "Trading Operations",
            "Trade Journal",
            "Account-scoped receipt explorer; complete trade outcomes require matched evidence.",
            journal,
        ),
        (
            "brahma",
            "BRAHMA",
            "⌁",
            "Intelligence & Research",
            "BRAHMA",
            "Market-data coordination and account-rule context under A24.",
            brahma,
        ),
        (
            "vishnu",
            "VISHNU",
            "⋈",
            "Intelligence & Research",
            "VISHNU research",
            "Candidate inventory, immutable revisions and research review status.",
            panel("Strategy review", strategies, filters)
            + empty(
                "Validation analytics awaiting evidence",
                "Out-of-sample, walk-forward, robustness and return/drawdown distributions require reviewed candidate metrics. Research approval never activates execution.",
            ),
        ),
        (
            "night",
            "Night Backtester",
            "☾",
            "Intelligence & Research",
            "Night Backtester",
            "Bounded job observations and morning research report references.",
            panel("Research jobs", jobs, filters)
            + "<details class='panel history-details'><summary>Progress & report evidence</summary><div class='panel-body'>"
            + ("".join(reports) or "No research evidence supplied.")
            + "</div></details>"
            + empty(
                "Worker connectivity is separate",
                "Fixture running/completed job states are synthetic examples. Worker connectivity follows module evidence; resource utilization and ETA are unknown unless projected.",
            ),
        ),
        (
            "simulator",
            "Prop Firm Simulator",
            "▧",
            "Intelligence & Research",
            "Prop Firm Simulator",
            "Future integration · independent owner approval required.",
            empty(
                "Independent workstream",
                "No simulator implementation or results are integrated. Future presentation: challenge pass rates, failure reasons, time to pass, funded survival, payouts and firm/strategy comparisons, all with versioned rules and provenance.",
            ),
        ),
        (
            "rules",
            "Firm Rules",
            "⊞",
            "Infrastructure",
            "Prop firm rules and RulesWatcher",
            "Known immutable revisions and their source verification state.",
            panel("Rule inventory", rules, filters)
            + empty(
                "Additional restrictions require evidence",
                "Profit targets, trading days, news/weekend restrictions, reset countdowns and account mappings are shown only when authoritative contracts provide them. An unavailable rule is not permission.",
            ),
        ),
        (
            "data",
            "Data Factory",
            "▤",
            "Infrastructure",
            "Historical data coverage",
            "Verified inventory evidence only; no archive scanning during refresh.",
            panel("Coverage inventory", coverage, filters)
            + "<details class='panel history-details'><summary>Coverage evidence</summary>"
            + completeness
            + "</details>"
            + empty(
                "Period-level inventory unavailable",
                "Monthly heatmaps, missing periods, duplicate counts and storage charts require verified period manifests. Intended forex/XAUUSD acquisition targets do not establish coverage.",
            ),
        ),
        (
            "system",
            "System Health",
            "⌗",
            "Infrastructure",
            "System performance",
            "Implemented modules, evidence sources and process telemetry are distinct.",
            panel("Module health", module_table, filters)
            + panel("Performance metrics", performance)
            + empty(
                "Process history unavailable",
                "CPU/RAM time series, worker heartbeats, queue rates, restart counts and saturation are unknown without an isolated telemetry source. No unrestricted process enumeration occurs.",
            ),
        ),
        (
            "audit",
            "Audit Logs",
            "⌕",
            "Infrastructure",
            "Audit log",
            "Bounded account-scoped events; search includes category, outcome and correlation.",
            panel("Audit events", audits, filters)
            + empty(
                "Bounded snapshot window",
                "Only the latest authorized source window is loaded. Search and pagination operate within that window; complete historical retrieval requires a separate bounded query contract.",
            ),
        ),
    )
    nav_order = (
        "overview",
        "accounts",
        "risk",
        "shiva",
        "journal",
        "brahma",
        "vishnu",
        "night",
        "rules",
        "data",
        "system",
        "notifications",
        "audit",
        "workflow",
        "simulator",
    )
    nav = "".join(
        f"<a href='#{key}' data-target='{key}' data-title='{value(label)}' title='{value(label)}'><span class='nav-text'>{value(label)}{(' ' + str(len(snapshot.notifications))) if key == 'notifications' and snapshot.notifications else (' Unknown' if key == 'notifications' else '')}</span></a>"
        for key, label, _, _, _, _, _ in sorted(views, key=lambda view: nav_order.index(view[0]))
    )
    sections = "".join(
        f"<section data-view='{key}' aria-label='{value(title)}'{' hidden' if key != 'overview' else ''}>{content}</section>"
        for key, _, _, _, title, _, content in views
    )
    options = "".join(
        f"<option value='{value(a.key)}'>{value(a.key)}</option>" for a in snapshot.accounts
    )
    source = (
        "Synthetic runtime-generated evidence"
        if snapshot.source_mode == "synthetic_runtime"
        else "Synthetic fixture data"
    )
    mode = (
        "Synthetic runtime" if snapshot.source_mode == "synthetic_runtime" else "Synthetic fixtures"
    )
    header_evidence = (
        "<details class='header-options' id='header-evidence'><summary>Evidence</summary><div class='options-body'>"
        "<dl><dt>Source</dt><dd>"
        + value(source)
        + "</dd><dt>Snapshot</dt><dd>"
        + stamp(snapshot.generated_at)
        + " · <span id='snapshot-age' data-at='"
        + value(snapshot.generated_at.isoformat())
        + "'>Unknown</span> old</dd><dt>Source evidence as of</dt><dd>"
        + stamp(snapshot.evidence_as_of)
        + "</dd></dl><div class='toolbar'><label for='refresh'>Refresh</label><select id='refresh'><option value='off'>Off</option><option value='15'>15 sec</option><option value='30'>30 sec</option><option value='60'>60 sec</option></select><label for='timezone'>Time</label><select id='timezone'><option value='local'>Local</option><option value='utc'>UTC</option></select></div><div id='clock'></div><p>Only authorized evidence is displayed. Unknown is not zero. Financial totals require complete, compatible currencies and portfolio scope. Hold and position counts require fresh evidence from every visible account. Equity minus balance is a snapshot delta, not an inferred trade result.</p></div></details>"
    )
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>TRISHUL V2 Dashboard</title><style>"
        + CSS
        + "</style></head><body><a class='skip' href='#main'>Skip to monitoring content</a><div class='shell'><aside class='sidebar'><div class='brand'><strong>TRISHUL.</strong><button class='close-nav' id='close-nav' type='button'>Close</button></div><nav class='nav' aria-label='Modules'>"
        + nav
        + "</nav></aside><div class='workspace'><header class='topbar'><div class='heading'><button id='collapse-nav' type='button' aria-label='Toggle navigation' aria-expanded='true'>Menu</button><h1 id='view-title'>Overview</h1><span class='environment "
        + value(snapshot.read_freshness)
        + "' title='Read-only monitoring · Read only · "
        + value(snapshot.read_freshness)
        + "'>"
        + value(mode)
        + " / Offline / Read-only · <span id='connection-state' role='status'>"
        + value(snapshot.read_freshness)
        + "</span></span></div><div class='top-actions'><label for='account-select'>Account</label><select id='account-select' aria-label='Account'><option value='*'>All authorized accounts</option>"
        + options
        + "</select><button id='manual-refresh' type='button'>Refresh</button><button id='pause-refresh' type='button'>Pause</button>"
        + header_evidence
        + "</div></header><main id='main'><div id='event-filters' class='event-filters' hidden><span>Event dates (UTC)</span><label for='date-from'>From</label><input id='date-from' type='date'><label for='date-to'>to</label><input id='date-to' type='date'></div>"
        + sections
        + "</main></div></div><script>"
        + SCRIPT
        + "</script></body></html>"
    )
