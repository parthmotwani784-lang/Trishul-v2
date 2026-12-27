# DM-3 endpoint and authorization matrix v1

Status: **PROPOSED**, design gate only. Read with
[API design](DM3_MANAGEMENT_API_DESIGN.md),
[request security](DM3_HTTPS_SESSION_AND_REQUEST_SECURITY.md) and
[recovery design](DM3_RECOVERY_AND_THREAT_MODEL.md). No route exists today.

## 1. Uniform rules

Base path `/management/v1`. All routes require the exact configured HTTPS origin
and Host. Authentication and scope checks precede resource lookup, cursor
processing, filtering, aggregates and dispatch. Every mutation requires JSON,
CSRF and Origin checks; domain mutations also need idempotency and conditional
write controls. The login/bootstrap exceptions are specified explicitly below.

Principal grants are sets of named scopes × immutable account IDs × allowed
modules/purposes. No implicit wildcard, role hierarchy or monitoring credential
conversion. Global operations additionally require `system:read` or named global
scope; account grants do not confer global authority. Offline fixtures can
preassign separate operator, reviewer and diagnostic grants; real principal
administration is local/out-of-band, not a new browser admin API.

Client account/resource handles are opaque catalog references. Before reading
domain data, the trusted mapping resolves handle→owner/module and the gate checks
that owner. Unauthorized handle and nonexistent handle both return generic 404
after a valid session; absent/invalid session returns 401, missing general
endpoint scope 403. Do not expose alias collisions, version counts or existence
across scope. Global alias collision returns `409 configuration_conflict` with
no other account ID/alias. Possession of a credref/receipt/config ID is not a grant.

| Flag | Meaning after later implementation approval |
|---|---|
| I | Initial offline DM-3 adapter may implement against frozen interfaces/synthetic authorities |
| G | Reserved contract: unavailable until named shared-interface or authority gate is met; no domain mutation |
| F | Future DM-4 through DM-7 capability, no DM-3 route implementation |

`M` below = exact Origin + CSRF + auth cookie; `K` = idempotency key;
`E` = exact If-Match; `R` = reauthentication within 120 seconds. `R` is required
for approval/application/rollback execution and credential secret changes,
handover and revocation. Reauth proves the principal, not the trusted verdict.

## 2. Session and service endpoints

| Method / suffix | Scope / controls | Typed input → output | Operation / status | Flag |
|---|---|---|---|---|
| GET `/bootstrap` | Exact Host; browser same-origin read rules; no auth | No body → `BootstrapView{csrf_token,expires_at,protocol_version}` plus preauth HttpOnly cookie | Memory-only challenge; 200; 60-second TTL, bounded issuance; not credentials/config | I |
| POST `/sessions` | Preauth cookie + bootstrap CSRF header + exact Origin, throttling; no domain key | `LoginInput{principal_name,login_secret}` → `SessionView{principal_alias,scopes,account_handles,expires_at,csrf_token}` + new auth cookie | Invalidate preauth context; issue fresh session; 201/401/429 | I |
| GET `/session` | Valid management cookie; read-origin rules | None → `SessionView` (freshly authorized grants, current session CSRF value) | 200/401; no raw session identifier in body | I |
| POST `/session/reauthenticate` | M, rate limits | `ReauthInput{login_secret}` → SessionView + rotated auth cookie/CSRF | 200; old session invalid, grants not elevated | I |
| POST `/session/logout` | M | Empty object → no body | 204; revoke current session, expire cookie; repeated expired logout returns 401, has no domain effects | I |
| POST `/session/revoke-all` | `session:self_revoke`, M, R | Empty object → no body | 204; invalidate all this principal's sessions; cannot target another principal | I |
| GET `/capabilities` | Auth, `system:read` for global details; account-scoped capabilities otherwise | Optional allowlisted account handle query → supported typed capability list, fixed gate codes | 200; no paths, internal issuers or other-account inventories | I |
| GET `/readiness` | `diagnostics:read`, system scope | None → `ReadinessView{tls,auth,journal,writer,capabilities}` with available/unavailable/unknown | 200 snapshot; no network/provider probe; unavailable details redacted | I |

No unauthenticated configuration health feed. TCP/TLS startup checks are local
operator observations; no unauthenticated endpoint needs to disclose readiness.
Bootstrap is the only unauthenticated JSON read and returns no domain metadata.

## 3. Configuration endpoints

| Method / suffix | Scope / controls | Typed input → output | Shared mapping / restrictions | Flag |
|---|---|---|---|---|
| POST `/accounts/{a}/configurations` | `config:create`, M K, exact account/module | `ConfigDraftCreate{module,payload}` → ConfigView + OperationView | `create_draft`; server config ID, requires_approval policy; preprovisioned account only, new-risk disabled | I |
| GET `/accounts/{a}/configurations` | `config:read`, account/module grant before list | `limit<=50,cursor?` query → Page[ConfigView] | Only public `list_by_account`, bounded installation cap. No global module/state scan | I |
| GET `/configurations/{c}` | `config:read`; handle-owner verified first | None → ConfigView + ETag | `get`; deny raw ConfigRecord dump, financial state/evidence redacted | I |
| GET `/configurations/{c}/versions/{n}` | `config:history:read` | Positive version → immutable redacted payload projection | Current version can use `get`; historical payload response unavailable without public bounded shared read interface | G |
| GET `/configurations/{c}/audit` | `audit:read`, same account/module | `limit,cursor?` → Page[AuditView] | Public record audit projection below cap; fixed allowlisted reasons only; no full secret-bearing object | I |
| POST `/configurations/{c}/validation-requests` | `config:validate`, M K E | `ValidateInput{desired_version}` → OperationView | Trusted schema/context validator, then internal named `transition` to validated/validation_failed; browser cannot assert validity | I |
| POST `/configurations/{c}/approval-requests` | `config:request_approval`, M K E | `ApprovalRequestInput{desired_version}` → OperationView | Internal request_approval edge only when required. Does not grant approval | I |
| POST `/configurations/{c}/approvals` | `config:approve`, M K E R, same account/module; reviewer policy | `ApproveInput{desired_version,decision:"approve"|"reject"}` → OperationView | Trusted ApprovalAuthorityPort checks principal grant, exact immutable record, digest and operation, issues genuine evidence internally; rejection cannot classify an external application failure | I (fixture authority only) |
| POST `/configurations/{c}/application-requests` | `config:apply`, M K E R | `ApplyInput{desired_version}` → OperationView | `apply_configuration` only through configured exact-module delegate, persisted intent first; delegate name/version/state not supplied by browser. Real module delegates unavailable | I (synthetic only) |
| GET `/configurations/{c}/application` | `config:read`, `operations:read` | None → `ApplicationStatusView{desired_version,applied_version,domain_state,reconciliation_required,receipt_id?}` | Read persisted shared state; no external query or automatic replay | I |
| POST `/configurations/{c}/reconciliation-requests` | `config:reconcile`, M K E R | `ReconcileInput{desired_version}` → OperationView | Lookup-only trusted delegate queries **original** durable intent, then `reconcile_application` if genuine verdict exists. Never `apply()` to invent reconciliation. No public lookup exists on synthetic delegate: configured test evidence lookup port or return unavailable | I (fixture lookup port only) |
| POST `/configurations/{c}/rollback-plans` | `config:rollback:plan`, M K E | `RollbackPlanInput{desired_version}` → `RollbackPlanView{current_version,proposed_version,precondition_etag,eligible,gate_codes}` | Pure assessment, no state change; only current typed payload can be considered. Credential-bearing/execution-enabled cases ineligible. Plan grants no future authority | I |
| POST `/configurations/{c}/rollback-preparation-requests` | `config:rollback:prepare`, M K E R | `RollbackPrepareInput{desired_version,plan_receipt_id}` → OperationView | G: no public preparation-only shared store API. 503 before dispatch; cannot call applying store helper under this name | G |
| POST `/configurations/{c}/rollback-execution-requests` | `config:rollback:execute`, M K E R | Approved prepared-version handle → OperationView | Later only, genuine exact approval and verified new-version application; no historical credential/permission restore | G |
| POST `/configurations/{c}/revision-requests` | `config:revise`, M K E | New typed payload → new validated draft workflow | Editing arbitrary unapplied draft or alias/version changes needs safe shared workflow review. No PATCH/PUT parallel writer in DM-3 | G |

Validation does not establish venue connectivity, correct real broker identity,
financial eligibility or permission to trade. For current typed account payload,
HTTP rejects `execution_enabled=true`, investor execution and live activation.
Server `requires_approval` follows fixed reviewed policy (true for all changes
that could later affect operation); request callers cannot downgrade it.

## 4. Credential endpoints

Credential reference strings contain URI separators and must never be decoded
directly into route segments. Use an opaque credential handle mapped server-side
to the actual same-account `CredentialRef`. Bodies may carry a reference only in
the explicit credential-configuration DTO, after authorization and metadata check.

| Method / suffix | Scope / controls | Typed input → output | Shared mapping / restrictions | Flag |
|---|---|---|---|---|
| POST `/accounts/{a}/credentials` | `credential:write`, purpose grant, M K R | `CredentialWriteInput{purpose,secret}` → CredentialView + OperationView | `write_credential`; provider/version/account/context fixed server-side; secret write-only | I (synthetic only) |
| GET `/credentials/{r}` | `credential:metadata:read`, owner/purpose grant | None → CredentialView + ETag | `read_metadata`; omit notes, target, native identifiers, all secrets | I |
| POST `/credentials/{r}/verification-requests` | `credential:verify`, M K E | Empty object → OperationView | `verify_credential`; synthetic availability only. No actual terminal/API connection in DM-3 | I |
| POST `/credentials/{r}/replacement-requests` | `credential:replace`, M K E R | `CredentialReplaceInput{new_secret}` → CredentialView + OperationView | `replace_credential`; new ref staged, old retained. Context exact replacement capability from trusted port | I |
| POST `/credentials/{r}/rotation-requests` | `credential:rotate`, M K E R | `CredentialRotateInput{new_secret}` → CredentialView + OperationView | `rotate_credential`; same staging semantics, exact rotate capability | I |
| POST `/credential-operations/{o}/handover-requests` | `credential:handover`, same account/purpose, M K E R | Empty object → OperationView | Trusted consumer/protection port fetches new positive exact evidence, then `confirm_rotation`; no boolean/issuer/old/new refs from browser | I (fixture authority only) |
| POST `/credentials/{r}/revocation-requests` | `credential:revoke`, M K E R | Empty object → OperationView | ProtectionPort must independently attest exact operation/ref/account/purpose, authorized consumer; adapter explicitly requires evidence-bearing revoke capability; no evidence→503, unsafe verdict→409 | I (fixture authority only) |
| POST `/credential-operations/{o}/recovery-inspections` | `credential:recover`, M K E | Empty object → OperationView | `reconcile_interrupted_rotation` observation; cannot force confirming-phase delete/retry or fabricate safety | I |
| GET `/credential-operations/{o}` | `operations:read`, `credential:metadata:read`, account/purpose | None → OperationView | Shared metadata query through read port; reconcile only on explicit command, never GET | I |

No route for `resolve_secret`, raw provider read/write/delete, changing reference
version, native-store export, cancellation/cleanup of uncertain credentials or
manual authority/evidence registration. Additional credential purposes reuse the
fixed `CredentialPurpose` union; purpose cannot be arbitrary text.

## 5. Receipts, errors and redaction

| Endpoint | Authority | Output |
|---|---|---|
| GET `/operations/{receipt}` | `operations:read` and original account/module/purpose grant, journal owner mapping first | OperationView, authorized redacted result only; no bearer-by-ID |
| GET `/accounts/{a}/operations` | Same scope first | Bounded Page[OperationView] of same-account receipts only |
| GET `/accounts/{a}/audit` | `audit:read`, account scope first | Journal security events scoped to account; shared config audit remains own domain history |

HTTP: 200 read/replay; 201 created draft/credential/session; 202 persisted request
or inspection pending; 204 logout/revocation of session; 400 malformed/framing;
401 unauthenticated; 403 missing general scope/CSRF/origin; 404 opaque missing or
unauthorized object; 405 unregistered method; 409 idempotency payload conflict,
unsafe/unknown domain operation or alias collision; 412 If-Match mismatch;
413 oversized; 415 content type/encoding; 422 typed semantic input invalid;
428 missing precondition; 429 admission/login limit; 503 unavailable trusted
capability/resource budget/journal. Once domain dispatch may have occurred,
error/timeouts must include an authorized receipt or direct the client to query
its key; never describe that as safe retry/non-application.

Add GET `/request-receipts/{client_key}` (`operations:read`, initial offline I route) under the current principal's grant and
account query to recover a lost creation acknowledgement when receipt ID is
unknown. The lookup key is not an authority token; namespace includes principal,
endpoint kind and account. 404 means journal mapping not found, not proof that
an external effect is absent; the UI must not generate a new mutation automatically.

This lookup requires allowlisted `account_handle` and `command_kind` query
parameters, with account authorization before journal lookup; no secret input.
Return only OperationView or opaque 404, never search another principal's namespace.

Account number/login is returned only via `config:identity:read` for that account;
otherwise return an availability marker, never a last-four convention guessed
from native identifiers. Broker/server and terminal path are separately sensitive
fields; terminal path is omitted from default responses. No evidence authority IDs,
session tokens, CSRF tokens outside designated session endpoints, provider errors
or arbitrary audit text in views. Result caches store only these allowlisted DTOs.

## 6. Explicitly absent future controls

Account onboarding/edit/disable/archive/resume, rule publishing, strategy
activation, new-risk enablement, Guardian reset/kill, order submission, launcher
start/stop, provider discovery and arbitrary module configuration remain F.
No route aliases are registered for them. Future scope names may appear only in
static design documentation/capability gate descriptions. Offline fixtures must
not accidentally promote these controls by returning generic success.


## DM3-C01 and DM3-C02 amendments

Authenticate and authorize before replay lookup. An exact authorized replay
returns its stored receipt using the original submitted precondition. A new
request checks the current precondition under the writer lock. Collections
without safe bounded projections are unavailable. No account-wide store query
is used for a principal with narrower module authorization.
