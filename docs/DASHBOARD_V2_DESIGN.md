# Dashboard V2 design and presentation boundaries

The owner's 2026-12-19 frontend correction supersedes the original visual
layout below. See [frontend simplification](DASHBOARD_V2_FRONTEND_SIMPLIFICATION.md)
for the current compact header/sidebar, responsive tables and screenshots.
The original design record is retained as delivery history.

The terminal is a compact read-only operational viewer for authorized synthetic offline evidence. It retains the existing Python-rendered HTML, fixed JavaScript and standard-library localhost server. No frontend framework, separate server, chart library, font download or new dependency pin is required.

## Visual system

`src/trishul/dashboard/terminal_assets.py` defines the shared CSS and script. The palette uses deep navy page/background layers, charcoal panels, cyan emphasis, verified healthy green, warning/stale amber, confirmed failure red and neutral unavailable/unknown grey. Module cards describe observed evidence rather than equating installed code with a healthy process. System fonts, tabular numeric display, modest panel borders and compact spacing prioritize scanning.

Desktop navigation has four expandable groups: Command Centre, Trading Operations, Intelligence & Research, and Infrastructure. It supports collapse, active-page highlighting, keyboard focus and a narrow responsive layout. Fifteen hash views remain within the same authenticated document. The simulator link leads to a useful future-integration explanation rather than a dead end.

The header identifies offline/read-only mode and the current page. Its account selector contains only aliases from the server-scoped snapshot. A subheader separates snapshot generation/age from evidence time, source mode and freshness. Controls include manual refresh, pause/resume, bounded interval selection, local/UTC time display and event date bounds. There is no live-mode switch or authority control.

## Reusable components

| Component | Implementation and meaning |
| --- | --- |
| KPI cards | `metric()`; exact values where complete compatible evidence permits, otherwise Unknown. Scope-limited views do not become full-portfolio totals. |
| Status labels | `status()` uses a fixed class allowlist and escapes source text. Account state, process health and freshness remain separate fields. |
| Risk/progress bars | Current source loss divided by source allowance, or completed job count divided by declared total. Width is presentation only; no warning threshold or risk authority is added. |
| History charts | Dependency-free SVG individual account equity/balance/drawdown lines, explicit currency/provenance, selectable bounded chart windows and expandable exact source observations. No currency conversion or fabricated runtime history. |
| Tables | Shared escaped renderer, accessible sortable header buttons, authorized account filters, page text search, event UTC date filtering and 10-row pagination. Browsers receive only the bounded scoped source window. |
| Account cards | Balance/equity summary, Guardian mode/freshness and expandable financial/provenance details. Missing firm/stage/strategy metadata is explained. |
| Evidence details | Digest previews retain access to full identifiers through native `<details>`. Timestamps retain exact ISO UTC values while displayed times can use local or UTC format. |
| Empty/unavailable states | `empty()` names the missing evidence and contract; it does not draw convincing empty charts or replace unknown metrics with zero. |
| Refresh/error state | Same-origin authenticated GET, 5-second abort deadline and overlap guard; retained page is labelled last-known evidence after failure. Automatic refresh pauses when hidden. |
| Workflow nodes | Linked source-derived research, execution/protective and monitoring panels. Research approval remains independent of execution authorization. |

The shared chart infrastructure is deliberately limited to supported line-series evidence. Bar/progress presentation is used for known coverage/utilization. Heatmaps, scatter plots, performance distributions and historical CPU/latency charts remain unavailable where there is no complete suitable evidence; this task does not populate visualizations with invented values merely to complete a component catalog.

## Financial and scope semantics

Decimal source values are displayed without rounding away their precision; approximate chart pixel coordinates and two-decimal axis labels are presentation aids, with exact observations available below. Unknown currency is displayed as unknown, and incompatible currencies are never aggregated. Historical per-account series require finite values, increasing unique timestamps and one currency per account. History collections are bounded to 480 observations.

Hold-count KPIs require fresh known account modes. Account cards retain explicit last evidence timestamps/freshness. Aggregate all-account KPI and execution summary blocks are hidden after selecting one client account, while already-authorized global events remain visible. A narrow browser selection has no effect on the principal's authorization rules and cannot request new accounts.

## Prop Firm Simulator future presentation specification

Future integration must supply a bounded immutable simulator result identifier, source timestamp, account display alias, strategy revision/configuration, firm/program/rule revision, dataset manifest, scenario assumptions, simulated period, currency/unit metadata and provenance. Proposed views cover challenge outcome/pass-rate denominators, classified failure reasons and drawdown breaches, time to pass, funded survival and payout distributions, and firm/strategy/account comparisons. Unknown or partial evaluations must retain their own population labels. No result may be interpreted as a permission to trade or a guarantee of profitability.

The current page reserves this presentation boundary only. It does not import simulator code, read its stores or fabricate results. A separately accepted upstream result contract and owner-approved integration are required.

## Design limitations

Not all requested information exists in accepted Dashboard projections. The [evidence matrix](DASHBOARD_V2_EVIDENCE_MATRIX.md) records each page's runtime, fixture, unavailable and blocked capabilities. Browser snapshots and viewport verification belong in [the test report](DASHBOARD_V2_TEST_REPORT.md); CSS existence alone does not establish visual acceptance or contrast qualification.
