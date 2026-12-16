"""Read-only terminal presentation for an already scoped dashboard snapshot."""

from __future__ import annotations

import base64
import hashlib
from decimal import Decimal
from html import escape

from .models import DashboardSnapshot

SCRIPT = """(() => {
const views = [...document.querySelectorAll('[data-view]')];
const links = [...document.querySelectorAll('[data-target]')];
function show(id) {
  if (!views.some(v => v.dataset.view === id)) id = 'overview';
  views.forEach(v => { v.hidden = v.dataset.view !== id; });
  links.forEach(a => { a.classList.toggle('active', a.dataset.target === id); a.setAttribute('aria-current', a.dataset.target === id ? 'page' : 'false'); });
  document.getElementById('view-title').textContent = document.querySelector('[data-target="' + id + '"]').dataset.title;
}
links.forEach(a => a.addEventListener('click', () => show(a.dataset.target)));
window.addEventListener('hashchange', () => show(location.hash.slice(1)));
show(location.hash.slice(1));
document.querySelectorAll('[data-filter]').forEach(input => input.addEventListener('input', () => {
  const section = input.closest('[data-view]');
  const query = input.value.toLocaleLowerCase().trim();
  section.querySelectorAll('[data-row]').forEach(row => { row.hidden = !row.textContent.toLocaleLowerCase().includes(query); });
}));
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

CSS = """
:root{color-scheme:dark;--bg:#080d16;--surface:#0e1725;--card:#111d2d;--line:#233349;--muted:#8c9bb0;--text:#e4edf8;--cyan:#55d7db;--amber:#ffc36a;--green:#77dfae}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:13px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}a{color:inherit;text-decoration:none}[hidden]{display:none!important}
.shell{display:grid;grid-template-columns:220px minmax(0,1fr);min-height:100vh}.sidebar{background:#0a121e;border-right:1px solid var(--line);padding:24px 12px;position:sticky;top:0;height:100vh;overflow:auto}.brand{padding:0 12px 25px}.brand strong{font-size:20px;letter-spacing:.1em}.brand small,.eyebrow{display:block;color:var(--cyan);font-size:10px;letter-spacing:.15em;text-transform:uppercase}.nav-label{padding:12px;color:#708197;font-size:10px;letter-spacing:.16em}.nav a{display:flex;align-items:center;gap:11px;padding:9px 12px;color:#9aaac0;border-radius:6px;margin:2px 0}.nav a:hover,.nav a.active{background:#183044;color:#d8fcfb}.nav .icon{width:20px;text-align:center;color:var(--cyan);font-size:12px}.sidebar-foot{margin:26px 12px;color:#8495aa;font-size:11px}.dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--green);margin-right:6px}.workspace{min-width:0}.topbar{height:66px;border-bottom:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;padding:0 28px;gap:12px;background:#0b1320}.topbar h1{margin:0;font-size:17px;font-weight:650}.top-actions{display:flex;align-items:center;gap:12px;color:var(--muted)}select,input{background:#0b1421;color:var(--text);border:1px solid #304156;border-radius:5px;padding:7px 9px;font:inherit}main{padding:24px 28px 45px;max-width:1800px;margin:auto}.intro{display:flex;justify-content:space-between;align-items:end;gap:15px;margin-bottom:20px}.intro h2{font-size:24px;letter-spacing:-.025em;margin:4px 0}.intro p,.muted{color:var(--muted);margin:0}.badge{display:inline-flex;align-items:center;border:1px solid #35546a;color:#a9dce0;background:#132938;padding:3px 8px;border-radius:4px;font-size:10px;letter-spacing:.06em;text-transform:uppercase}.badge.warn{border-color:#725535;color:#ffcd83;background:#302419}.badge.good{border-color:#326952;color:#9de5ba;background:#163025}.grid{display:grid;gap:12px}.kpis{grid-template-columns:repeat(4,minmax(0,1fr));margin-bottom:14px}.card,.panel{background:var(--surface);border:1px solid var(--line);border-radius:7px}.card{padding:17px}.label{color:var(--muted);font-size:10px;letter-spacing:.1em;text-transform:uppercase}.metric{font-size:24px;font-weight:650;letter-spacing:-.03em;margin:8px 0 3px;font-variant-numeric:tabular-nums}.sub{color:var(--muted);font-size:11px}.split{grid-template-columns:minmax(0,1.7fr) minmax(260px,1fr)}.equal{grid-template-columns:repeat(2,minmax(0,1fr))}.panel{margin-bottom:12px;overflow:hidden}.panel-head{padding:15px 17px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center;gap:10px}.panel-head h3{margin:0;font-size:13px;font-weight:650}.panel-body{padding:16px}.empty-chart{height:220px;display:grid;place-items:center;text-align:center;color:var(--muted);background:repeating-linear-gradient(to bottom,transparent 0,transparent 43px,#1a293a 44px);font-size:12px}.table-wrap{overflow-x:auto}table{width:100%;border-collapse:collapse;white-space:nowrap;font-variant-numeric:tabular-nums}th{color:#8294a9;text-transform:uppercase;letter-spacing:.08em;font-size:10px;font-weight:600;text-align:left}td,th{padding:11px 15px;border-bottom:1px solid #1b2b3b}tbody tr:last-child td{border-bottom:0}tbody tr:hover{background:#142335}.status{display:inline-flex;align-items:center;gap:6px}.status:before{content:'';width:6px;height:6px;background:#e3ab5f;border-radius:50%}.status.healthy:before,.status.fresh:before,.status.completed:before{background:var(--green)}.status.unavailable:before,.status.stale:before,.status.hold:before{background:#ef8f7f}.status.planned:before{background:#7c92ab}.filter{min-width:180px}.gauges{grid-template-columns:repeat(auto-fit,minmax(220px,1fr))}.gauge{padding:15px;border:1px solid var(--line);border-radius:6px;background:#0b1522}.bar{height:6px;background:#273648;border-radius:8px;margin:12px 0;overflow:hidden}.bar span{height:100%;display:block;background:var(--cyan)}.notice{padding:14px 16px;background:#152333;border-left:2px solid var(--cyan);color:#b7c8d9;margin:0 0 16px}.report{padding:14px 0;border-bottom:1px solid var(--line)}.report:last-child{border:0}.report strong{display:block;margin-bottom:4px}.mono{font:11px ui-monospace,Consolas,monospace;overflow-wrap:anywhere}.footer{color:#6f8197;font-size:11px;margin-top:20px}
@media(max-width:1000px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.split{grid-template-columns:1fr}}@media(max-width:700px){.shell{display:block}.sidebar{height:auto;position:static;padding:12px}.brand{padding:4px 8px 12px}.nav-label,.sidebar-foot{display:none}.nav{display:flex;overflow-x:auto}.nav a{white-space:nowrap}.topbar{padding:0 14px}.top-actions .context{display:none}main{padding:18px 14px}.equal{grid-template-columns:1fr}.intro{align-items:start;flex-direction:column}}@media(max-width:400px){.kpis{grid-template-columns:1fr}}
.grid>*{min-width:0}.metric{overflow-wrap:anywhere}.panel-head{flex-wrap:wrap}.filter{max-width:100%;min-width:0}.topbar h1{min-width:0;overflow-wrap:anywhere}.top-actions{flex-shrink:0}.nav a{flex-shrink:0}
.status.degraded:before,.status.running:before{background:var(--amber)}.status.blocked:before,.status.failed:before{background:#ef8f7f}.status.unknown:before{background:#7c92ab}
"""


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
    return f"<div class='table-wrap'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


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


def render_dashboard(snapshot: DashboardSnapshot) -> str:
    """Render only values supplied by the scoped read model, escaping all text."""
    accounts = table(
        (
            "Account alias",
            "Currency",
            "Balance",
            "Equity",
            "Net P&L",
            "Margin",
            "Exposure",
            "Guardian",
            "Risk",
            "Freshness",
            "Source",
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
                a.guardian_mode,
                a.risk_state,
                a.freshness,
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
            ratio = (
                max(Decimal(0), min(Decimal(100), drawdown.loss * 100 / drawdown.allowance))
                if drawdown.allowance > 0
                else None
            )
            width = (
                f"<div class='bar'><span style='width:{ratio}%'></span></div>"
                if ratio is not None
                else "<div class='bar'></div>"
            )
            gauges.append(
                f"<div class='gauge'><div class='label'>{value(account.key)} · {value(drawdown.rule_key)}</div><div class='metric'>{value(financial(drawdown.loss, account.currency))} / {value(financial(drawdown.allowance, account.currency))}</div>{width}<div class='sub'>Limit used: {value(ratio)}% · Breached: {value(drawdown.breached)} · {value(account.provenance)}</div></div>"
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
            f"<div class='sub'>Equity {value(financial(account.equity, account.currency))}</div><div class='bar'><span style='width:{equity_width}%'></span></div>"
            f"<div class='sub'>Balance {value(financial(account.balance, account.currency))}</div><div class='bar'><span style='width:{balance_width}%'></span></div>"
            f"<div class='sub'>Current snapshot · {value(account.provenance)}</div></div>"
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
    empty_report = "<div class='notice'>No connected read-only evidence source. Unknown values remain unknown.</div>"
    equity = account_total(snapshot, "equity")
    balance = account_total(snapshot, "balance")
    overview = (
        "<div class='grid kpis'>"
        + metric(
            "Visible account equity",
            financial(equity, snapshot.accounts[0].currency if equity is not None else None),
            "Authorized accounts · same currency",
        )
        + metric(
            "Visible account balance",
            financial(balance, snapshot.accounts[0].currency if balance is not None else None),
            "Authorized accounts · same currency",
        )
        + metric(
            "Portfolio risk exposure",
            financial(snapshot.portfolio_exposure_risk),
            "Scoped snapshot · currency unspecified",
        )
        + metric("Visible accounts", len(snapshot.accounts), "Authorized account aliases")
        + "</div>"
        + "<div class='grid split'>"
        + panel("Equity history", placeholder, "<span class='badge warn'>No history</span>")
        + panel("System status", module_table, "<span class='badge'>Read only</span>")
        + "</div>"
        + panel("Current equity vs balance", "<div class='panel-body'>" + equity_chart + "</div>")
        + panel("Multi-account monitoring", accounts)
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
            "01",
            "Portfolio overview",
            "A scoped snapshot of account health and available evidence.",
            overview,
        ),
        (
            "accounts",
            "Accounts",
            "02",
            "Multi-account monitoring",
            "Read-only account aliases and current snapshot values.",
            panel("Accounts", accounts, filters),
        ),
        (
            "risk",
            "Risk / Guardian",
            "03",
            "Risk and Guardian",
            "Drawdown consumption, current state, and evidence freshness.",
            risk,
        ),
        (
            "brahma",
            "BRAHMA",
            "04",
            "BRAHMA",
            "Research orchestration evidence is not connected.",
            empty_report,
        ),
        (
            "vishnu",
            "VISHNU",
            "05",
            "VISHNU research",
            "Strategy research status and review evidence.",
            panel("Strategy review", strategies, filters),
        ),
        (
            "night",
            "Night Backtester",
            "06",
            "Night Backtester",
            "Research progress and available report references.",
            panel("Research progress & reports", "<div class='panel-body'>" + reports + "</div>")
            + panel("Job inventory", job_rows, filters),
        ),
        (
            "shiva",
            "SHIVA",
            "07",
            "SHIVA execution",
            "Monitoring placeholder; no execution controls.",
            panel("Execution evidence", execution),
        ),
        (
            "rules",
            "Firm Rules",
            "08",
            "Prop firm rules and RulesWatcher",
            "Review source health and known rule limits.",
            panel("Rule inventory", rules, filters),
        ),
        (
            "data",
            "Data Factory",
            "09",
            "Historical data coverage",
            "Coverage comes from the scoped snapshot only.",
            panel("Coverage inventory", coverage, filters),
        ),
        (
            "system",
            "System Health",
            "10",
            "System performance",
            "Module health and available process metrics.",
            panel("Module health", module_table) + panel("Performance metrics", perf),
        ),
        (
            "audit",
            "Audit Logs",
            "11",
            "Audit log",
            "Read-only, account-scoped events.",
            panel("Audit events", audits, filters),
        ),
    )
    nav = "".join(
        f"<a href='#{key}' data-target='{key}' data-title='{value(label)}'><span class='icon'>{icon}</span>{value(label)}</a>"
        for key, label, icon, _, _, _ in views
    )
    sections = "".join(
        f"<section data-view='{key}'{' hidden' if key != 'overview' else ''}><div class='intro'><div><span class='eyebrow'>TRISHUL / {value(label)}</span><h2>{value(title)}</h2><p>{value(description)}</p></div><span class='badge'>Read only · {value(snapshot.read_freshness)}</span></div>{content}</section>"
        for key, label, _, title, description, content in views
    )
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>TRISHUL V2 · Control Terminal</title><style>"
        + CSS
        + "</style></head><body><div class='shell'>"
        "<aside class='sidebar'><div class='brand'><strong>TRISHUL<span style='color:#55d7db'>.</span></strong><small>Control terminal / v2</small></div><div class='nav-label'>WORKSPACE</div><nav class='nav' aria-label='Modules'>"
        + nav
        + "</nav><div class='sidebar-foot'><span class='dot'></span>LOCAL REVIEW<br>Read-only monitoring</div></aside>"
        "<div class='workspace'><header class='topbar'><h1 id='view-title'>Overview</h1><div class='top-actions'><span class='context'>SYNTHETIC / OFFLINE</span><label for='refresh'>Refresh</label><select id='refresh'><option value='off'>Off</option><option value='15'>15 sec</option><option value='30'>30 sec</option><option value='60'>60 sec</option></select></div></header><main>"
        + "<div class='notice'>Synthetic fixture data · Read-only monitoring · Unknown values are not zero.</div>"
        + sections
        + f"<div class='footer'>Snapshot {value(snapshot.generated_at)} · {value(snapshot.read_freshness)} · Synthetic or source provenance shown per record.</div></main></div></div><script>"
        + SCRIPT
        + "</script></body></html>"
    )
