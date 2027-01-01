# BRAHMA qualification matrix — independent offline review

## Retry admission follow-up to checkpoint 38e7ed6

Historical product anchor `f65ff6f` is preserved. The only product delta is
atomic scope/feed admission before reconnect retention and saturation of the
exhausted retry counter in `feed.py`. See `BRAHMA_RETRY_ADMISSION_CORRECTION.md`
for before/after behavior and the equivalent rejected-request audit.

| Current check | Scope | Result |
|---|---|---|
| Before reproduction | Unchanged prior installed wheel; scope/feed exhaustion at retries 0/1/3 and exhausted counter | 7 failed, 5 passed; retry table grew to 14 entries despite max_scopes=2 |
| Complete installed-wheel suite | All 725 checkpoint case identities plus 15 new regression cases | 740 passed; zero failures, errors or skips |
| Static/dependency qualification | Strict mypy, Ruff/format, full boundaries, offline lock, pip check and locked installed versions | All passed |
| Packaging/provenance | Two byte-identical offline wheels, noneditable install, source/wheel/installed byte parity, source snapshot unchanged | Passed; review ZIP CRC/member/hash/disk parity verified |

Current wheel SHA-256:
`b01e20e07260a6113f4ec8f8744f4256642245ec120c46d1b25b683513718f58`.
CPython 3.14.11 Windows AMD64, existing dedicated BRAHMA venv; no dependency
changes or downloads. Test duration 106.75 seconds is an execution observation,
not a performance acceptance claim.

The current machine-readable evidence remains in
`qualification/brahma-independent/results.json`, `steps.json`, `final-tests.xml`
and `tests.log`. Previous accepted results are preserved as
`checkpoint-38e7ed6-results.json`, `checkpoint-38e7ed6-final-tests.xml` and
`checkpoint-38e7ed6-tests.log`. New before evidence is
`retry-admission-before.xml/log`. No previous regression was removed or weakened.
The operational B7/B8 gates remain unchanged; stop at final offline review.

## Prior accepted 725-case checkpoint (historical)

Date: 2026-12-27. Resume anchor `97fa2da`; preserved starting head `a052423`.
This matrix concerns the dedicated `feature/brahma-market-data-readiness`
worktree only. See `BRAHMA_INDEPENDENT_OFFLINE_REVIEW.md` for the B-D01–B-D12
audit, defect families, behavioral evidence and remaining B7/B8 gates.

| Check | Executed scope / evidence | Outcome |
|---|---|---|
| Baseline reproduction | 22 behavioral probes against retained baseline installed wheel; `before.xml` | 22 failures reproduced before corrections |
| Exact runtime | Existing dedicated BRAHMA `.venv`; base interpreter reused read-only from Codex qualification environment | CPython 3.14.11, Windows AMD64 |
| Dependencies | Existing installed environment compared package-by-package with unchanged uv.lock; pip check; offline lock check | Passed; no new dependencies, no downloads |
| Reproducible wheel | Two offline builds with fixed SOURCE_DATE_EPOCH; byte equality | Passed |
| Installed wheel | Noneditable force reinstall with --no-deps --no-index; direct_url, import origin, source/wheel/installed BRAHMA byte comparison | Passed |
| Ruff check / format | BRAHMA source/tests and qualification driver | Passed |
| Strict mypy | All 18 BRAHMA source files | Passed |
| Import boundaries | Full current src/trishul graph, including BRAHMA layer | Passed |
| Original 677 tests plus regressions | Original 162 BRAHMA cases, 515 affected regressions, 48 new cases; current wheel | 725 passed; zero failures, errors or skips |
| B7/B8 offline fixture integration | Socket-denied synthetic ingestion to Data Factory Tick, Dashboard ModuleView and existing NotificationIntakeService/outbox | Included in final suite |
| Review ZIP | Reopen, CRC, exact member set, every member hash/size and equality with final disk bytes | Passed; external SHA-256 manifest supplied |
| Linux, real provider, native isolation, integrated launcher activation | Outside this bounded Windows/offline qualification | Not qualified; remaining integration gates |

The first combined-suite attempt reached its 240-second driver deadline and
was not accepted. The final bounded driver allows 600 seconds per command and
records per-test progress plus stack diagnostics. Intermediate failing logs
remain explicitly separate from final acceptance evidence. Test wall times are
test execution observations, not performance or latency qualification.
One subsequent candidate run was deliberately stopped after a final mapping
readiness correction; its partial log is preserved as
`candidate-before-mapping-guard.log`. Only this task's verified process tree
was stopped. The final run also verifies source/test hashes did not change
during qualification.
Stack diagnostics in `candidate-busy-worker-diagnostic.log` then identified an
existing test fixture that left an infinite CPU-spinning daemon after its
shutdown assertion. That contaminated combined regression runs. The fixture
now uses a releasable Event barrier, preserves the blocked-ownership assertion,
and releases/joins the worker with confirmed empty ownership in finally. The
contaminated test process tree was stopped before the final clean rerun.
A clean combined run then passed 724 cases and exposed one existing notification
test synchronization race: its intake-entry Event precedes the publisher's
completion counter. The assertion now waits for that actual counter using the
existing bounded helper. All original assertions remain. Evidence is retained
in `candidate-notification-race.log/xml`; the entire suite was rerun afterward.

Machine-readable final evidence is in
`qualification/brahma-independent/results.json`; commands and exit codes in
`steps.json`, behavior results in `final-tests.xml`, and full output in
`tests.log`. Dependency and wheel details are reproduced there without real
credentials or provider access.

Product source pin: `f65ff6fe87a16eb4e02154f8ff7a758f33eb4572`; the final
qualification commit also contains the two bounded/synchronized test fixture
corrections. Final noneditable wheel SHA-256:
`3016107239c0bee2582fdcc9a03287c0dc18b93c13d492213eb7868c23f972f0`.
All 162 original BRAHMA test functions were retained; no test was removed or
skipped. The final source/test hash snapshot stayed unchanged during the run.

The synthetic proof does not approve any operational gate. Next gate: final
independent offline review and owner decision on separately scoped integration.
