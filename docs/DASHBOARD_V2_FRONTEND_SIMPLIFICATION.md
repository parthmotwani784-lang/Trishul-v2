# Dashboard V2 frontend simplification

Completed 2026-12-19 (Asia/Calcutta), for owner review in existing draft PR #27.

Owner feedback authorized a focused frontend correction to draft PR #27 at
`c10e052`. The visual reference is the accepted `eb60f49` dashboard. This
revision keeps the fifteen-page inventory and PR #27's verified backend,
authorization, provenance and unknown-value behavior.

## Scope and acceptance

Only `dashboard/terminal.py` and `dashboard/terminal_assets.py` change product
behavior. The optional browser review script adds assertions for the requested
simplification. No backend adapter, read model, API, notification service,
runtime contract, frozen V11 source, dependency pin or authority path changes.
There are no additional database queries, refresh loops, workers or external
assets. Existing bounded refresh and clock behavior is retained.

The acceptance criteria are one compact header, a simple fixed desktop
sidebar, contextual event dates, compact responsive tables and empty states,
conditional pagination, expandable metadata/full references, all fifteen
pages and the existing useful interactions. Scope isolation and unknown/zero
semantics must remain unchanged. Owner review, not merge or phase promotion,
is the next gate.

## Delivered presentation

- Restored the previous navy palette, small typography, compact panels and
  plain sidebar links. Removed grouped navigation, decorative module icons,
  breadcrumbs, repeated page introductions, badges and explanatory banners.
- One header contains the current page, one synthetic/offline/read-only
  indicator with freshness, authorized account selection and refresh/pause.
  Its Evidence disclosure contains source/update times, refresh interval,
  local/UTC display and financial-evidence constraints.
- Event dates appear only on Risk, SHIVA, Trade Journal, Notifications and
  Audit Logs. Hidden event dates do not silently filter Overview.
- Tables show useful primary values; provenance, identifiers, correlations,
  diagnostics, retries and other technical fields move into row disclosures.
  Long references show a short preview and retain their complete value.
  Account detail and report/progress evidence remain available on expansion.
- Tables use wrapped compact columns on desktop and labelled two-column rows
  on mobile, with a native ascending/descending selector that retains sorting.
  Single-page and empty result sets hide pagination, including
  after filtering. Multiple-page results retain the existing ten-row pages.
- Overview puts financial metrics, account health, drawdown allowance and
  execution outcomes first. Its charts remain available on expansion.
  Accounts keeps its existing chart/range controls and exact observations.
- Missing data uses short unavailable messages with optional evidence rather
  than oversized panels. No financial metric, chart or backend source is
  fabricated to fill space.

## Validation and evidence

The [before/after index](review/dashboard-v2-simplification/README.md) contains
seven key pages at desktop and mobile sizes in both fixture and actual
unified-runtime modes. All fifteen pages were tested at 1920×1080, 1440×900,
1366×768 and 390×844 in both modes: 120 before and 120 revised page/viewport
checks. The revised runs also verify compact-shell structure, contextual
dates, table containment, mobile menu/evidence and financial sorting, filtering,
conditional pagination, account narrowing, chart ranges, UTC, refresh
failure/recovery, complete report-reference access, hidden-date behavior,
authentication and GET-only enforcement. No unexpected
browser errors, external requests or document/table overflow were observed.

The 1440-pixel fixture Overview capture decreased from 2,487 to 1,001 pixels
high; these are measured screenshot dimensions, not a performance benchmark.
An initial Chromium screenshot attempt failed at the capture protocol; the
completed capture run waits for viewport paint and did not skip any check.

Focused Dashboard/projection/offline regression passed 36 tests. The final
fresh installed-wheel suite passed **758 tests in 148.81 seconds**, followed
by **187 frozen V11 tests in 4.11 seconds**; the acceptance command exited 0.
Ruff format/lint, strict mypy on 171 source/script files, import boundaries,
installed dependency compatibility and six installed schema checks passed.
The 25 vetted dependency wheel hashes were verified and the empty bundle was
rejected as intended. Both repeated wheel builds produced SHA-256
`9a63b49ecaac04b402d57014ebcf60aa8e36604aef1a21ae724973e0327c5e8f`.
An isolated check matched every installed Dashboard/offline Python source to
the final checkout. The environment is `.foundation/d2-simple-final`; the
[complete acceptance output](review/dashboard-v2-simplification/acceptance.txt)
retains the actual checks and outcomes. Local OS-level egress denial was not
applied; the unchanged hosted workflow supplies its existing isolation.

Existing Python regression tests are unchanged. Browser checks are extended
to cover the revised interaction locations rather than removing coverage.
Exact published-head hosted results are linked in
[PR #27 checks](https://github.com/parthmotwani784-lang/Trishul-v2/pull/27/checks)
and recorded in the completion report; a pending hosted check is not declared
passed by this document.

## Retained local review services

- Updated fixture viewer: `http://127.0.0.1:8876/`, task directory
  `.dashboard-v2/simplification/fixture-delivery`. Create that directory's
  `stop` marker to shut down only this fixture harness.
- Updated actual unified offline launcher: `http://127.0.0.1:8878/`, using
  the existing `.dashboard-v2/unified-cli/stores` and unchanged settings.
  The current task-owned listener/launcher IDs are in
  `.dashboard-v2/unified-cli/service.json`; verify ownership before stopping.
- The earlier runtime harness on 8877 is preserved as the previous UI
  reference. It has not been modified or restarted by this correction.

The idle task-owned unified watcher was restarted to load the presentation
files, without provisioning replacement stores. Before/after API observations
matched the execution identities/states, delivered notification identities,
states and attempt counts, and fixture evidence time. The fixture clock was
not advanced. This is a bounded synthetic recovery observation, not production
durability or resource-isolation qualification.

Credentials remain private and unchanged in the ignored local review secret.
Existing startup instructions and safety boundaries apply. No live/broker
connectivity, external notification delivery, trading controls, strategy
promotion, production deployment or merge is included. Missing upstream
analytics and existing production gates remain open.
