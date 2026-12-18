# Dashboard V2 — actual unified offline launcher probe

Date: 2026-12-18. This supplement verifies the accepted `python -m trishul.offline` launcher itself, in addition to the Dashboard review harness. All inputs, accounts, strategy approval, executions, notifications and research data are synthetic offline fixtures. No core source or frozen research was modified for this probe.

## Provisioning and isolation

The ignored directory `.dashboard-v2/unified-cli/` contains a dedicated provisioning script, exact `OfflineSettings` JSON, private local snapshots/logs and its own `stores/` root. The existing accepted `tests/unit/test_a24_lifecycle.py.setup` provisioned `risk.sqlite`, `registry.sqlite` and `features.sqlite`. Its existing reviewed synthetic candidate was routed once and its quantity-1 fill reconciled through the accepted engine, exactly as in the Dashboard runtime harness. Both outcomes were `committed`.

The configured `StrategyBinding` reconstructs the fixture's `a24-fixture` M1 SMA(3) strategy using the exact fixture sizing/threshold/stop/take/quantity and checks the existing immutable configuration digest. The account alias is `primary`, the existing reviewer allowlist is retained and the trust comes from the fixture ledger. The fixture clock remains **2026-01-05 12:00:00 UTC**; it was not advanced to manufacture freshness.

The probe uses the already provisioned CPython 3.14.11 interpreter at:

```text
C:/Users/motwa/Downloads/TradingProjects/TRISHUL-consolidated-offline/.foundation/r25-acceptance/Scripts/python.exe
```

`PYTHONPATH` selects this Dashboard feature worktree's `src` for the actual launcher and current Dashboard code. The separately supervised research child uses the launcher's existing isolated `-I -m night_backtester.cli` path against the already installed accepted wheel and canonical V11. No dependencies were installed. The token was privately read from ignored `.dashboard-v2/review.secret` into the child environment and was neither printed nor placed in a command argument.

## Actual process and URL

The hidden own child was started with this command from the Dashboard worktree:

```text
<pinned-python> -m trishul.offline --root C:/Users/motwa/Downloads/TradingProjects/TRISHUL-dashboard-v2/.dashboard-v2/unified-cli/stores --config C:/Users/motwa/Downloads/TradingProjects/TRISHUL-dashboard-v2/.dashboard-v2/unified-cli/settings.json --watch
```

The provisioned configuration enables the existing in-memory/local durable notification path, Dashboard port **8878**, and a bounded synthetic research target of **1**. Own process identifiers are recorded in `.dashboard-v2/unified-cli/service.json`: Windows venv redirector PID **12372** at launch, 10:15:52 IST, and its direct owned Python child/listener PID **2168**. A query limited to the own 8878 listener and these process IDs verified the relationship and pinned CPython 3.14.11 executable. The service was left running for review at **http://127.0.0.1:8878/**. The local Basic username is **`local-reviewer`**; its token remains in the ignored private secret file. PIDs are session observations, not stable future identifiers; inspect the marker and confirm ownership before stopping them. No other process or worktree was stopped or changed.

For this exact probe, an owner can stop only its recorded listener with `Stop-Process -Id 2168` after verifying the marker, localhost port owner and parent relationship; the waiting redirector normally exits after its child. Stop PID 12372 separately only if it remains and still matches this marker. Stopping the redirector alone could orphan the listener. This is a forced stop of the local probe, not evidence of graceful shutdown. The research job had already completed before the probe handoff, both notification records were delivered and the observed execution state had reconciled to filled. The accepted interactive launcher still supports Ctrl+C cleanup when launched in a terminal.

## Observed responses and comparison

Authenticated GETs to `/api/v1/snapshot` and `/` both returned HTTP 200. The first captured source snapshot was `synthetic_runtime` with `fresh` read freshness, one account, two execution observations, two notification observations and one research job.

The subsequent capture observed:

| Item | Actual unified CLI observation |
| --- | --- |
| Source | `synthetic_runtime`; fixture evidence time retained at 2026-01-05 12:00 UTC. |
| Account | One authorized display alias; financial balance remains null because no financial snapshot is projected. |
| Execution observations | `accepted`, then `filled`; sourced from the existing verified lifecycle evidence. |
| Notification observations | Two durable records, both `delivered`; safe summaries omit recipients/addresses. |
| Research | `completed`, 1/1 evaluated, report digest present, exit 0; bounded output counters 536/0 bytes. |
| HTML | 80,157 response bytes at capture, all 15 `data-view` pages present. Size is a point observation, not a performance SLO. |
| Diagnostics | The own launcher stderr log was empty at capture. |

Compared with the separate runtime-review harness snapshot, source mode, account alias list, execution-state sequence and notification-state sequence matched. The actual CLI additionally exported its successfully supervised research job; the comparison harness had no research job enabled. The CLI principal uses the configured account allowlist rather than wildcard portfolio access, so its portfolio aggregates remain withheld under the existing authorization rule.

A later capture after the existing 30-second idle cutoff returned `stale` while the operational watcher and HTTP server continued running. The current account exposure became null, both historical execution receipts and delivered notification records remained visible, and the research job stayed completed at 1/1. This demonstrates the intended distinction between a successful observer refresh and fresh fixture evidence. The fixture clock was unchanged; stale evidence was not relabelled fresh for the screenshot.

Private raw evidence remains ignored under `.dashboard-v2/unified-cli/`: `snapshot-initial.json`, `snapshot-latest.json`, `page-latest.html`, `initial-summary.json`, `latest-summary.json`, `stdout.log`, `stderr.log`, settings, stores and PID marker. These are local synthetic inspection artifacts, not a new public dataset or a substitute for regression/browser acceptance.

## Limits

This is a one-account synthetic startup/recovery/observation probe, not live trading, broker authentication, historical validation, physical durability, graceful shutdown qualification, production resource isolation or P7.7 performance acceptance. The fixed fixture clock intentionally becomes stale while the operational watcher stays running. Runtime financial history, complete trade analytics, process resource telemetry and richer upstream monitoring contracts remain unavailable as documented in the evidence matrix. Final browser and regression acceptance remains in `DASHBOARD_V2_TEST_REPORT.md`.
