# PR #25 independent offline review

Reviewed head `9514636459d581378dd604c6f3d6d5d8df424ca4`. The remediation
commit containing this report is scoped to offline supervision, read models
and notification delivery. The original review head remains reproducible.

## Findings

Severity measures the effect within the authorized synthetic candidate.

| Finding | Severity | Evidence at reviewed head | Remediation and regression |
| --- | --- | --- | --- |
| R25-01 | Medium | `src/trishul/offline/__main__.py:166–176` returned only scenario execution failures. `observer.py:155–190` described intake as health without looking at delivery. | The launcher reports separate exit bits for execution, auxiliary services, and monitoring. Durable producer-specific outbox outcomes give notification health. Injected research and delivery failures exercise the auxiliary bit. |
| R25-02 | Medium | `offline/__main__.py:170–181` discarded results of the monitor task during cancellation. | The supervisor observes task completion, reports a fixed diagnostic code, and collects the result during both finite execution and cleanup. A fault injection verifies a nonzero monitoring bit and avoids emitting the injected message. |
| R25-03 | Medium | `offline/__main__.py:118`, `offline/observer.py:139–182`, and `dashboard/service.py:105` used fixture time and could overwrite source uncertainty. | Use UTC operational time and a monotonic idle check for display, notification leases and research diagnostics while retaining fixture time for risk. Idle polling marks fixture data stale and hides stale exposure. The view preserves a recent source-unknown state. |
| R25-04 | Medium | `offline/observer.py:57`, `:98–136`, and `:147–172` replayed history every poll and retained an in-memory set of all admitted events. | A read-only SQLite change token caches verified history between commits. Projection walks bounded pages and consults the durable outbox by deterministic receipt identity. Restart does not depend on an in-memory cursor. Tests verify reuse on idle, invalidation on commit and the existing cross-component restart path. |
| R25-05 | Low | `offline/research.py:51–53` discarded both output streams. | Drain both pipes using bounded buffers and counters. Display the exit code, capped byte counts and a fixed failure marker. A high-output child test verifies completion and that raw diagnostic text is absent. |
| R25-06 | Low | `HANDOFF.md:3–33` led with the earlier A24 review; `docs/PROJECT_STATUS.md:46–171` mixed historic planning and partial milestone gates with the current candidate. | Lead both files with the current review and preserve dated history. The documentation-contract regression checks the section distinction. |
| R25-A | Medium | `sqlite_persistence.py:785–805` omitted failed retries from expiry and used strict `<`. `dispatch.py:791–811` reported cancellation even when storage refused an active lease. `dispatch.py:761–772` sent priority batches through the direct test path. | Atomic expiry/cancellation targets only eligible unclaimed rows and retains recipient evidence. Due-time equality is terminal. Batch dispatch uses the same SQLite claim path. New tests cover failed retry expiry and active-claim cancellation. |
| R25-B | Medium | `dashboard/service.py:84–124` filtered account rows and audit but returned the aggregate execution acknowledgement to any execution-scoped principal. The account view could also expose exposure under account scope alone. | Project acknowledgements from visible account audit records for account-scoped principals. Strip aggregate execution timing and require risk scope for exposure. Test with a hidden-account fill. |

## Audit evidence and boundaries

- Git parent inspection establishes #18 `d0e09a9` → #23 `9cef4ff` →
  #24 `eabd61f` → plan `94d4f8c` → reviewed head `9514636`. #19
  `16150c3`, #20 `c59dcc6`, #21 `05ef3ea` and #22 `7031ee7` are
  selected source ports. Their branch heads are outside the inherited stack.
  Remote refs and main `5f1c456` were checked. Risk Authority, SHIVA and A24
  code are unchanged from the reviewed head by this remediation.
- Git tree comparison against `16150c3` found identical
  `research/backtesting` content. The installed-wheel provenance test checks
  canonical LF hashes against the pinned manifest for both checkout sources
  and packaged modules. Pinning and the dependency lock remain unchanged.
- `a24/decision.py:72` runs lookup reconciliation before constructing the
  strategy runtime. `shiva/execution.py:53` checks and claims using the account
  key and durable intent, and `:404` recovers existing protected effects by
  lookup. `a24/lifecycle.py:40` verifies the exact bracket, claim and
  reconciliation chain before replay. Tests cover missing/changed evidence,
  a crash between venue effect and ledger report, partial/complete fill,
  account separation, duplicate claims, kill and original-version exits.
  The reviewed protective resolution remains with Guardian.
- `notification_system/services/sqlite_persistence.py:544` acquires an
  expiring claim transactionally and `:580` fences writes by its token.
  `dispatch.py:191` durably starts each recipient attempt. A lost receipt
  becomes an unknown effect after restart. Tests exercise competing workers,
  retry bounds, lease takeover and exclusion of recorded successes.
- Dashboard stays loopback-only and rejects mutation at `dashboard/web.py:40`.
  Its review models only observe evidence. Research runs from the frozen
  installed sources in a separate process and directory. Its only output to
  the supervising interface is bounded report evidence and status. Startup
  still requires the existing approved strategy bindings and explicit
  PolicyAdmission. Research outcomes and failures confer no authority.

## Verification

Pinned CPython 3.14.11 on Windows passed the focused 51-test selection,
739 installed-wheel tests and 187 frozen V11 tests. The full local
acceptance script also passed Ruff, strict mypy, import boundaries,
reproducible wheel builds and installed schema checks. Exact-head hosted
Windows and Ubuntu acceptance are recorded in draft PR #25's Checks tab.

## Recommendation

Recommend the remediated candidate for **synthetic offline acceptance only**,
subject to owner signoff and the exact-head CI results. Keep the draft open
for independent review. P7.7 capacity and latency, real-data validation,
legacy and mixed-version migration, authenticated data and venue evidence,
external notification reconciliation, physical durability and production
resource/deployment acceptance remain open. A changed ledger generation
still causes complete bounded history verification. Operational SQLite
scheduling and resource contention are unqualified, and an unknown effect
still requires its independent resolution path.
