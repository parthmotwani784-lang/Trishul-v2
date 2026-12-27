# DM-3 implementation and qualification plan v1

Status: **PROPOSED — stop for owner approval before implementation**.
This document plans work; file names, tests and acceptance criteria below do not
claim those files exist or tests passed. No product code, listener, credentials,
dependency changes, active databases or module delegates are created by design.

Companions: [API design](DM3_MANAGEMENT_API_DESIGN.md),
[endpoint matrix](DM3_ENDPOINT_AND_AUTHORIZATION_MATRIX.md),
[HTTPS/session security](DM3_HTTPS_SESSION_AND_REQUEST_SECURITY.md),
[recovery/threat model](DM3_RECOVERY_AND_THREAT_MODEL.md).

## 1. Baseline and approval contract

Freeze: `5f6f411c6fc47bc952d2520f9f0be9c538658afd` on
`feature/dashboard-configuration-management`, baseline ancestor
`eb60f493d304a03419e8dfd3364adc8162a50f59`. DM-1/DM-2 are independently qualified
offline foundations, not production. Preserve every commit, prior ZIP, raw
source/wheel result and historical failure. No reset/rebase, push or merge.

The current task's acceptance is five internally consistent design documents,
actual interface provenance, explicit security decisions, complete endpoint
mapping, implementation/test inventory, documented unavailable capabilities and
a verified SHA-256 review ZIP. It is **not** DM-3 implementation acceptance.

No `superpowers:brainstorming` or planning skill/tool is available in this session.
The design uses source inspection, a decision ledger, threat mapping and staged
acceptance planning. No unavailable skill or delegated agent is claimed used.

### Design decisions requiring owner ratification

| ID | Proposed choice | Alternative considered / rationale / gate |
|---|---|---|
| D3-01 | Approach B separate process/auth/TLS, frozen stores reused | Shared monitoring mutator rejected; preserves 405 boundary and no PR #30 merge |
| D3-02 | Exact IPv4 `https://127.0.0.1:P`, mandatory validated port | Wildcard/auto-port/alias fallback rejected; deployment chooses P explicitly |
| D3-03 | External private CA + leaf; manual dedicated-browser-profile trust | Auto OS CA import, error bypass and TOFU rejected. CA tooling/profile support is an operational setup gate |
| D3-04 | Opaque server-side sessions; high-entropy independent login verifier | No monitoring Basic auth, weak human password, JWT or implicit owner grant |
| D3-05 | Session synchronizer token in custom header; exact Origin; deny CORS | Double-submit/URL tokens and HTTP monitoring cross-origin secret entry rejected |
| D3-06 | Auxiliary security/transport journal, no domain payloads | Reusing config DB internals or creating parallel config/secret storage rejected |
| D3-07 | Exact preconditions plus exclusive single-writer management facade | Desired-version-only HTTP check is insufficient for same-version lifecycle races. Multiwriter integration remains gated |
| D3-08 | Strict bounded stdlib TLS acceptor/HTTP subset for offline candidate | No new dependencies or production-hardening claim. Operational server/parser selection needs later review |
| D3-09 | Named commands; missing shared reads/rollback prep/delegates unavailable | Private SQLite access, generic transitions and synthetic operational authority rejected |
| D3-10 | Unknown effects held; no automatic retry after timeout/restart | Availability sacrificed rather than fabricate non-application or handover |

These are a versioned proposed DM-3 decision record within the design package,
not changes to the master blueprint or approved architecture register. Owner
approval must explicitly cover the selected authentication/journal/TLS design
before dependent code. There is no inferred installation or operational approval.

## 2. Exact prospective file inventory

All product and test paths in this section are **planned new files** after design
approval. Keep HTTP authentication separate from internal financial and credential
authority. Do not modify frozen `configuration/`, `credentials/`, shared DM
contracts or monitoring sources unless a reproduced defect is separately reviewed.

| Proposed new file | Responsibility / dependencies |
|---|---|
| `src/trishul/management_api/__init__.py` | Inert public API; no listeners/reads/threads at import |
| `src/trishul/management_api/contracts.py` | Strict versioned DTOs from API/matrix; secret input excluded from repr/serialization; response allowlists |
| `src/trishul/management_api/settings.py` | Validated loopback/port/TLS paths, bounds, offline-only mode; no secrets/environment fallback |
| `src/trishul/management_api/principals.py` | Explicit scope/account/module/purpose grant algebra; independent principal repository port |
| `src/trishul/management_api/sessions.py` | Opaque preauth/auth sessions, revocation/epoch/timeouts, synchronizer CSRF, throttling |
| `src/trishul/management_api/authority_ports.py` | Internal credential context, approval, lookup-only application and protection ports; unavailable-by-default adapters; no financial verdict invention |
| `src/trishul/management_api/security_store.py` | Auxiliary schema/migration, grants/verifiers/handle mapping/request intent/redacted receipt/security audit; no domain config/secret persistence |
| `src/trishul/management_api/receipts.py` | Idempotency canonicalization, keyed comparison, durable dispatch claim, unknown holds and redacted status |
| `src/trishul/management_api/resources.py` | Trusted ownership handle index and bounded authorized read projections; opaque cursors |
| `src/trishul/management_api/commands.py` | Fixed typed command-to-shared-service mapping; per-resource lane, ETag and dispatch checks, no copied lifecycle graph |
| `src/trishul/management_api/routes.py` | Allowlisted method/template/scope/DTO/handler registry; G/F routes unavailable or absent as matrix states |
| `src/trishul/management_api/tls.py` | Asset load/verified self-test, TLS settings, exact IP/origin, certificate epoch/readiness/rotation staging |
| `src/trishul/management_api/http.py` | Bounded TLS acceptor, strict framing/parser, Host/Origin/CORS/content-type admission, safe error/response headers |
| `src/trishul/management_api/service.py` | Composition root requiring all explicit ports, service OS lock, bounded startup/shutdown and readiness; no default live fixture fallback |
| `src/trishul/management_api/__main__.py` | Explicit offline CLI, config validation and controlled lifecycle; never auto-start on import, no actual launcher control |
| `tests/unit/management_api/conftest.py` | Disposable security/config/credential DBs, injected synthetic authorities and clocks; no real accounts |
| `tests/unit/management_api/test_contracts.py` | Strict DTO/secret-field/output schema tests |
| `tests/unit/management_api/test_principals.py` | Scope composition, account/module/purpose isolation, no bearer-by-ID |
| `tests/unit/management_api/test_sessions.py` | Preauth/login/reauth/expiry/revocation/fixation/grant-epoch/limits |
| `tests/unit/management_api/test_requests.py` | Host/Origin/CSRF/CORS/routing/framing/body bounds without actual socket requirement |
| `tests/unit/management_api/test_commands.py` | Shared writer mapping and refusal/positive controls; every named route, no generic fallback |
| `tests/unit/management_api/test_receipts.py` | Same/conflicting key, secret equality tags, journal limits and grant recheck |
| `tests/unit/management_api/test_account_isolation.py` | Prelookup scope, list/cursor/aggregate isolation and global alias collision redaction |
| `tests/unit/management_api/test_redaction.py` | Errors/logs/audit/status/output secret canaries; no input echoes |
| `tests/unit/management_api/test_security_store.py` | Auxiliary migration failure, transactions, corruption, cardinality and handle ownership |
| `tests/integration/management_api/test_https.py` | Disposable loopback TLS with explicit test CA; wrong-host/trust/expiry/version/rotation cases |
| `tests/integration/management_api/test_transport_bounds.py` | Slow/oversized/malformed raw requests, connection/worker caps, shutdown |
| `tests/integration/management_api/test_recovery.py` | Real child-process termination around journal/DM boundaries; no power-loss claim |
| `tests/integration/management_api/test_installed.py` | Actual wheel/import provenance, inert imports, installed typed API and selected end-to-end fixtures |
| `docs/runbooks/DM3_OFFLINE_SETUP_AND_RECOVERY.md` | Later accepted offline fixture setup, no operational CA/OS install automation |
| `scripts/qualify_dm3.py` | Later bounded source/installed-wheel commands, exact runtime/pins/raw result/manifest capture |

No planned edits to `pyproject.toml`, `uv.lock`, `.python-version`, frozen modules
or current shared-store schema. Setuptools already discovers subpackages under
`src`; prove inclusion in a wheel instead of assuming it. New package has no
dependencies on dashboard frontend or other modules' private stores. Auxiliary
auth/receipt migrations are internal to DM-3, not DM-2 schema migration.

The 15 source files are a responsibility inventory, not permission to implement
all future routes. Avoid artificial framework abstraction; if a file is combined
for reviewability, amend the inventory before coding rather than silently adding
unplanned modules. The minimal standalone client needed by HTTPS tests is a test
fixture, not a DM-4 management UI or production browser launcher.

## 3. Internal authority interface requirements

| Proposed port | Input / positive result | Must never do |
|---|---|---|
| PrincipalRepository | Verified login verifier, grant epoch and explicit sets | Import monitoring CredentialStore or accept requested scopes from login JSON |
| CredentialContextIssuer | Verified CommandContext, exact DM-1 capability/account/purpose → genuine short-lived context | Set unresolved protection from caller fields or recycle a generic fence |
| ApprovalAuthorityPort | Scoped reviewer decision, exact record/version/digest + server operation → genuine ApprovalEvidence or refusal | Treat browser evidence ID/approve=true as sufficient or publish risk policy |
| ApplicationDelegatePort | Frozen configured delegate for exact module/apply path | Let browser choose delegate, applied_version or venue |
| ApplicationLookupPort | Original immutable intent → genuine original receipt/unknown | Invoke external apply during lookup or reconstruct lost issuer identity |
| ProtectionAuthorityPort | Original rotation/revoke operation, current authoritative consumer/protection evidence → genuine positive/negative evidence | Promote genuine negative safety verdict to authorization |
| CredentialReadPort | Owned reference/operation → redacted shared metadata | Expose provider target or resolve secret for browser |

Only fixture implementations backed by the actual trusted synthetic instances are
allowed during DM-3 implementation. Production implementations and operational
module delegates remain DM-6/separate authorization. Evidence never traverses
public JSON DTOs. Grant rechecks happen under command admission and immediately
before dispatch. Shared services still verify evidence independently.

## 4. Staged implementation after explicit approval

1. Confirm clean checkpoint, unchanged foundation file hashes and exact interpreter.
   Record approved D3 decisions and route subset. Install nothing automatically.
2. Implement pure DTOs/grants/route metadata and unavailable authority ports. Add
   inert-import, strict input, principal isolation and redaction tests first.
3. Implement memory sessions/CSRF and bounded auth limits. Add independent-token,
   login-CSRF, revocation and grant-epoch tests. No actual login secrets.
4. Implement auxiliary journal, resource ownership and fixed command facade over
   existing public interfaces, including fail-closed G routes. Add idempotency,
   precondition, credential safety and original-intent tests. No domain migrations.
5. Add TLS/parser/service envelope and disposable TLS fixture tests. No trust-store
   import, real network provider or insecure test bypass. Validate every bound.
6. Add real-process interruption tests at transport/domain boundaries and frozen
   DM-T regression mapping. Resolve failures without weakening existing tests.
7. Qualify source and actual installed wheel with pinned lock; create review report
   and checksum ZIP. Stop for independent implementation review, no DM-4 rollout.

If a step needs a missing safe shared interface, stop that capability as
unavailable, document the gap and request a bounded separate decision. Do not
patch frozen DM-1/DM-2 merely to simplify a handler. A confirmed reproduced safety
defect must be reported and scoped before changing its qualified foundation.

## 5. Behavioral acceptance matrix (planned tests)

Every negative case also asserts zero unauthorized shared-service calls, no new
secret-bearing journal/log data and unchanged domain evidence. Positive controls
use genuine synthetic authority, not mocks returning caller-provided booleans.

| ID | Case and required assertion | Planned test owner |
|---|---|---|
| A01 | Every registered route rejects missing/invalid management session, except bounded bootstrap/login | test_principals / test_sessions |
| A02 | Monitoring Basic/token/Principal cannot authenticate or authorize management | test_sessions / test_commands |
| A03 | Read/create/approve/apply/credential scopes separated; no implicit admin/wildcard; purpose/module restrictions | test_principals |
| A04 | Expired/revoked/pre-reauth/fixed session IDs denied; independent post-login session/CSRF issued | test_sessions |
| A05 | Session idle/absolute caps, grant epoch and secret rotation; service restart invalidates all sessions | test_sessions / test_recovery |
| A06 | Unknown principal responses do not identify existence; bounded throttle/overflow/restart behavior | test_sessions / test_security_store |
| R01 | Missing, wrong-session, stale, duplicate and fabricated CSRF rejected, including login and logout | test_requests |
| R02 | Exact Origin/Host/port rules; null/foreign/multiple origins, forwarded authority, alternate IP text, rebinding hostname rejected | test_requests / test_https |
| R03 | CORS preflight and direct requests from monitoring HTTP or another loopback port denied | test_requests / test_https |
| R04 | Strict cookies/header output; no tokens in URLs, readable session cookie, localStorage or generic DTO | test_sessions / test_redaction |
| R05 | Wrong Content-Type, encoding, duplicate JSON keys/fields, NaN, malformed UTF-8, nesting/node overflow fail before dispatch | test_contracts / test_requests |
| R06 | CL duplication, TE+CL/chunking, Expect, pipelining, absolute target, obs-fold, bare LF, traversal/double decoding rejected | test_transport_bounds |
| T01 | Correct CA/IP-SAN leaf accepted; untrusted/expired/not-yet-valid/wrong-host/chain/key mismatch denied | test_https |
| T02 | Verification cannot be disabled via settings/request; no HTTP fallback; wrong TLS version fails | test_https / test_contracts |
| T03 | Cert stage failure retains valid old asset; expiry stops admission; CA change needs explicit trust; epoch invalidates sessions | test_https / test_recovery |
| B01 | 8 sockets/2 handshakes/2 dispatch slots/queue limits never exceed cap; slow clients release or hold slots safely | test_transport_bounds |
| B02 | Body/header/read/response/time limits, auth/receipt cardinality, cancellation and 10-second drain | test_transport_bounds / test_receipts |
| I01 | Cross-account guessed config/credref/operation/cursor/receipt cannot read or mutate; opaque 404 | test_account_isolation |
| I02 | Authorization precedes domain list, filter, pagination/aggregate; no unscoped counts or foreign alias collision detail | test_account_isolation |
| I03 | Immutable account/native identities; multi-module same account permitted; normalized aliases cannot transfer ownership | test_commands plus unchanged DM suite |
| C01 | Write-only secrets/certs/tokens use DM-1 only, no resolution endpoint; metadata/result/errors/logs/redacted audit never expose canary secrets | test_redaction / test_commands |
| C02 | Replace stages new ref, old usable; concurrent replace/rotate/revoke denied by original claims | test_commands plus frozen rotation tests |
| C03 | Each handover condition individually false and combined false; forged/foreign/stale/future/revoked evidence denied, old retained | test_commands plus frozen 32-combination matrix |
| C04 | Genuine authorized all-positive fixture handover succeeds; revocation requires correct consumer/account/purpose/evidence | test_commands |
| C05 | Interrupted credential creation/stage/retirement retains unknown hold; no uncorrelated retry or provider cleanup | test_recovery |
| F01 | Config draft typed, execution disabled, investor read-only; current credential ref ownership checked | test_commands |
| F02 | Approval request is not approval; fabricated evidence JSON/boolean rejected; actual trusted exact approval positive control | test_contracts / test_commands |
| F03 | Generic state/transition/applied_version/allow_from_unknown/requires_approval override routes or fields rejected | test_requests / test_commands |
| F04 | Apply persists original immutable intent; every completion/negative outcome verified through frozen lifecycle | test_commands plus DM-T01–T06 |
| F05 | Desired-version mismatch and same-version stale ETag return 412; missing precondition 428; competing request effects at most once | test_receipts / test_commands |
| F06 | Historical snapshot read and preparation-only rollback capability report unavailable without private SQL or fake completion | test_commands |
| F07 | Pure rollback plan grants no mutation; credential/permission applicability unknown fails closed | test_commands |
| O01 | Same key/same full input replays receipt; different secret/version/target/body conflicts; auth still checked | test_receipts |
| O02 | Different key against occupied target cannot dispatch again; key/principal/account namespaces isolated | test_receipts |
| O03 | Lost HTTP ACK after domain commit recovered by authorized receipt; not treated as non-application | test_recovery |
| O04 | Crash before journal, after intent, after claim, after DM commit, before receipt result; statuses truthful across restart | test_recovery |
| O05 | Original issuer missing or comparison key unavailable after restart remains held; lookup never invokes apply | test_recovery |
| O06 | Journal/disk/permission/migration failure denies new effects; rollback/restore disagreement cannot clear old liabilities | test_security_store / test_recovery |
| O07 | Session revoked while queued prevents dispatch; revoked during effect preserves domain record and rechecks response visibility | test_recovery |
| M01 | Existing monitoring mutation verbs still return 405 and all existing read-only scope behavior passes | unchanged tests/unit/test_dashboard.py |
| M02 | No launcher/orders/Guardian financial controls or real module delegate call reachable via route discovery or unknown endpoints | test_commands / import-boundary check |
| Q01 | Entire frozen 409 DM suite retained; source files/hashes/assertions unchanged absent reproduced authorized defect | source/wheel qualification |
| Q02 | CPython exactly 3.14.11; inert installed imports; every management/shared module resolves under installed prefix | test_installed |
| Q03 | Strict mypy, Ruff lint/format, dependency check, wheel source/metadata/hash match and reproducible two-wheel build | qualification script |

Tests planned are behavioral, not assertions mirroring private implementation.
TLS fixtures must test real verification failures instead of setting
`CERT_NONE`/hostname-check false. Raw HTTP fixtures must exercise pre-parser
admission, not only call a handler with already-normalized headers. Concurrency
tests use separate clients/processes as needed, not sleeps as race proof.

## 6. Qualification commands and provenance plan

After implementation approval, start with bounded focused source tests using
exact interpreter and explicit source path recorded. Record collection and
passed/failed/skipped counts; no extrapolation from test presence. Run:

```text
<python3.14.11> -m pytest tests/unit/management_api tests/integration/management_api -vv
<python3.14.11> -m pytest tests/unit/configuration tests/unit/credentials tests/contract tests/unit/test_dashboard.py -vv
<python3.14.11> -m ruff check <affected management source/tests/scripts>
<python3.14.11> -m ruff format --check <affected management source/tests/scripts>
<python3.14.11> -m mypy --strict src/trishul/management_api <qualification helper>
```

Keep this plan's source and installed proof distinct. Installed qualification:
use existing vetted lock-addressed wheel bundle, verify SHA-256/versions, build
from a committed snapshot under pinned setuptools with offline uv, compare two
wheel hashes, create a dedicated noneditable disposable CPython 3.14.11 env and
install hashed actual candidate wheel. Clear inherited PYTHONPATH/PYTHONHOME/
VIRTUAL_ENV, invoke `-I -B`, cwd outside source, and prove `trishul.__file__` plus
management/shared modules resolve inside that environment. No editable finder.

Run all new management tests, unchanged 409 DM tests, contract/dashboard
regressions, both `tests/integration/test_installed.py::test_installed_wheel_imports_without_capabilities`
parameters and uv/pip dependency check against that wheel. Expand broader testing
only if source changes/failures warrant; do not rerun controlled P7.7 benchmarks.
Record initial failing-before and passing-after evidence for reproduced defects,
not invented historical failures. New DM-3 test count is unknown until collected.
No full-suite all-green claim from summing independent selections.

Any baseline comparison uses the verified baseline in an equivalently disposable
environment without modifying another worktree. Actual native credential-store,
real credentials, CA trust installation or broker connection is never part of
offline tests. Synthetic fixtures cannot qualify production authority recovery.

## 7. Scope, release and future gates

DM-3 acceptance after approval requires every implemented I route to satisfy the
matrix, unavailable G/F routes to remain blocked, adversarial/positive tests to
pass, frozen foundations to remain intact, no sensitive output or scope leakage,
and source plus installed-wheel evidence reviewed independently. Exact state
transitions and original intent verification remain owned by DM-1/DM-2.

Operational gates stay open: native credential providers, production principal
bootstrap/ACL, browser TLS profile/trust rollout, production authority and issuer
recovery, interrupted retirement reconciliation, legacy ambiguous application
reconciliation, historical rollback and credential/permission applicability,
active-store migration/backup/physical durability, module delegates, hosted/Linux
acceptance, resource isolation, P7.7 performance and HistData certification.
No DM-4 through DM-8 implementation or publication follows automatically.

## 8. Current design delivery and verification

This design task creates the five DM3 Markdown deliverables, appends HANDOFF and
PROJECT_STATUS, and records a read-only design provenance/check report. A local
documentation commit preserves the frozen source parent; the design ZIP records
its exact reviewed SHA and contains the five documents, prior governing/design/
DM1_DM2 references and selected frozen API source, latest wheel freeze evidence,
branch-specific inventory, design diff and SHA-256 manifest. No new wheel is
necessary because no runtime source changes.

Current verification is document links, required sections/coverage, archive
manifest verification, Git scope/ancestry and interpreter/import provenance.
No DM-3 security or performance behavior has been executed. See accompanying raw
design-check report for actual commands, hashes and outcomes. A verified ZIP is
packaging proof only. Stop for explicit owner design approval before code.


## Owner implementation authorization and review state

The owner authorized stages 1–6 subject to DM3-C01 through C05. The resulting
candidate and focused evidence are recorded in DM3_IMPLEMENTATION_REPORT.md
and DM3_FINAL_QUALIFICATION_REPORT.md. Outstanding matrix cases remain open
in DM3_ENDPOINT_ACCEPTANCE_MATRIX.md. This entry supersedes the design-only
instruction for the authorized implementation work.
