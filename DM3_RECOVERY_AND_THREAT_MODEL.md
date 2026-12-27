# DM-3 recovery and threat model v1

Status: **PROPOSED**, design only. Frozen shared foundations remain authoritative.
Companions: [API](DM3_MANAGEMENT_API_DESIGN.md),
[endpoints](DM3_ENDPOINT_AND_AUTHORIZATION_MATRIX.md),
[security](DM3_HTTPS_SESSION_AND_REQUEST_SECURITY.md),
[plan](DM3_IMPLEMENTATION_AND_TEST_PLAN.md).

## 1. Assets, actors and trust assumptions

Assets include independent management authentication, session/CSRF values,
scoped configuration/credential metadata, immutable application identities,
protected old/new credentials, approval/protection evidence and truthful receipt
state. Native account/login IDs, provider secrets, TLS keys and caller bodies
must never enter logs or generic outputs. Config and credential DBs are not
management authentication stores.

Actors: scoped operator, scoped reviewer, read-only diagnostician, unauthenticated
web page, malicious loopback client, compromised browser extension, same-OS-user
process, failing shared provider and interrupted process. Do not assume HTTP
clients honestly supply account IDs, versions, safety booleans or operation IDs.
Trusted composition root, authority ports and OS ACL boundary remain assumptions.
Python same-process adversaries can change private objects; that is outside
the HTTP authorization guarantee. The service does not survive OS compromise.

## 2. Transport journal decision

Propose a separate auxiliary `management_security.sqlite` under owner-restricted
runtime storage, with WAL and full synchronous commits for the offline candidate.
It is not a domain configuration store, credential vault or financial ledger.
No schema is created now and no frozen DM database schema is changed later merely
to add HTTP receipt bookkeeping. Keep security journal migration version distinct
from DM-2 schema v3 and credential metadata schema v3.

| Auxiliary table | Allowed fields and ownership |
|---|---|
| `principals` | Principal ID, alias, high-entropy secret verifier/version, explicit grants and grant epoch; OS-reviewed bootstrap only |
| `login_limits` | Bounded buckets/count/deadline metadata; no submitted username/secret |
| `resource_handles` | Opaque handle, owner account, module/purpose/kind, domain ID/ref, creation receipt. No domain payload or authority verdict |
| `request_intents` | Receipt ID, principal/account/kind namespace, client idempotency key, canonical comparison tag, tag-key version, precondition tag, domain operation ID/ref linkage, transport phase and timestamps |
| `receipt_results` | Allowlisted redacted result/diagnostic code, not raw domain/evidence objects; shared persisted state remains authoritative |
| `security_audit` | Enumerated action/status and scoped identifiers; no raw request/secret/error trace |

Sessions/CSRF tokens are memory-only. Journal initialization/migration failure
prevents mutation readiness. No request can select journal file path or run SQL.
One instance-level OS lock prevents a second management writer from sharing the
same runtime identity/store set. It is a new management lock, not a modification
of System Launcher's StartupLock. Active-store migration is unauthorized; tests
use disposable files and simulated interruption.

### Idempotency binding

Client key namespace = principal ID + exact account ID + named command kind +
client UUID. Canonical command identity includes target resource, requested
version, full allowed fields, secret (transiently), route semantic version and
If-Match value. For nonsecret commands canonical JSON SHA-256 is adequate for
equality. For secret-bearing commands store only an HMAC-SHA-256 comparison tag
with a dedicated high-entropy service key, retrieved internally via DM-1 from an
authorized reference; no plaintext secret/hash suitable for offline guessing.
No request may supply the key or digest. This uses established primitives;
it is not a new signing or financial authority scheme.

The comparison key is an operational prerequisite. Synthetic qualification uses
an injected synthetic key/DM-1 resolution context. Production key storage and
recovery remain deferred native-provider gates; no `.env` or plaintext key file
fallback. If a restart loses the comparison key, receipt status can still be
observed but old mutation replay is held as `comparison_unavailable`. Do not
accept a different key version as proof the original payload matched.

Same key/same canonical payload/current authorization → return existing redacted
receipt and state, no new dispatch. Same key/different fields, If-Match or secret
→409, do not alter original. A replay after session/grant revocation does not
skip fresh authorization. Changing the idempotency key while the target has a
pending request conflicts; no second effect. Receipt retention and unresolved
resource lock outlive sessions. Resolved receipts retained at least 30 days;
pending/unknown receipts and consumed-key tombstones cannot be deleted by HTTP.
At bounded journal capacity reject new work; no eviction that permits duplicate
secret creation. Tombstones are capped with the journal; offline compaction is
a separate reviewed administrative task, not automatically qualified.

### Domain operation identity and admission

DM-3 server allocates durable domain IDs in the transport intent. Configuration
create/apply functions accept server operation IDs, so the mapping is reserved
before the call. Credential mutations currently generate their own IDs inside
the service (rotation derives from old ref; write creates a fresh UUID). If a
response is lost before that domain ID is linked, the receipt remains unknown
and the original resource is held. Never infer non-application from a missing
journal/domain join, or replay `write_credential` to discover a reference.

Only one management dispatch attempt is allowed for a persisted intent. Frozen
DM-1 and DM-2 remain independent transactional stores; no cross-store atomicity
claim. All transitions from received→dispatching are durable before service
invocation. A crash between stores may strand an intent; safety chooses hold
over duplicate mutation. A separately reviewed shared correlation interface may
improve recovery later; DM-3 does not modify frozen writers to claim atomicity.

## 3. Receipt state machine

```mermaid
stateDiagram-v2
    [*] --> Rejected: admission/auth/schema/precondition failure
    [*] --> Accepted: journal intent commit
    Accepted --> Rejected: fresh auth fails before dispatch
    Accepted --> Dispatching: durable claim then shared call
    Dispatching --> Recorded: shared result + redacted receipt commit
    Dispatching --> Unknown: timeout/crash/missing linkage
    Unknown --> Recorded: lookup-only original authoritative result
    Unknown --> Unknown: unavailable or uncertain evidence
    Recorded --> Recorded: authorized exact replay / status query
```

No Unknown→Accepted/new-dispatch edge. Rejected-before-dispatch receipt does not
claim an earlier unrelated domain operation was absent. A service restart marks
or interprets all previously dispatching receipts as unknown. Accepted but
undispatched receipts require fresh explicit authorized submission under the
same key and verified original comparison, not automatic startup execution.
This resume is allowed only when the journal proves no dispatch claim occurred;
missing/corrupt state is uncertainty. Revocation cancels nondispatched work;
already dispatched effects cannot be unexecuted by logout.

```mermaid
sequenceDiagram
    participant Client
    participant Gate as HTTPS/Auth gate
    participant Journal
    participant DM as Frozen DM service
    participant Authority
    Client->>Gate: typed command + cookie/CSRF/key/If-Match
    Gate->>Gate: authorize owner/module, lock, re-read exact ETag
    Gate->>Journal: commit intent and scope mapping
    Journal-->>Gate: durable receipt
    Gate->>Journal: commit dispatch claim
    Gate->>Authority: obtain exact operation-scoped authority
    Authority-->>Gate: verified capability/evidence or refusal
    Gate->>DM: named command; persisted domain intent before effect
    DM-->>Gate: durable result or uncertainty
    Gate->>Journal: link original domain result; redacted receipt
    Gate-->>Client: receipt + truthful shared state
    Note over Client,DM: lost HTTP response never establishes non-application
```

If trusted authority refuses after a dispatch claim but before a DM call, record
`rejected_before_dispatch` only when control flow proves the shared call never
started and durable bookkeeping succeeds. Otherwise preserve unknown. Authority
response is not a domain outcome and cannot mark an applying record failed.

## 4. Configuration and credential recovery semantics

| Failure/trigger | Required behavior |
|---|---|
| HTTP request malformed/unauthorized before journal | No domain call; fixed error, safe audit event only |
| Response lost after journal reservation | Query same receipt/key under fresh auth; no new request key or blind mutation |
| Applying/unknown config on restart | Preserve original ApplicationIntent, config/version/digest/delegate instance. Query lookup port only; call shared reconcile only for genuine original verdict |
| Approved payload exists but HTTP intent ambiguous | Do not invoke apply based solely on HTTP deadline or latest audit ID |
| Rejected/not-applied authoritative config outcome | Shared service classifies failure; a separately authorized new retry request may be admitted with current preconditions |
| Unknown config outcome | Block restart/rollback/failure shortcuts. `allow_from_unknown` and generic state setters remain absent from HTTP |
| Credential replacement staged | Old remains available; stage success is not handover/retirement success |
| Genuine negative handover | Reject retirement, keep old/new refs and uncertain claims. Every mandatory condition must be positively established independently |
| Confirming-phase delete interrupted | Keep held; recovery-inspection may report uncertainty, never retry deletion. No force-complete/revoke endpoint |
| New credential write succeeded, journal linkage lost | Receipt unknown; lock owning account's credential-creation lane. Reconcile with authoritative metadata evidence or manual separately authorized process; no repeated write |
| Original issuer lost on process restart | New synthetic instance is not trusted original authority. Preserve hold; production issuer recovery deferred |
| Duplicate config lifecycle operations in same desired version | Exact ETag plus exclusive facade and shared policy; second writer must conflict or be replay of same journal receipt |
| Disk full / journal unavailable | Stop admission. If DM call already possible, retain uncertainty; never report safely failed solely due journal error |
| Client/session revoked during call | No new work; dispatched effect remains durable. Subsequent responses withheld if grants no longer allow viewing; receipt retained for authorized recovery |
| Shutdown / handler cancellation | Cancel only nondispatched requests; join bounded calls or record holds. Do not drop credential protection or mutate financial runtime |

ETag generation: opaque strong token over config ID, desired/applied versions,
state, last audit entry ID, audit count, payload digest and immutable intent
identity; credential tag over exact ref/version/revocation and current durable
operation phase. It represents a precondition, not approval. Computing it does
not expose issuer/evidence fields. Per-resource locks span ETag check and shared
command in the single-writer facade; independent writers invalidate readiness.

The shared credential verifier's fencing tokens must come from a trusted issuer
with independent increasing allocation. HTTP idempotency keys, session epochs
or booleans are not credential authority fences. Reuse the exact frozen
verifier/authority instances in fixtures; do not rebuild their internal registry
from user-supplied evidence on restart.

## 5. Threat-to-control matrix

| Threat | Prevention / detection | Fail-closed result / remaining limit |
|---|---|---|
| Remote or public listener | Exact configured IPv4 bind, peer check, no proxy | Refuse startup; no connectivity test to brokers |
| Rebinding/Host confusion | Exact Host incl. port, no forwarded authority, trusted origin | 400/403 before domain calls |
| Login/operation CSRF | Preauth/session synchronizer token, exact Origin, JSON-only | Missing/foreign token or Origin denied; XSS remains separate risk |
| Monitoring credential reuse | Separate principal repository, no Basic handler fallback | 401; no role conversion |
| Session fixation/theft | Random rotation, HttpOnly Secure Strict cookie, expiry/revocation | Deny old ID; stolen active cookie plus CSRF/XSS remains user-session compromise |
| IDOR / guessed receipt/ref | Owner mapping and scope before lookup/pagination/aggregates | Opaque 404; no unscoped total counts |
| Forged approval/handover | No evidence JSON; trusted internal ports; foundation verifies instance/identity/verdict | Unavailable/unsafe refusal; no admin override |
| Negative genuine evidence | Explicit positive verdict required by shared boundary | Retain original credential; no outcome rewrite |
| Stale/future/revoked evidence | Shared freshness, instance, ref/version and revocation checks | Refuse, preserve occupancy |
| Smuggling/oversized/malformed input | One-request strict framing, explicit length, caps/timeouts, no transfer encodings | Close/413/400 before JSON/domain call |
| Secret in trace/error/audit | Allowlist DTOs/log fields, write-only inputs, fixed errors | Reject unsafe serialization; no traceback locals |
| Race / key replay | Journal unique namespace, full comparison, target lane, exclusive facade, exact ETag | 409/412, no second invocation |
| Unknown-effect retry | Durable dispatch claim, lookup-only recovery, no generic transition endpoint | Held/unknown; availability tradeoff acknowledged |
| TLS downgrade / forged cert | Explicit verified CA/SAN/time, no HTTP, verified rotation | Failed handshake/startup; browser trust bootstrap remains operator gate |
| Provider/DB outage | Durable request reservation first; bounded workers; shared original intent | 503 before effect, unknown after possible effect |
| Same-user process or browser extension | OS ACL, no shared auth, CSP for later UI, dedicated browser profile | Stronger OS/client isolation still unqualified |
| Destructive account/launcher control | No route in DM-3 | Capability unavailable; future module keeps protective ownership |

## 6. Audit, backup and future acceptance

Frozen configuration audit actor is supplied at store construction, not from
each HTTP principal. Keep that service actor truthful and record authenticated
principal-to-command attribution in the auxiliary security audit; do not rewrite
shared historical actor fields or claim they prove per-user review. Join by the
server-owned durable operation mapping. Shared `get_operation` records may be
initial intent entries rather than final outcome; status views must inspect
current shared record/credential operation state and show unknown on disagreement,
not promote an initial success/status string into applied confirmation.

Journal and shared-store backup/restore must be coordinated as separate owned
stores; restoring only the transport journal cannot erase a domain operation.
Restored disagreement is hold, not replay permission. No backup, migration,
power-loss durability or production restore claim is made in DM-3 design.
Tests must inject interruption around every journal/domain commit boundary.

Security event retention is bounded, and events contain only scoped safe IDs and
enumerated codes. Evidence freshness, rights to revoke/rotate and current
protection are checked at dispatch, not cached merely from login. Later module
controllers call existing authoritative APIs for all financial/launcher effects;
management shutdown never owns protective exit decisions.


## DM3-C03 and DM3-C04 amendments

Mutation access is restricted to fresh disposable stores owned by the offline
composition root. Journal uniqueness fences occupied lanes by immutable domain
identity across users and keys. An offline credential hold can conservatively
occupy the whole account lane. A response deadline does not release the shared
writer or authorize another mutation. Receipt restart tests and the remaining
service-level recovery work are recorded in DM3_RECOVERY_QUALIFICATION_REPORT.md.
