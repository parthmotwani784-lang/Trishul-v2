# Legacy TRISHUL Rules Watcher audit

Evidence is limited to the tracked Git tree at
`ffa5c16afaa405b4d8b0b82f664d92a33c4bacea`. The original checkout was at the
pin with a clean status. This was a static, read-only audit. No legacy import,
scheduler, network request, simulator, notification, archive extraction or
account operation was run.

## Discovery and evidence

The read-only inventory used `git ls-tree -r --name-only` and
`git grep -il -E` at the pin. Filename terms included watch, rule, propfirm,
scheduler and cron. Content terms included RulesWatcher variants, rule
scrape/crawl/ingest/sync/monitor/diff/refresh/update, and prop-firm news/rules.
Results included the `loops/rules_watcher/` package and adjacent loop
launchers, scheduling scripts, config, two test scripts, dashboard hooks/API,
backtest rules and simulator modules. `loops/rules_watcher.7z` is a tracked
archive and was not executed or expanded. The tracked Python source sufficed.
AST inspection counted **14** configured scraper entries at
`loops/rules_watcher/scraper.py:458`, versus the 71+ firm claim in
`loops/rules_watcher/CLAUDE.md:10–17`. Count is configuration coverage,
with no runtime proof of availability, correctness or freshness.

| Area | Observed source at pin | Implications and disposition |
| --- | --- | --- |
| Discovery | `scraper.py:458,1013–1051,1653–1663` has a hard-coded configuration and an FTMO-specific scraper plus a generic registry. Generic discovery generates common path variants and tries candidates in order. | No reviewed discovery queue, authority hierarchy or per-stage source policy in these paths. **REBUILD** registry and discovery. |
| Fetch | `scraper.py:24–37,190–259,281–291,1053–1083,1688–1742` uses optional Scrapling, a stealth fallback, Requests/BeautifulSoup and a bounded worker count. Per-request timeouts and retry pauses exist. | No per-hop redirects, destination IP/egress guards, body/expansion limit or global fetch budget was identified in the source read. Generic code can choose stealth first. Outer timeout assignment happens after the fetcher is constructed, and the completion-loop sleep does not throttle producer requests. **REBUILD**; retain no circumvention behavior. |
| Extraction | `scraper.py:779–886,1085–1143,1223–1249,1475–1503,1620–1650` has FTMO text parsing and generic JSON-LD/table/card/accordion/text heuristics. | JSON-LD can mark a matched price/name as successful while copying risk fields wholesale from static defaults. Partial/failure fallbacks can fill fields with configured or zero values. No per-field proof, typed conflict/cohort handling or AI isolation boundary was found. **REBUILD** with reviewed evidence, exact typed proposals and uncertainty. |
| Schedule and entry points | `config/system.yaml:58`, `loops/run_all_loops.py:141–170,282–295`, `loops/deploy_loops.py:65–76,127–135`, `loops/rules_watcher/scheduler.py:29–60`, `loops/rules_watcher/rules_watcher_task.xml:10–34,45,59`. | Cron/config, sleep loop and Windows tasks exist. The four XML boundaries have no zone suffix, while docs say UTC, and the Python scheduler calls an absent `RulesWatcher.run` instead of the synchronous `run_cycle`. Several launcher examples invoke `watcher.py` whose module main builds sample strategies at `watcher.py:368–404`. Installation and scheduler success remain unverified. **REBUILD** scheduled control; require durable run leases and checkpoints. |
| Diff | `watcher.py:124–139`, `diff.py:41–99,102–149,149–272`. | The watcher compares only successful scrapes and existing map entries. Diff matches programs by display name, checks selected dictionary fields, and uses set traversal. Writer keys normalize provider names separately. The tracked YAML starts with a lowercase firm key at `config/firms.yaml:1`, whereas scrapes are keyed by display name at `scraper.py:1708–1738`; lookups can therefore skip changed firms. **REFACTOR** semantic comparison concept; rebuild scope and identifiers. |
| Storage and approval | `watcher.py:24–33,181–205,211–264,266–355`, `save_firms_yaml.py:14–16,25–54`. | The default writer is disabled, but the enabled path uses the flag as its gate, may replace program lists including failure fallbacks, and writes directly to the shared YAML. The class writes timestamped JSON and overwrites latest JSON, not an immutable approval journal. The other utility awaits a synchronous function and targets a hardcoded local path. Docs at `CLAUDE.md:193–199` describe confirmed changes, but no authenticated review, provenance binding, transactional promotion, anti-replay, rollback or revocation is enforced in these paths. **REBUILD**. |
| Simulation and alerts | `watcher.py:147–179`, `resimulate.py:43,150–248`, `ranking.py:39,132,208,249`, `notifier.py:116–240,242–387,418`. | The cycle can dispatch similarity-based resimulation/ranking and send notifications. Ranking reads current YAML, so a report is not evidence that a proposed revision was applied or that results were independently validated. Transport/config and logging have no policy-publication authority. **REFACTOR** offline impact-report concept; rebuild notification/redaction and hold any evaluation for its own gate. |
| Consumers | `dash/quant_dash/ui/backend.py:148,301–318,371–416,1195–1218`, `dash/quant_dash/ui/react/src/hooks/useFirmRules.ts`, `dash/quant_dash/backtester/rules_engine.py`, `bridges/mt5/unified_backtest.py`. | The dashboard background task polls local rule version and broadcasts changed state. It does not discover provider policies. Backtest consumption is a separate calculation path, with no evidence that UI and an execution authority use an identical approved immutable revision. **REFACTOR** display contract only; **REBUILD** trusted publication/consumption. |
| Dependencies and tests | `requirements.txt:5–6,10,16,25`; `scraper.py:24–37`; `scheduler.py:44–46`; `tests/test_all_loops.py:218–244` and `tests/test_loops_fast.py:217–298`. | PyYAML, ruamel.yaml, pandas, Requests, BeautifulSoup and optional Scrapling/browser plus the schedule library and simulator are legacy dependencies. The cited scripts build mock rules and exercise diff/reporting paths; the scraper retains a ProgramRules alias at line 157. No reviewed evidence proves provider accuracy, restart safety, rate limits, a signed manual gate or real scheduled deployment. **REBUILD** offline fixture coverage. |

Paths without directory qualifiers in the table are under
`loops/rules_watcher/`. Static failure predictions are source findings, not
observed legacy executions. One specific import hazard is the fallback call
to `logger` before the module initializes it at `scraper.py:24–37` when
Scrapling cannot import. The standalone scheduler and YAML utility API
mismatches were verified through AST definitions and callers. A file-name
search for LICENSE, COPYING and NOTICE in the pinned tree found no match.
That is limited search evidence, not a rights determination. No literal
**PORT** is recommended until rights, dependencies and parity are established.
This delivery copies no implementation or account data.
