"""Read-only terminal presentation for an already scoped dashboard snapshot."""

from __future__ import annotations

import base64
import hashlib
from decimal import Decimal
from html import escape

from .models import DashboardSnapshot
from .theme import THEME_CSS, THEME_OPTIONS

SCRIPT = """(() => {
const views = [...document.querySelectorAll('[data-view]')];
const links = [...document.querySelectorAll('[data-target]')];
function show(id) {
  if (!views.some(v => v.dataset.view === id)) id = 'overview';
  views.forEach(v => { v.hidden = v.dataset.view !== id; });
  links.forEach(a => { a.classList.toggle('active', a.dataset.target === id); a.setAttribute('aria-current', a.dataset.target === id ? 'page' : 'false'); });
  const current = links.find(link => link.dataset.target === id);
  const group = current.closest('details');
  if (group) group.open = true;
  document.getElementById('view-title').textContent = current.textContent;
}
links.forEach(a => a.addEventListener('click', () => {
  show(a.dataset.target);
  requestAnimationFrame(() => {
    document.getElementById('view-' + a.dataset.target).focus({preventScroll: true});
    window.scrollTo(0, 0);
  });
}));
window.addEventListener('hashchange', () => show(location.hash.slice(1)));
show(location.hash.slice(1));
document.querySelectorAll('[data-filter]').forEach(input => input.addEventListener('input', () => {
  const panel = input.closest('.panel');
  const query = input.value.toLocaleLowerCase().trim();
  const rows = [...panel.querySelectorAll('[data-row]')];
  rows.forEach(row => { row.hidden = !row.textContent.toLocaleLowerCase().includes(query); });
  if (rows.length) panel.querySelector('[data-no-match]').hidden = rows.some(row => !row.hidden);
}));
const theme = document.getElementById('monitor-theme');
function applyTheme(choice) {
  if (['system', 'light', 'dark'].includes(choice)) document.documentElement.dataset.theme = choice;
}
if (theme) {
  try {
    const saved = sessionStorage.getItem('trishul-theme');
    if (['system', 'light', 'dark'].includes(saved)) theme.value = saved;
  } catch (_) {}
  applyTheme(theme.value);
  theme.addEventListener('change', () => {
    applyTheme(theme.value);
    try { sessionStorage.setItem('trishul-theme', theme.value); } catch (_) {}
  });
}
if (window.parent !== window) window.addEventListener('message', event => {
  if (event.source === window.parent) applyTheme(event.data?.trishulTheme);
});
const refresh = document.getElementById('refresh');
const options = ['off', '15', '30', '60'];
let timer;
function schedule() {
  clearTimeout(timer);
  const choice = options.includes(refresh.value) ? refresh.value : 'off';
  try { sessionStorage.setItem('trishul-refresh', choice); } catch (_) {}
  if (choice !== 'off') timer = setTimeout(() => location.reload(), Number(choice) * 1000);
}
try { const saved = sessionStorage.getItem('trishul-refresh'); if (options.includes(saved)) refresh.value = saved; } catch (_) {}
refresh.addEventListener('change', schedule); schedule();
})();"""
SCRIPT_HASH = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()

CSS = (
    THEME_CSS
    + """
* {box-sizing:border-box}
body {margin:0;background:var(--bg);color:var(--text);font:14px/1.45 system-ui,Segoe UI,sans-serif}
a {color:var(--accent)}
[hidden] {display:none!important}
.shell {display:grid;grid-template-columns:204px minmax(0,1fr);min-height:100vh}
.sidebar {background:var(--subtle);border-right:1px solid var(--line);padding:18px 12px;
  position:sticky;top:0;height:100vh;overflow:auto}
.brand {padding:5px 9px 18px;color:var(--text);font-weight:750;letter-spacing:.09em}
.brand span {color:var(--accent)}
.nav a {display:block;padding:7px 9px;margin:2px 0;border-radius:6px;color:var(--muted);
  text-decoration:none;line-height:1.3}
.nav a:hover {background:var(--raised);color:var(--text)}
.nav a.active {background:var(--selection);color:var(--accent);font-weight:700}
.nav details {border-top:1px solid var(--line);margin-top:10px;padding-top:8px}
.nav summary {cursor:pointer;padding:7px 9px;color:var(--muted)}
.workspace {min-width:0}
.topbar {display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;
  padding:10px 22px;gap:8px;background:var(--surface);border-bottom:1px solid var(--line)}
.topbar h1 {margin:0;font-size:14px;font-weight:650}
.top-actions {display:flex;flex-wrap:wrap;align-items:center;gap:8px;color:var(--muted);font-size:12px}
select,input {background:var(--subtle);color:var(--text);border:1px solid var(--line);
  border-radius:6px;padding:6px 8px;font:inherit}
main {padding:18px 22px 28px;max-width:1680px;margin:auto}
.intro {display:flex;justify-content:space-between;align-items:start;gap:14px;margin-bottom:15px}
.intro h2 {font-size:clamp(23px,3vw,32px);letter-spacing:-.035em;line-height:1.1;margin:0 0 6px}
.intro p,.muted {color:var(--muted);margin:0}
.badge {display:inline-flex;align-items:center;border:1px solid var(--line);white-space:nowrap;
  color:var(--accent);background:var(--selection);padding:3px 8px;border-radius:5px;font-size:12px}
.badge.warn {color:var(--warning);background:var(--warning-bg)}
.grid {display:grid;gap:12px}
.grid>* {min-width:0}
.kpis {grid-template-columns:repeat(4,minmax(0,1fr));margin-bottom:12px}
.split {grid-template-columns:minmax(0,1.35fr) minmax(0,1fr)}
.card,.panel {background:var(--surface);border:1px solid var(--line);border-radius:9px}
.card {padding:12px 14px}
.label {color:var(--muted);font-size:12px;font-weight:650}
.metric {font-size:clamp(18px,2vw,25px);font-weight:700;letter-spacing:-.025em;
  margin:3px 0;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.sub,.footer {color:var(--muted);font-size:12px}
.panel {margin-bottom:12px}
.panel-head {padding:11px 14px;border-bottom:1px solid var(--line);display:flex;
  justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
.panel-head h3 {margin:0;font-size:14px;font-weight:700}
.panel-body {padding:12px 14px}
.empty-chart {min-height:92px;display:grid;place-items:center;padding:14px;text-align:center;
  color:var(--muted);background:var(--subtle);border-radius:0 0 9px 9px;font-size:13px}
.table-wrap {overflow-x:auto}
table {width:100%;border-collapse:collapse;white-space:nowrap;font-variant-numeric:tabular-nums}
td,th {padding:8px 12px;border-bottom:1px solid var(--line);text-align:left}
th {background:var(--subtle);color:var(--muted);font-size:12px;font-weight:650}
tbody tr:last-child td {border-bottom:0}
tbody tr:hover {background:var(--subtle)}
.status {display:inline-flex;align-items:center;gap:6px}
.status:before {content:'';width:7px;height:7px;background:currentColor;border-radius:50%}
.status.healthy,.status.fresh,.status.completed,.status.offline_fixture {color:var(--accent)}
.status.degraded,.status.running,.status.queued {color:var(--warning)}
.status.unavailable,.status.stale,.status.hold,.status.blocked,.status.failed {color:var(--danger)}
.status.unknown,.status.planned {color:var(--muted)}
.filter {max-width:100%;min-width:0}
.gauges {grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr))}
.gauge {padding:12px;border:1px solid var(--line);border-radius:7px;background:var(--subtle)}
.bar {height:6px;background:var(--raised);border-radius:5px;margin:4px 0 8px;overflow:hidden}
.bar span {height:100%;display:block;background:var(--accent)}
.bar.balance span {background:var(--muted)}
.notice {padding:9px 12px;background:var(--selection);border-left:3px solid var(--accent);
  color:var(--text);margin:0 0 14px}
.notice.warning {background:var(--warning-bg);border-color:var(--warning)}
.chart-line {display:flex;justify-content:space-between;flex-wrap:wrap;gap:2px 10px}
.report {padding:8px 0;border-bottom:1px solid var(--line)}
.report:first-child {padding-top:0}
.report:last-child {border:0;padding-bottom:0}
.report strong {display:block;margin-bottom:4px}
.mono {font:12px ui-monospace,Consolas,monospace;overflow-wrap:anywhere}
.footer {margin-top:16px}
.embedded .brand {display:none}
@media(max-width:1050px) {.split {grid-template-columns:1fr}}
@media(max-width:880px) {.kpis {grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:700px) {
  .shell {display:block}
  .sidebar {height:auto;z-index:1;padding:7px 12px;border:0;border-bottom:1px solid var(--line)}
  .brand {padding:3px 0 8px}
  .nav-main {display:flex;overflow-x:auto;scrollbar-width:thin}
  .nav-main a {white-space:nowrap;flex:none}
  .nav details {margin-top:4px;padding-top:0}
  .nav details[open] .nav-more {display:flex;flex-wrap:wrap}
  .topbar {padding:8px 12px}
  main {padding:14px 12px 24px}
  .intro {flex-wrap:wrap;gap:8px}
}
@media(max-width:380px) {.card {padding:9px}.metric {font-size:18px}}
"""
)


def value(item: object) -> str:
    return "Unknown" if item is None else escape(str(item))


def financial(item: Decimal | None, currency: str | None = None) -> str:
    """Group exact source decimals without rounding or assuming a currency."""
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
            "queued",
            "offline_fixture",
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


def table(headers: tuple[str, ...], rows: tuple[tuple[object, ...], ...]) -> str:
    head = "".join(f"<th scope='col'>{value(h)}</th>" for h in headers)
    body = (
        "".join(
            "<tr data-row>"
            + "".join(
                f"<td>{status(c) if h in {'Health', 'Guardian', 'Freshness', 'Watcher', 'Source health', 'Status'} and (isinstance(c, str) or c is None) else value(c)}</td>"
                for h, c in zip(headers, row, strict=True)
            )
            + "</tr>"
            for row in rows
        )
        or f"<tr><td colspan='{len(headers)}'>No authorized data</td></tr>"
    )
    if rows:
        body += f"<tr data-no-match hidden><td colspan='{len(headers)}'>No matching rows</td></tr>"
    return f"<div class='table-wrap' tabindex='0' role='region' aria-label='Scrollable table'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def panel(title: str, content: str, detail: str = "") -> str:
    return f"<div class='panel'><div class='panel-head'><h3>{value(title)}</h3>{detail}</div>{content}</div>"


def metric(label: str, amount: object, detail: str) -> str:
    return f"<div class='card'><div class='label'>{value(label)}</div><div class='metric'>{value(amount)}</div><div class='sub'>{value(detail)}</div></div>"


def account_total(snapshot: DashboardSnapshot, field: str) -> Decimal | None:
    # A scoped or partial account list is not an authoritative portfolio total.
    if not snapshot.accounts or snapshot.portfolio_exposure_risk is None:
        return None
    values = [getattr(account, field) for account in snapshot.accounts]
    currencies = {account.currency for account in snapshot.accounts}
    if None in values or len(currencies) != 1 or None in currencies:
        return None
    return sum(values, Decimal(0))


def render_dashboard(snapshot: DashboardSnapshot, *, embedded: bool = False) -> str:
    """Render only values supplied by the scoped read model, escaping all text."""
    accounts = table(
        (
            "Account alias",
            "Currency",
            "Balance",
            "Equity",
            "Net P&L",
            "Realized P&L",
            "Floating equity delta",
            "Margin",
            "Exposure",
            "Guardian",
            "Risk",
            "Freshness",
            "As of",
            "Source",
        ),
        tuple(
            (
                a.key,
                a.currency,
                financial(a.balance, a.currency),
                financial(a.equity, a.currency),
                financial(a.net_pnl, a.currency),
                financial(a.realized_pnl, a.currency),
                financial(a.floating_delta, a.currency),
                financial(a.available_margin, a.currency),
                financial(a.exposure_risk),
                a.guardian_mode,
                a.risk_state,
                a.freshness,
                a.as_of,
                a.provenance,
            )
            for a in snapshot.accounts
        ),
    )
    module_table = table(
        ("Module", "Health", "Detail", "As of", "Source"),
        tuple((m.name, m.health, m.detail, m.as_of, m.provenance) for m in snapshot.modules),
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
    strategies = table(
        ("Strategy", "Revision", "Research", "Review", "Evidence", "Source"),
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
    coverage = table(
        ("Dataset", "Timeframe", "Start", "End", "Completeness", "Source"),
        tuple(
            (c.dataset, c.timeframe, c.start, c.end, c.completeness, c.provenance)
            for c in snapshot.coverage
        ),
    )
    audits = table(
        ("Event", "Time", "Category", "Outcome", "Account alias", "Correlation", "Source"),
        tuple(
            (a.event_key, a.at, a.category, a.outcome, a.account_key, a.correlation, a.provenance)
            for a in snapshot.audit
        ),
    )
    job_rows = table(
        ("Job", "Status", "Completed", "Total", "Report digest", "Source"),
        tuple(
            (j.key, j.status, j.completed, j.total, j.morning_report_digest, j.provenance)
            for j in snapshot.research_jobs
        ),
    )
    gauges = []
    for account in snapshot.accounts:
        for drawdown in account.drawdowns:
            ratio = drawdown.loss * 100 / drawdown.allowance if drawdown.allowance > 0 else None
            used = f"{ratio:.2f}%" if ratio is not None else "Unknown"
            width = (
                f"<div class='bar'><span style='width:{max(Decimal(0), min(Decimal(100), ratio))}%'></span></div>"
                if ratio is not None
                else "<div class='bar'></div>"
            )
            gauges.append(
                f"<div class='gauge'><div class='label'>{value(account.key)} · {value(drawdown.rule_key)}</div>"
                f"<div class='metric'>{value(financial(drawdown.loss, account.currency))} / "
                f"{value(financial(drawdown.allowance, account.currency))}</div>{width}"
                f"<div class='sub'>Limit used {used} · Breached {'Yes' if drawdown.breached else 'No'} · "
                f"{status(account.freshness)} · {value(account.provenance)}</div></div>"
            )
    gauge_body = (
        "".join(gauges) or "<div class='muted'>No authorized drawdown evidence available.</div>"
    )
    equity_rows = []
    for account in snapshot.accounts:
        if (
            account.balance is None
            or account.equity is None
            or account.balance <= 0
            or account.equity < 0
        ):
            continue
        scale = max(account.balance, account.equity)
        equity_width = account.equity * 100 / scale
        balance_width = account.balance * 100 / scale
        equity_rows.append(
            f"<div class='report'><strong>{value(account.key)} · {value(account.currency)}</strong>"
            f"<div class='chart-line sub'><span>Equity</span><span>{value(financial(account.equity, account.currency))}</span></div><div class='bar'><span style='width:{equity_width}%'></span></div>"
            f"<div class='chart-line sub'><span>Balance</span><span>{value(financial(account.balance, account.currency))}</span></div><div class='bar balance'><span style='width:{balance_width}%'></span></div>"
            f"<div class='sub'>{status(account.freshness)} · {value(account.provenance)}</div></div>"
        )
    equity_chart = (
        "".join(equity_rows)
        or "<p class='muted'>No comparable authorized equity and balance values.</p>"
    )
    jobs = []
    for job in snapshot.research_jobs:
        pct = Decimal(job.completed) * 100 / Decimal(job.total) if job.total else None
        bar = (
            f"<div class='bar'><span style='width:{pct}%'></span></div>"
            if pct is not None
            else "<div class='bar'></div>"
        )
        jobs.append(
            f"<div class='report'><strong>{value(job.key)} · {status(job.status)}</strong><span class='sub'>{value(job.completed)} / {value(job.total)} · {value(job.provenance)}</span>{bar}<span class='sub'>Report digest: </span><span class='mono'>{value(job.morning_report_digest)}</span></div>"
        )
    reports = "".join(jobs) or "<p class='muted'>No authorized research reports available.</p>"
    filters = "<input class='filter' data-filter type='search' placeholder='Filter visible rows' aria-label='Filter visible rows'>"
    placeholder = "<div class='empty-chart'><div><strong>Historical series unavailable</strong><br>Current snapshot has no time-series evidence.</div></div>"

    single = snapshot.accounts[0] if embedded and len(snapshot.accounts) == 1 else None
    currency = snapshot.accounts[0].currency if snapshot.accounts else None
    financial_metrics = (
        "".join(
            metric(label, financial(amount, currency), single.key)
            for label, amount in (
                ("Account equity", single.equity),
                ("Account balance", single.balance),
                ("Account net P&L", single.net_pnl),
            )
        )
        if single
        else "".join(
            metric(label, financial(account_total(snapshot, field), currency), "Scoped aggregate")
            for label, field in (
                ("Visible account equity", "equity"),
                ("Visible account balance", "balance"),
                ("Visible net P&L", "net_pnl"),
            )
        )
    )
    overview = (
        "<div class='grid kpis'>"
        + financial_metrics
        + metric(
            "Portfolio risk exposure",
            financial(snapshot.portfolio_exposure_risk),
            "Currency unspecified",
        )
        + "</div>"
        + "<div class='grid split'>"
        + panel("Current equity vs balance", "<div class='panel-body'>" + equity_chart + "</div>")
        + panel("Drawdown limits", "<div class='panel-body grid gauges'>" + gauge_body + "</div>")
        + "</div>"
        + panel(f"Multi-account monitoring · {len(snapshot.accounts)} visible", accounts, filters)
        + panel("Equity history", placeholder)
    )
    risk = (
        panel("Account risk gauges", "<div class='panel-body grid gauges'>" + gauge_body + "</div>")
        + panel("Drawdown history", placeholder, "<span class='badge warn'>No history</span>")
        + panel("Guardian & risk states", accounts, filters)
    )
    execution = table(
        ("Status", "Submission latency ms", "First-last skew ms", "ACK", "Source"),
        (
            (
                snapshot.execution.status,
                snapshot.execution.submission_latency_ms,
                snapshot.execution.first_last_skew_ms,
                snapshot.execution.acknowledgement_state,
                snapshot.execution.provenance,
            ),
        ),
    )
    p = snapshot.performance
    perf = table(
        ("CPU %", "RAM bytes", "Disk bytes", "p95 ms", "As of", "Source"),
        ((p.cpu_percent, p.ram_bytes, p.disk_bytes, p.p95_ms, p.as_of, p.provenance),),
    )
    views = (
        (
            "overview",
            "Overview",
            "Portfolio overview",
            "Account equity, P&L, risk exposure and drawdown.",
            overview,
        ),
        (
            "accounts",
            "Accounts",
            "Multi-account monitoring",
            "Read-only account aliases and current snapshot values.",
            panel("Accounts", accounts, filters),
        ),
        (
            "risk",
            "Risk / Guardian",
            "Risk and Guardian",
            "Drawdown consumption, current state, and evidence freshness.",
            risk,
        ),
        (
            "brahma",
            "BRAHMA",
            "BRAHMA",
            "Market-data coordination and feed readiness.",
            panel(
                "Feed readiness",
                "<p class='panel-body muted'>No scoped feed projection is available.</p>",
            ),
        ),
        (
            "vishnu",
            "VISHNU",
            "VISHNU research",
            "Strategy research status and review evidence.",
            panel("Strategy review", strategies, filters),
        ),
        (
            "night",
            "Night Backtester",
            "Night Backtester",
            "Research progress and available report references.",
            panel("Research progress & reports", "<div class='panel-body'>" + reports + "</div>")
            + panel("Job inventory", job_rows, filters),
        ),
        (
            "shiva",
            "SHIVA",
            "SHIVA execution",
            "Execution status, acknowledgement and timing evidence.",
            panel("Execution evidence", execution),
        ),
        (
            "rules",
            "Firm Rules",
            "Prop firm rules and RulesWatcher",
            "Review source health and known rule limits.",
            panel("Rule inventory", rules, filters),
        ),
        (
            "data",
            "Data Factory",
            "Historical data coverage",
            "Coverage comes from the scoped snapshot only.",
            panel("Coverage inventory", coverage, filters),
        ),
        (
            "system",
            "System Health",
            "System performance",
            "Module health and available process metrics.",
            panel("Module health", module_table) + panel("Performance metrics", perf),
        ),
        (
            "audit",
            "Audit Logs",
            "Audit log",
            "Read-only, account-scoped events.",
            panel("Audit events", audits, filters),
        ),
    )
    additional = (
        (
            "guardian",
            "Account Guardian",
            "Protective status and account evidence",
            panel("Guardian states", accounts, filters),
        ),
        (
            "control",
            "Control Plane",
            "Scoped workspace health",
            panel(
                "Control Plane",
                table(
                    ("Module", "Health", "Detail", "As of", "Source"),
                    tuple(
                        (m.name, m.health, m.detail, m.as_of, m.provenance)
                        for m in snapshot.modules
                        if m.name == "Control Plane"
                    ),
                ),
            ),
        ),
        ("notifications", "Notifications", "Routing and delivery evidence", ""),
        ("simulator", "Prop Firm Simulator", "Scenario and checkpoint evidence", ""),
        ("decision", "Decision Engine", "Signal admission evidence", ""),
        ("live-strategy", "Live Strategy Runtime", "Approved strategy runtime evidence", ""),
        ("features", "Shared Feature Factory", "Feature readiness and warm-up evidence", ""),
        ("validation", "Validation Factory", "Qualification and parity evidence", ""),
        (
            "strategy-registry",
            "Strategy Registry",
            "Strategy revision and research review evidence",
            panel("Strategy review", strategies, filters),
        ),
        (
            "reconciliation",
            "Reconciliation",
            "Projected execution acknowledgement",
            panel("Execution evidence", execution),
        ),
    )
    more_views = tuple(
        (
            key,
            label,
            label,
            description,
            content
            or panel(
                "Evidence unavailable",
                "<p class='panel-body muted'>This snapshot has no scoped projection for this module.</p>",
            ),
        )
        for key, label, description, content in additional
    )

    def links(entries: tuple[tuple[str, str, str, str, str], ...]) -> str:
        return "".join(
            f"<a href='#{key}' data-target='{key}'>{value(label)}</a>"
            for key, label, _, _, _ in entries
        )

    freshness = snapshot.read_freshness
    sections = "".join(
        f"<section data-view='{key}'{' hidden' if key != 'overview' else ''}><div class='intro'>"
        f"<div><h2 id='view-{key}' tabindex='-1'>{value(title)}</h2><p>{value(description)}</p></div>"
        f"<span class='badge{' warn' if freshness != 'fresh' else ''}'>Snapshot · {value(freshness)}</span>"
        f"</div>{content}</section>"
        for key, _, title, description, content in views + more_views
    )
    notice = (
        "<div class='notice warning' role='status'>Stale snapshot. Displayed values are last observed.</div>"
        if freshness == "stale"
        else ""
    )
    theme = (
        ""
        if embedded
        else "<label for='monitor-theme'>Theme</label><select id='monitor-theme'>"
        + THEME_OPTIONS
        + "</select>"
    )
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>TRISHUL V2 · Monitoring</title><style>"
        + CSS
        + f"</style></head><body{' class=embedded' if embedded else ''}><div class='shell'>"
        "<aside class='sidebar'><div class='brand'>TRISHUL <span>V2</span></div>"
        "<nav class='nav' aria-label='Monitoring views'><div class='nav-main'>"
        + links(views)
        + "</div><details><summary>More modules</summary><div class='nav-more'>"
        + links(more_views)
        + "</div></details></nav></aside>"
        "<div class='workspace'><header class='topbar'><h1 id='view-title'>Overview</h1>"
        "<div class='top-actions'>"
        + theme
        + "<label for='refresh'>Refresh</label><select id='refresh'><option value='off'>Off</option>"
        "<option value='15'>15 sec</option><option value='30'>30 sec</option><option value='60'>60 sec</option></select>"
        "</div></header><main>"
        + notice
        + sections
        + f"<div class='footer'>Read-only monitoring · {value(snapshot.generated_at)} · Source shown per record</div>"
        "</main></div></div><script>" + SCRIPT + "</script></body></html>"
    )
