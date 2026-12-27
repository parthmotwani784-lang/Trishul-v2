# TRISHUL V2 offline integration handoff

## Current status - accepted synthetic offline baseline

The owner accepted [PR #25](https://github.com/parthmotwani784-lang/Trishul-v2/pull/25)
strictly for synthetic offline use on 2026-12-18. Main incorporated reviewed
head `39b5291fbb2cdb6403af311c8212004370708724` through merge commit
`f0458848003cc5e9404f9d78e1d18bd292673038`. Its first parent is the reviewed
base `5f1c456` and its tree matches the reviewed head. The frozen PR #18-#24
source references, canonical V11 at `16150c3`, Python 3.14.11 and dependency
pins were preserved. The Prop Firm Simulator remains an independent
workstream. Its worktree was untouched.

Windows 2025 and Ubuntu 24.04 each passed 739 installed-wheel tests and 187
frozen V11 tests on the reviewed PR head and again on the merge commit.
The matrix used pinned CPython 3.14.11 and also checked reproducible wheel
builds, installed schemas, Ruff, strict mypy and import boundaries.
[Reviewed head CI](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50166476154)
and [merge commit CI](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50168372015)
record the hosted evidence.

The baseline includes the P7.7 risk ledger and Guardian controls, SHIVA
simulated execution, the A24 signal-to-execution lifecycle and its protective
and reconciliation paths, frozen V11 research and Night Backtester, local
notification delivery and the scoped read-only Dashboard. A unified offline
launcher manages fixture startup, recovery, observability and shutdown. A24
keeps protective authority in Guardian and exit ownership with the original
strategy version.

Open acceptance gates cover P7.7 capacity and latency, historical data
provenance and validation, legacy and mixed-version migration and rollback,
authenticated market data, venue evidence and production Dashboard access,
physical durability, external notification idempotency and uncertain-effect
reconciliation, and production resource and process isolation. The fixture
checks qualify synthetic behavior. Live trading, real broker connectivity,
production deployment and strategy promotion remain outside the approval.

The next gate is owner selection and authorization of a bounded workstream.
The recommended order is P7.7 safety and performance evidence, then
historical-data validation and migration rehearsals, then durability,
external notification reconciliation and production isolation. Review
authentication and any later rollout separately.

The launcher reports a bitmask on normal completion. Bit 1 marks denied or
unresolved execution, bit 2 marks failed or pending auxiliary services, and
bit 4 marks monitor failure. Zero means the enabled checks completed. An
interrupt exits with 130 after cleanup. The flags are evidence for review,
and confer no execution or protective authority. Operational freshness and
notification lease time run independently of simulated trading time. See the
[PR #25 independent review](docs/PR25_INDEPENDENT_REVIEW.md) for findings,
evidence and the offline acceptance recommendation.

## Reviewed A24 milestone (historical)

[PR #24](https://github.com/parthmotwani784-lang/Trishul-v2/pull/24) is frozen at
`eabd61f7bcbd2d60b984b27ba1f9f8d462df913a` on
`phase-a24-runtime-offline`. The PR remains draft. It is stacked on SHIVA
PR #23 at `9cef4ff`, which uses P7.7 PR #18 at `d0e09a9`. The four shared
V11 sources match PR #19 at `16150c3`.

The completed synthetic path runs a frozen V11 signal through Guardian's
atomic protected reservation and SHIVA's durable fixture bracket. Exact fixture
witnesses must reconcile with the ledger before strategy position state changes.
Recovery replays feature, authorization, execution and reviewed exit evidence in
order. A lost acknowledgement is resolved against the original effect. Stop-loss,
take-profit and strategy-driven closes use Guardian's independently reviewed
reduction path. The original version retains position and exit ownership across
revocation and upgrade.

On pinned CPython 3.14.11, the hosted Windows 2025 and Ubuntu 24.04 jobs each
passed **574 installed-wheel tests**. The local Windows acceptance run also
passed all 574 tests. These runs covered reproducible wheels, strict typing,
import boundaries, schemas, partial and complete fills, cancellation, missing
or unknown evidence, lookup-only recovery, and original-version exits.
[Hosted acceptance run](https://github.com/parthmotwani784-lang/Trishul-v2/actions/runs/50150856219)

Recovery requires the original immutable strategy definition. The fixture
retains conservative ledger liability after a reviewed reduction. Existing
mixed-version store migration, real venue authentication, P7.7 performance,
physical durability and production resource-isolation gates remain open.
[Project status and prior evidence](docs/PROJECT_STATUS.md)

## Accepted consolidated offline baseline

The owner authorized implementation from `94d4f8c`. The integration branch was
`integration/consolidated-offline-18-24`. It inherits the reviewed risk,
SHIVA and A24 stack exactly once. It adds pinned V11 source and Night Backtester
from PRs #19/#22, durable notification corrections from #21 and the scoped
Dashboard from #20. The A24 engine and its financial authority paths are
inherited from the frozen stack. The consolidated integration adds an intake
shutdown switch to the A24 Decision Engine.

The wheel is still `trishul-v2`. It includes both package namespaces and
canonical frozen V11 modules. Night Backtester uses those installed modules
and has a standard-library CLI. The launcher runs optional V11 research in a
separate child with its own working directory, a bounded candidate count,
deadline and restricted environment. Dashboard and notification consumers
observe committed evidence on the cold path. They have no activation or
execution authority.

### Local startup

Run from the installed wheel using pinned CPython 3.14.11.

```text
python -m trishul.offline --help
python -m trishul.offline --root PATH --config SETTINGS.json --scenario STEPS.jsonl
python -m night_backtester.cli run --work-dir PATH --target 1
```

The offline launcher expects provisioned `risk.sqlite` and `registry.sqlite`
under the fixture root and reconstructs `features.sqlite` on first use.
`OfflineSettings` identifies offline accounts, trust, reviewers, frozen
fixture strategy bindings and the injected start time. Bindings require the
expected V11 configuration digest and approval in the existing registry.
`MarketStep` forwards an aligned completed bar and optional, manually supplied
`PolicyAdmission` per emitted signal. `FillStep` advances an already authorized
fixture order. The scenario has a bounded file size and step count. Reviewed
Guardian reductions retain their existing typed APIs and approval requirements.

Optional settings enable a local notification outbox, a separate research
process and the read-only Dashboard. Use `--watch` to keep the observers up.
The dashboard binds to loopback and reads an externally supplied
`TRISHUL_DASHBOARD_TOKEN`. The credential is scoped to configured display
aliases. The fixture's time advances from scenario steps. Stop intake first on
shutdown. Reconciliation and separately reviewed protection retain their
existing paths. Unknown effects need their original evidence.

### Operating scope and limitations

Notification retry state is fenced by an expiring SQLite claim. The worker
records a stable recipient attempt before calling the provider, persists results
per recipient, retries only due failures within the configured bounds and
explicitly dead-letters an unknown effect. P0 has finite reserved headroom.
The external provider idempotency and delivery reconciliation gate remains open.

The launcher supports the configured V11 fixture strategy family and
provisioned offline stores. It performs no live data discovery or automatic
strategy promotion. Research uses synthetic local datasets. The Dashboard
publishes bounded scoped execution and notification observations and local
research status. Production SLOs, host resource contention, legacy and
mixed-version migration, physical durability, venue/data authentication,
external notifications and production acceptance remain out of scope. P7.7
capacity and latency acceptance remain open.

Use the [integration plan](docs/INTEGRATION_PLAN_PRS_18_24.md) for source pins
and the [project status](docs/PROJECT_STATUS.md) for executed checks and remaining
gates. Roll back the baseline as a wheel plus a compatible fixture
store copy and reconcile outstanding original effects before resuming. The
frozen branches remain reproducible review anchors.

## Notification Delivery (independent workstream)

Branch `feature/notification-delivery`, baseline `eb60f49` (origin/main reviewed consolidated baseline), worktree
`C:\Users\motwa\Downloads\TradingProjects\TRISHUL-V2-notification-delivery`. Implements three missing external delivery providers — Telegram Bot API, SMTP email, generic HTTPS webhook —
reusing the existing Notification System (contracts, ports, NotificationManager, DeliveryError hierarchy, CredentialResolver). No new manager, database, retry scheduler, event bus, or
reporting engine; existing NotificationManager defaults unchanged; external providers disabled by default, explicitly configured and enabled.

Changed files:
- Modified: `src/trishul/notification_system/providers/__init__.py`
- New: `src/trishul/notification_system/providers/config.py`, `telegram.py`, `smtp_email.py`, `webhook.py`
- New: `tests/unit/notification_system/test_external_providers.py` (72 tests)
- New docs: `docs/notifications/NOTIFICATION_CAPABILITY_AUDIT.md`, `NOTIFICATION_REUSE_MATRIX.md`,
  `NOTIFICATION_PROVIDER_IMPLEMENTATION_PLAN.md`, `NOTIFICATION_DELIVERY_AND_RECOVERY_CONTRACT.md`,
  `NOTIFICATION_CONFIGURATION_INTERFACE.md`, `NOTIFICATION_PROVIDER_QUALIFICATION.md`,
  `NOTIFICATION_EXTERNAL_TEST_PLAN.md`, `docs/notifications/evidence/`
- Updated: `docs/PROJECT_STATUS.md`, `HANDOFF.md` (this section)

Verification (Python 3.14.10, venv .venv\Scripts\python.exe, PYTHONPATH=src, VIRTUAL_ENV unset):
- `pytest tests/unit/notification_system/` → 179 passed
- `pytest tests/unit/notification_system/test_external_providers.py` → 72 passed
- `ruff check` → 0 issues
- `mypy --strict --python-version 3.14 src/trishul/notification_system/providers/` → no issues

Stdlib only for network; no new dependencies; no real external delivery; no real credentials (synthetic fixtures/references only); offline mocks default. No push or merge; other worktrees
(Codex Phase 7.7, Dashboard Management) untouched; Trishul and ROLEX preserved. Local checkpoint commits per stage A1–A6 on `feature/notification-delivery`; review ZIP
`TRISHUL_V2_Notification_Delivery_Review.zip` prepared with SHA-256 manifest. Stop at offline implementation review gate; no phase promotion.

External notification idempotency and uncertain-effect reconciliation remain open acceptance gates inherited from the baseline.

### Notification Delivery Independent Review Remediation

Independent review of `TRISHUL_V2_Notification_Delivery_Review.zip` identified findings ND-F01 through ND-F13. All mandatory corrections applied on branch `feature/notification-delivery`, previous HEAD `9083210`, baseline `eb60f49`. All existing commits, providers, and the approved architecture preserved — no rebuild of the notification system.

Corrections applied:

- ND-F01 SMTP TLS enforcement: EHLO + verified TLS negotiation before auth/transmission; failed EHLO and missing STARTTLS rejected; identical protection in health checks; no plaintext fallback.
- ND-F02 Truthful SMTP outcomes: MAIL FROM / RCPT TO / final DATA response tuples explicitly inspected; rejected final DATA never returns success.
- ND-F03 HTTP uncertain dispatch: connection establishment separated from transmission; dispatch marked potentially started before any operation that might transmit bytes; timeout during endheaders() treated as ambiguous.
- ND-F04 Accepted webhook responses: no automatic retry of ambiguous effects; generic 5xx not treated as proven non-delivery; confirmed 2xx acceptance preserved.
- ND-F05 Credential redaction: no raw response bodies, exception text, or redirect URLs retained in evidence; safe structured diagnostics only.
- ND-F06 Delivery accounting: each confirmed delivery counted exactly once; counters and health state protected under concurrency.
- ND-F07/F08 Webhook destination security: globally routable validated addresses only; original hostname/cert/SNI preserved when connecting to validated IP; no unchecked DNS resolution; no redirects, unsafe overrides, or TLS bypass.
- ND-F09 Stable delivery identity: ALL THREE providers bind identity to notification ID + provider + destination + durable attempt; provider-generated message IDs are result evidence only.
- ND-F10 Credential lifecycle: credentials resolved at authorized delivery time; call-local variables only; no second credential store; replacement/revocation verified.
- ND-F11 Resource bounds: no `asyncio.wait_for`/`timeout` around `asyncio.to_thread` for dispatch termination; bounded network ops, bounded concurrency, durable ownership of uncertain effects.
- ND-F12 Safe health monitoring: no routine webhook POST health probes; transport-level health only; test notifications require explicit authorization.
- ND-F13 Routing and configuration enforcement: provider enablement and destination authorization enforced at trusted boundary; mismatched provider/destination rejected before dispatch.

Manager-level verification: existing NotificationManager, durable outbox, dispatch, and retry inspected and tested. Unknown effects remain unknown through dispatch, claim recovery, cancellation, restart, and concurrent worker claims. No parallel infrastructure created.

Verification (Python 3.14.11, venv `.venv314\Scripts\python.exe`, PYTHONPATH=src, VIRTUAL_ENV unset):
- `pytest tests/unit/notification_system/ tests/integration/notification_system/` → 232 passed
- `ruff check` → 0 issues
- `mypy --strict --python-version 3.14 src/trishul/notification_system/providers/` → no issues
- `pip check` → no broken requirements

Constraints: no real external delivery; no real credentials (synthetic fixtures only); no new dependencies; no dependency installs; no push or merge; other worktrees untouched; Trishul and ROLEX preserved. Review ZIP regenerated with SHA-256 manifest. Stop at corrected offline implementation review gate; no phase promotion.

### Notification Delivery Final Independent Review Remediation (ND-R01 through ND-R11)

A second independent review of the corrected provider source reproduced additional defects (ND-R01 through ND-R11) against the ND-F-remediated code. All 11 findings were reproduced with failing behavioral tests, root-caused, corrected, and verified with passing-after tests. No notification architecture was rebuilt; no second manager, database, retry scheduler, event bus, or credential store was created.

Final HEAD: `ded637b` (12 commits on `feature/notification-delivery`, baseline `eb60f49`).

Findings remediated:

- ND-R01 (CRITICAL) Invalid webhook HTTPS connection construction: `HTTPSConnection` constructed with hostname only (no unsupported `server_hostname` kwarg on CPython 3.14.11); connects directly to validated IP; hostname preserved for SNI/cert verification; no redirects; TLS verification via `ssl.create_default_context()`.
- ND-R02 (CRITICAL) SMTP final DATA rejection reported as success: `server.data()` return code inspected; 2xx=success, 4xx=retryable unavailable, 5xx=definitive delivery error; timeout=unknown (not retried).
- ND-R03 (CRITICAL) Ambiguous HTTP outcomes remain retryable: generic HTTP 5xx → `RuntimeError` unknown (not `ProviderUnavailableError` retryable); unknown effects never auto-retry; applies to webhook and Telegram.
- ND-R04 (HIGH) Destination authorization bypass: webhook recipient hostname must match configured endpoint hostname; mismatch → `ProviderConfigurationError` before dispatch; audited for Telegram and SMTP.
- ND-R05 (HIGH) Incomplete webhook IP security validation: `ipaddress`-based canonical classification; rejects loopback/private/link-local/multicast/reserved/unspecified; normalizes IPv4-mapped IPv6; connects only to validated IP.
- ND-R06 (HIGH) Confirmed HTTP acceptance lost during body reading: 2xx status captured before body read; acceptance preserved even if body read fails.
- ND-R07 (HIGH) Incomplete credential and diagnostic redaction: no raw response bodies, exception text, or credential-bearing URLs in evidence; `Retry-After` parsed into bounded safe values; exceptions sanitized.
- ND-R08 (HIGH) Resource bounds and cancellation ownership: no `asyncio.wait_for`/`timeout` around `asyncio.to_thread`; bounded per-operation and total duration; bounded concurrency; durable ownership of uncertain effects; no overlapping retries.
- ND-R09 (HIGH) Unbounded Telegram response reads: `response.read(max+1)` bounded reads in `_send_sync` and `_get_me_sync`; equivalent limits audited for SMTP and webhook.
- ND-R10 (MEDIUM) Delivery accounting double count: `_unknowns` separate from `_failures` in all three providers; exactly-once counting under concurrency.
- ND-R11 (MEDIUM) Incomplete review package and commit provenance: `providers/credentials.py` force-added to git (source file matched `.gitignore` `credentials.*`); complete commit ancestry recorded through HEAD `ded637b`.

Verification (Python 3.14.11, venv `.venv314\Scripts\python.exe`, PYTHONPATH=src, VIRTUAL_ENV unset):
- `pytest tests/unit/notification_system/ tests/integration/notification_system/` → 232 passed
- `pytest tests/unit/notification_system/test_external_providers.py` → 109 passed
- `ruff check` → 0 issues
- `ruff format --check` → 10 files formatted
- `mypy --strict --python-version 3.14 src/trishul/notification_system/providers/` → no issues
- `pip check` → no broken requirements

Constraints: no real external delivery; no real credentials (synthetic fixtures only); no new dependencies; no dependency installs; no push or merge; other worktrees untouched (Codex Phase 7.7, Dashboard Management); Trishul and ROLEX preserved. Review ZIP `TRISHUL_V2_Notification_Delivery_Review.zip` regenerated with SHA-256 manifest (not committed). Stop at corrected independent offline implementation review gate; no phase promotion. Production readiness not claimed.

External notification idempotency and uncertain-effect reconciliation remain open acceptance gates inherited from the baseline.

### ND-V01–V10 final qualification: blocked audit checkpoint (2026-12-26)

The owner-authorized final Notification Delivery qualification reproduced
ND-V01–V09 against requested checkpoint
`5e7c7171a689935d86a39d0c5cadc85cee8892bb`. **Implementation stopped at ND-V09's
explicit architecture/governance blocker rule. No application source changed.**
This entry supersedes earlier blanket remediation statements while preserving
their historical evidence.

Read `docs/notifications/NOTIFICATION_FINAL_INDEPENDENT_AUDIT.md` and
`NOTIFICATION_ND_V01_V10_REMEDIATION_REPORT.md`; proposed decision:
`ND_ADR_001_BLOCKING_WORKER_LIFECYCLE_PROPOSAL.md` (v1, not approved).
New qualification tests retain native HTTP connection/response implementation
with synthetic sockets, plus actual manager/routing/dispatch/SQLite ownership.

Actual results: new safety counterexamples **17 failed, 2 passed**; existing
notification unit/integration **216/16 passed**; offline launcher regression
**9 passed**. Strict package-wide mypy, Ruff, formatting and pip check passed.
CPython 3.14.11 and worktree import provenance verified; locked environment
**failed (19/24 match)**. Raw results and failed initial harness/import attempts
are retained under `docs/notifications/evidence/nd-v-gate/`. No passing-after
remediation evidence exists; no skips or xfails hide open safety assertions.

The timeout test finalizes a durable claim while its worker can send; after
cancellation and expired-claim recovery the original worker can transmit late.
Recovery correctly avoids a second automatic submission, but cannot stop the
old socket operation. Waiting for the thread alone does not establish a hard
total DNS/resolver/network deadline. Owner lifecycle/quiescence/termination
decision and environment reconciliation precede resumed implementation.

The regenerated review ZIP is a **blocked audit**, not corrected implementation
acceptance. It contains full notification contracts/ports/providers/services,
tests, reports, raw evidence, ancestry/diffs, provenance and SHA-256 manifest.
Prior review archive and commit history are preserved. The final delivery and
archive provenance identify exact local commit SHAs and archive digest. No push,
merge, external delivery, other worktree change or phase promotion.

### ND-ADR-001 v2 corrected offline candidate (2026-12-26)

Owner selected Alternative 3 from the earlier blocked gate. Decision:
`edc338f883333ae980295b742d34debb6efd2240`; implementation/evidence:
`6942c5ccb0701d593c0757fb793385c2dfd4dc33`. All earlier commits, original
counterexamples and raw review evidence are preserved. Final report HEAD and
archive digest are recorded by final delivery and ZIP provenance.

Read `docs/notifications/NOTIFICATION_FINAL_QUALIFICATION_MATRIX.md`,
`NOTIFICATION_WORKER_LIFECYCLE_IMPLEMENTATION_REPORT.md`, the updated delivery/
recovery contract, provider qualification and ND-V01–V10 remediation report.
They supersede historical qualification/blocked conclusions for this candidate.

Actual results on dedicated CPython 3.14.11: **513 passed** across the full
notification unit/integration and new qualification cases; **9 application
regressions passed**; no skipped/xfail cases in this Windows run. Exact original
source plus unchanged historical assertions reproduce **17 failed, 2 passed**.
Strict package-wide mypy (38 source files), Ruff/format and pip check pass.
Dependency inventory is **24/24 locked distributions**, synchronized from
existing local artifacts without changing uv.lock/pyproject or shared environments.
Installed wheel source hashes and an actual contained child process also pass;
raw commands, failures and before/after evidence are in `evidence/nd-v-final/`.

External operations require a persisted exact attempt/claim binding, owned
containment, a live guard and permission before credentials/DNS/network. A total
monotonic watchdog initiates termination. Ownership remains held until confirmed
quiescence; unconfirmed termination quarantines capacity and reports blocked,
including through a restarted manager's health view. Unknown effects never
auto-retry. Confirmed acceptance survives cleanup and lost persistence ACKs.
Immediate/retry/batch paths reuse existing SQLite authority; public unmanaged
external submission and in-memory external fallback fail closed. Health probes
are isolated, bounded and nonmutating. Financial/protective paths are unchanged.

Windows synthetic lifecycle, actual termination, guarded recovery and listed
provider gates pass. **Linux runtime remains open/not run**. Operational DM-1
process transfer remains open; unsupported resolver transfer fails closed and
the existing resolve protocol/DM-1 worktree/native store were not changed.
Mixed-version active-store migration, real providers, physical durability,
host load/isolation and production remain open. Never mix old writers or legacy
active external attempts with this ownership protocol without separate review.

Review ZIP includes complete notification source/contracts/ports/services,
tests, reports, raw evidence, ancestry/inventories/diffs and verified SHA-256
manifest. Both prior ZIPs remain separate preserved files. Keys, databases,
environments, build caches and historical datasets are excluded. Packaging checks
each notification member against installed-wheel qualification hashes.

Stop at independent owner **offline implementation review**. No push, merge,
real notification, broker/trading action, native-store mutation, other worktree
change or phase promotion. No external exactly-once, physical termination
deadline or production-readiness claim.

### Notification Delivery final offline freeze — owner accepted (2026-12-26)

**Windows offline implementation accepted — operational integration pending**.
The owner accepted the independently reviewed Windows scope at
`07a335875617c3d538aecca624b9acb6118da95a`, branch
`feature/notification-delivery`. That exact branch/HEAD and the absence of
tracked modifications were verified before this documentation-only freeze.
The single local freeze commit updates this handoff, `docs/PROJECT_STATUS.md`
and [the final freeze report](docs/notifications/NOTIFICATION_DELIVERY_FINAL_FREEZE_REPORT.md).
It does not change the accepted implementation pin.

Accepted existing evidence: **513 notification tests**, **9 application
regressions**, CPython **3.14.11**, exact locked dependencies **24/24**, passed
installed-wheel verification, strict mypy, Ruff/formatting and pip check.
Raw evidence remains under `docs/notifications/evidence/nd-v-final/`.
No suites or qualification checks were rerun for the freeze. Earlier candidate/
pending-review wording is historical; this owner acceptance supersedes it only
for the tested Windows offline implementation scope.

Operational gates remain explicitly **open**: Linux runtime qualification;
shared DM-1 credential service integration; Dashboard Management and System
Launcher integration; existing database migration and mixed-version
compatibility; separately authorized external delivery qualification; physical
durability, operational workload and production qualification. The freeze report
states the integration evidence needed. None is automatically authorized.

All commits, source, tests, historical counterexamples, raw evidence and review
artifacts are preserved. Existing `.qualification/`, previous ZIPs, current ZIP
and checksum sidecar remain untracked and untouched. The current ZIP retains
its accepted implementation provenance; no freeze-time archive regeneration.
No product changes, dependencies, real credentials/deliveries, active database
changes, push, merge or production/phase promotion. Independent workstreams,
TRISHUL, ROLEX and frozen V11 remain unchanged. Notification Delivery is frozen;
stop this session after reporting the local freeze commit and status.
