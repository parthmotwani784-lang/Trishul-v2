# Notification Delivery final qualification matrix

Date: 2026-12-26. Candidate: ND-ADR-001 v2. Gate: **corrected independent offline
implementation review**, requiring owner acceptance. Starting checkpoint
`f25c96bc51dfd5355e70066eb1434b7989715e73`; original audited source `5e7c717`.
The final exact commit is recorded in the review ZIP's `review/provenance.json`,
complete ancestry and cumulative/per-commit diffs. No push or merge.

## Gates

| Gate | Actual disposition | Evidence / limits |
|---|---|---|
| Worker lifecycle | **PASS for tested Windows synthetic scope** | Binding, READY/PERMIT, input correlation, admission, cancellation, shutdown and denied unmanaged submission |
| Termination | **PASS for tested Windows scope** | Actual contained subprocess exit; abrupt parent death; injected termination refusal quarantines/blocks; no physical deadline guarantee |
| Durable recovery | **PASS for tested Windows disposable SQLite scope** | Competing managers, live guard at lease expiry, exact-token rejection, parent crash/restart, original unknown not resent, monotonic acceptance |
| Dependency environment | **PASS** | CPython 3.14.11; exact 24/24 locked distributions; unchanged uv.lock/pyproject; local artifacts only; pip check |
| Installed wheel | **PASS for reported import/hash/process checks** | Every notification source file matches installed wheel; real contained disabled-health child exits; no source PYTHONPATH or external traffic |
| Provider correctness | **PASS for listed offline matrices** | Actual providers, native HTTP/SMTP, canonical destinations, all-provider filters, acknowledgement and accounting checks; no real server delivery |
| Linux runtime | **OPEN / NOT RUN** | Implementation exists; no local Linux kernel/process/TLS/wheel proof |
| Operational DM-1 adapter | **OPEN** | Resolve protocol retained; only scoped synthetic resolver transfer is qualified; other transfer fails closed; DM-1 unchanged |
| Mixed-version/legacy active-store migration | **OPEN / NOT AUTHORIZED** | No active store changed; old writers cannot be mixed with this ownership protocol |
| Physical durability, deployment isolation/load, production | **OPEN** | No power-loss proof, production quota/SLO, real provider or production-readiness claim |

## ND-V01–V10 source and test mapping

All source references are under `src/trishul/notification_system/`. Tests below
are under `tests/qualification/notification_system/` unless stated otherwise.

| Finding | Corrected behavior / owning source | Passing-after evidence |
|---|---|---|
| ND-V01 | `providers/webhook.py`: ASCII DNS syntax separate from literal classification; DNS runs within permission/budget; every answer checked, then exact validated IP pinned | `test_provider_corrections.py`: real DNS-host/native connection, public IPv6 pinning, mixed unsafe/malformed DNS rejection; `test_native_tls.py` |
| ND-V02 | `providers/external.py`: P0 highest/P4 lowest; provider and recipient priority/category/enabled/type checks; trusted dispatcher reroutes each claim | 75 provider priority cells; all 44 categories across all three providers; P0 Guardian events through manager; existing route tests retained |
| ND-V03 | `providers/webhook.py`: acceptance at native response-header boundary; no unnecessary success-body read; independent fenced acceptance | Body timeout/reset/malformed cases; real worker blocked cleanup; committed acceptance followed by lost callback ACK; no automatic replay |
| ND-V04 | `_parse_endpoint` and raw authorization compare full canonical host, default/explicit port and exact path/query; userinfo/fragments/control characters rejected; mismatches precede delivery credential retrieval | Scheme/port/path/query/userinfo/fragment cases; invalid 0/65536 ports; raw before-credential assertion; legitimate multi-recipient managed dispatch |
| ND-V05 | Global-unicast IP policy plus explicit special-use exclusions, mapped IPv6 normalization; all DNS answers validated; native verified TLS/SNI/pinning; partial sockets closed | Documentation/multicast/private/mapped/NAT64/special-use cases; native IPv4/IPv6 pinning; actual TLS handshake and certificate-host mismatch over local socketpair; partial-socket failure |
| ND-V06 | `providers/external.py`, worker bootstrap and resolver snapshot: fixed exceptions without raw chain/error objects; scoped private input; closed output evidence; child logging suppressed; bounded retry metadata | Synthetic short/encoded/URL canaries, traceback/context/original-error/metric assertions; existing redaction and credential-revocation tests; input/output whitelist and private argv/env implementation review |
| ND-V07 | `providers/telegram.py`: exact `ok is True`, positive non-bool message ID, integer chat ID and intended ID/username correlation before acceptance | Missing result, nonpositive/bool ID, mismatched chat, malformed JSON; native correlated Telegram controls and real managed process delivery |
| ND-V08 | Parent owns worker terminal accounting after exact-token once-only finish; raw protocol unit wrapper separately owns child-local unit counts; unknowns exposed distinctly; stale results denied | Concurrent 503 tests, existing concurrent/success/failure/rate-limit counters; managed success, timeout/lost ACK, cancellation/quarantine and stale-token checks |
| ND-V09 | `contracts/worker.py`, OS ownership, supervisor/child, dispatcher and existing SQLite worker records: permission only after intent+ownership; termination/guarded recovery; no thread bypass | `test_process_boundary.py`, `test_managed_process_delivery.py`; listed Windows fault cases; Linux runtime remains open |
| ND-V10 | Historical assertions/source preserved; corrected equivalents and complete packages added; truthful provenance and counts | Raw before/after, exact wheel/import/dependency evidence, full notification source/contracts/ports/services, changed-file inventories, diffs, SHA-256 manifest |

## Process/fault coverage

| Required case | Executed test / result scope |
|---|---|
| Cancellation before permission/transmission | Denied-permission process control; cancelled-before-drain manager has no worker/attempt |
| Cancellation during operation | Actual partial native transmission cancellation confirms worker exit; blocked ACK + manager shutdown |
| Credential/DNS/connect/TLS/send/ACK deadline | Six actual-worker stages in `test_deadlines_terminate_before_durable_ownership_release` |
| Accepted then cleanup failure | Pure operation and actual native webhook blocked-close tests |
| Lost ACK / uncertain external effect | ACK-stage worker termination; original pending becomes unknown; no second attempt |
| Competing workers / expired lease while alive | Existing claim tests plus `test_live_guard_blocks_expired_lease_recovery_and_shutdown_terminates` |
| Stale operation identity / token | Wrong IPC binding; exact-token prepare/permit/accept/finish rejection |
| Actual process termination | Owned-process exit/guard quiescence assertions |
| Abrupt parent termination and restart | Separate supervisor process killed while native send is blocked; original child guard becomes quiescent; recovered original attempt is unknown, not resent |
| Startup fault / interrupted IPC | Injected spawn failure; actual worker exits before reply |
| Termination refusal | Injected Windows Job Object termination failure; live guard retained; service blocked; no new admission; test cleans up only its owned process |
| Bounded worker admission | Single-slot saturation test; existing SQLite atomic reservation/capacity implementation |
| Immediate/retry/priority batch | Three real manager entry-point tests; one durable attempt and no replay |
| Legitimate recipients | Existing Telegram/SMTP multi-recipient assertions plus two distinct managed Telegram workers |
| Nonmutating health | Actual isolated webhook TLS-only fixture; blocked TLS probe keeps event loop responsive and terminates; no send or delivered metric |
| Real TLS verification | Existing local Git OpenSSL generates ephemeral fixture certificate; actual socketpair handshake accepts correct name and rejects wrong name; no external requests or retained key |

## Counts and reproducibility

Final raw evidence is in `docs/notifications/evidence/nd-v-final/`:

- `pytest-corrected-full.txt`: full existing unit/integration suites plus corrected
  protocol, OS/process, manager/recovery and native TLS tests. The raw log gives
  **513 passed, zero failed/skipped/xfail**: 232 existing notification tests,
  247 corrected provider matrix cases, 11 process-boundary cases, 21 managed
  process/provider/recovery cases and 2 real offline TLS cases.
- `pytest-application.txt`: nine existing offline application regressions.
- `historical-unchanged-counterexamples.txt`: exact original source and unchanged
  test file reproduce **17 failed, 2 passed**, expected failing-before evidence.
- `mypy-complete.txt`: complete notification package, strict, 38 source files.
- `ruff-complete.txt`, `ruff-format-complete.txt`, `pip-check.txt`: actual checks.
- `provenance.json`: exact interpreter/executable, nine owning import paths,
  lock hash, all 24 locked distributions and installed project version.
- `wheel-build.txt`, `wheel-install.txt`, `installed-wheel.txt`: local no-index
  build/install, artifact SHA-256, installed module hashes and contained process.
- `environment-sync.txt`, `DEVELOPMENT_ATTEMPTS.md`: exact authorized local
  synchronization and intermediate failure accounting.

Run `python scripts/qualify_notification_final.py historical`, `source`, and
`wheel` in the dedicated environment. Historical mode exports the old source
into a disposable directory; it does not reset/rebase this worktree. Source mode
does not run the old thread harness against the new public authorization API.
The unchanged original file and before logs remain preserved. Test fixture keys
for native TLS are generated only in pytest temporary directories and excluded
from the review archive. No real credentials or active database are involved.

## Historical harness mapping and fixture corrections

The original DNS test expected constructor-time IP resolution. Resolution now
occurs only inside the authorized worker budget; its corrected equivalent proves
the same accepted DNS destination, native pinned socket, SNI and Host identity.
The original two thread-barrier lifecycle tests cannot cross a spawned process;
actual process barriers, termination and parent-crash recovery are stronger
equivalents of their no-late-unowned-transmission invariant. Public `deliver`
now denies an unmanaged submission, so its original direct protocol controls
map to private raw protocol tests plus actual managed process controls.

The 109 original provider test methods remain. Their module-local fixture calls
private raw operations rather than bypassing the new public authorization path.
Synthetic Telegram targets were made valid `@username` targets and success
responses now contain actual chat correlation. Stable IDs still bind the same
notification/provider/destination/attempt, with the existing identity-character
sanitization asserted. The fixture that treated a documentation IP as public now
uses a public literal; rejection of documentation IPs is independently tested.
An assertion requiring a credential reference in an exception was strengthened
to require its absence. No insecure acknowledgement, unsafe endpoint or leaked
credential is accepted as successful qualification. Git retains every prior
fixture/assertion and the original failing counterexample file is unchanged.
