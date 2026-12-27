# DM-3 HTTPS, sessions and request security v1

Status: **PROPOSED — no listener, certificate, trust-store change or login system
implemented by this task**. These choices require design approval and subsequent
behavioral proof. See [API](DM3_MANAGEMENT_API_DESIGN.md),
[matrix](DM3_ENDPOINT_AND_AUTHORIZATION_MATRIX.md) and
[test plan](DM3_IMPLEMENTATION_AND_TEST_PLAN.md).

## 1. Binding and transport decision

One explicit listener at IPv4 `127.0.0.1` only. Configured port is an integer
1024–65535, mandatory, different from monitoring's port; recommended example
18443 is not an automatic fallback. Reject `0`, wildcard addresses, hostnames,
IPv4-mapped wildcard, non-loopback, inherited/proxy sockets and unauthorized
IPv6 listeners. No second plain HTTP socket, HTTP-to-HTTPS redirector, reverse
proxy trust or publicly accessible status port. Bind failure is startup failure;
do not choose another address or port silently.

Canonical browser origin is `https://127.0.0.1:<configured-port>`. A later switch
to `localhost` or IPv6 is a distinct configuration/certificate decision requiring
tests, not an accepted alternate Host. Server certificate must contain the exact
IP SAN. Hostname fallback via Common Name is disallowed in controlled clients.
Only TLS 1.2/1.3, using platform OpenSSL secure defaults and ALPN `http/1.1`.
No obsolete protocol/cipher opt-in, renegotiation requirement or insecure fallback.
Server authenticity via certificate is mandatory; client identity comes from the
independent management session, not the source IP. No implicit mTLS claim.

Python clients use `ssl.PROTOCOL_TLS_CLIENT`, required certificate verification,
hostname checking, and a configured trust bundle. The server uses
`PROTOCOL_TLS_SERVER`; that alone does not verify its own deployment assets or
authenticate users. Python documents the distinction between client and server
contexts and their verification defaults. [Python ssl](https://docs.python.org/3.14/library/ssl.html).

Transport proposal: standard-library bounded asyncio TLS acceptor with a narrow
HTTP/1.1 request parser, not reuse of the monitoring HTTPServer. No new dependency
is proposed. This needs adversarial parser tests and independent review before
even offline implementation acceptance. `http.server` is documented as unsuitable
for production; this design does not claim a new stdlib wrapper makes a production
server. A later operational server choice remains a separate gate.
[Python HTTP server warning](https://docs.python.org/3.14/library/http.server.html).

## 2. Certificate provisioning and rotation decision

**Select externally provisioned private development CA plus a short-lived leaf,
with explicit manual trust in a dedicated browser profile.** No certificate
generation library, installer or CA issuance endpoint in DM-3. Existing stdlib
ssl consumes assets; it does not issue X.509 certificates. No dependency install
or operating-system trust change is authorized by this design task.

Provisioning procedure after separately approved setup:

1. Owner obtains a private CA and signed server leaf using independently approved
   external tooling. CA private key remains outside the service. Leaf has IP SAN
   `127.0.0.1`, server-auth usage, appropriate validity and key matching the leaf.
   No shared/embedded private key or test CA in deployed artifacts.
2. Owner verifies CA certificate fingerprint via local out-of-band handoff, then
   explicitly imports only its public certificate into a dedicated browser
   profile's certificate manager. A browser that only uses OS trust requires a
   separate explicit OS-trust authorization or remains unsupported. Never tell
   users to click through certificate errors. This is a setup gate, not an
   automatic startup script or a trust-on-first-HTTP-request model.
3. Controlled diagnostic clients receive the verified public CA bundle explicitly.
   Public trust roots and server leaf/key paths are local startup configuration
   under owner-restricted ACLs, outside the repository; no request may select
   filenames, CA URLs, private-key passwords or downloaded trust roots.
4. Startup loads the key/chain and verifies that configured CA validation,
   IP SAN, time validity and server-auth policy succeed in an in-process TLS
   self-test using the same controlled client settings. This can use a socketpair
   or local test harness before public-facing readiness; it must not contact
   external hosts. Use the actual OpenSSL verification path, not private
   `_test_decode_cert` or handwritten X.509 parsing. Certificate/key mismatch,
   wrong SAN, untrusted issuer, invalid chain or expired/not-yet-valid asset
   prevents binding/readiness.
5. Monitor leaf expiry at bounded intervals (60 seconds) and before new accepts.
   Fail closed at expiry, stop new authenticated work, revoke sessions and drain
   safely; completed domain effects remain persisted. No browser validation
   guarantee can be inferred from the server's own self-test; both client and
   server sides require separate tests.

Rotation stages new leaf/key under the same verified CA, validates them without
altering current assets, then performs a controlled stop/drain/restart under the
new TLS epoch. All sessions expire on restart. Old files stay recoverable until
new listener validates; rollback is allowed only to still-valid trusted assets,
not expired keys or HTTP. CA rotation requires explicit out-of-band verification
and browser-profile trust update **before** activation; no HTTP endpoint adds a
new root. A failed stage retains the valid active certificate; if none is valid,
service stays unavailable. No silent trust extension or insecure overlap.

Leaf lifetime proposal: at most 30 days; warning inside 7 days. Actual issuer
policy and browser support are an operational acceptance gate. Test-only CA/leaf
fixtures use disposable files under ignored directories and explicit client CA
bundles, not browser/OS trust installation. Private fixture keys never enter
logs, responses, committed design ZIPs or production defaults.

## 3. Independent principal authentication decision

Initial local design uses a **256-bit random management login secret**, separate
from monitoring tokens/passwords and from broker/provider credentials. Human weak
passwords, account/password reuse, HTTP Basic and query-string login are not
accepted alternatives. Issuance/rotation occurs only via owner-authorized local
bootstrap channel, never unauthenticated HTTP enrollment. This design task
generates no secret. Implementation qualification uses labeled synthetic values.

Principal record: opaque principal ID, display alias, SHA-256 verifier of a random
256-bit secret, explicit scope/account/module/purpose sets, grant epoch, enabled
flag and secret version. A fast verifier is chosen only for machine-generated
high-entropy material; it is not a password hash scheme. Verifier comparison uses
`hmac.compare_digest` and a fixed dummy verifier for unknown names. Raw secret
exists only transiently in submitted input and authorized bootstrap handling;
no log, HTTP echo, `.env`, config payload or browser localStorage persistence.
The verifier is authentication data in the security journal, not a secret vault.
Its integrity is protected by OS ACL, not secrecy-based policy hiding.

Principal access is preprovisioned from reviewed local grants. The offline
implementation must not create a global owner session from an empty database.
Missing auth configuration, unverifiable ACL or unsupported bootstrap channel
fails closed. A later human-password/MFA/OS-identity design requires separate
approval, established libraries and new evidence. No automatic dependency choice.

Throttle proposals: per-principal (including bounded unknown-name buckets) at
most five failed attempts per five minutes, capped backoff 1/2/4/8/16/30 seconds;
global 20 failed attempts/minute and two concurrent authentications. The acceptor
rejects excess immediately, without sleeping a worker. Unknown-name bucket map
is capped at 128 with a shared overflow bucket. Fixed generic 401 for invalid
name/secret and 429 for limits; never disclose account/principal existence.
Rolling failure counters persist without submitted names/secrets; global limiting
prevents restart/relabel bypass. Manual local unlock must be audited and
separately authorized. Loopback abuse can still deny service; no remote-safe claim.
Generic auth errors and throttling follow the principles in
[OWASP authentication guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html).

## 4. Sessions and cookies

Opaque independent random session ID (32 random bytes, URL-safe encoding) maps
to a server-side session: principal ID, secret/grant epoch, created/last-active
monotonic times, absolute expiry, reauthentication time, session epoch, revoked
flag and CSRF secret. Raw bearer and CSRF values are memory-only, never journaled.
At most two sessions/principal and 32 total. Issuing a third requires explicit
revoke-self/reauth rather than silent eviction of an unrelated session.

Timeout proposal: ten-minute idle, 30-minute absolute, two-minute recent-auth
window for sensitive actions. Use monotonic elapsed time; persisted UTC is for
audit only. Policy/secret change disables existing sessions by incrementing grant
epoch; logout/revoke-all invalidates immediately. Sessions never survive service
restart, TLS epoch change, authentication configuration uncertainty or clock
anomaly. No stateless JWT, refresh token or remember-me cookie.

Cookie: `__Host-trishul_mgmt_<installation-tag>=<opaque>; Secure; HttpOnly;
SameSite=Strict; Path=/`, no Domain, no Expires/Max-Age (browser session cookie).
Preauth cookie has a different name and is destroyed on login. Regenerate both
session ID and CSRF on login/reauth; an old ID is invalid and cannot be supplied
as the desired new ID. Do not authorize based on cookie attribute presence alone.
Server expiry/revocation remains mandatory. OWASP recommends opaque session IDs
and renewal after authentication/privilege changes.
[OWASP sessions](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).

Cookie prefixes constrain host/path/transport handling, **not port isolation**.
Another trusted TLS service on the same host or a same-user compromise remains
a risk; different management port does not cryptographically isolate cookies.
Instance-specific names, exact Host/Origin checks and exclusive process ownership
reduce collisions. Stronger OS/profile separation remains an operational gate.
Secure/HttpOnly/SameSite and prefix behavior are browser-enforced as documented
by [MDN Set-Cookie](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie).

## 5. CSRF transport decision and bootstrap

Choose the **synchronizer-token pattern in `X-Trishul-CSRF`**, bound server-side
to the active session, not a client-chosen double-submit cookie. Token is an
independent random 32-byte value, compared in constant time and rotated with
session epoch. Only designated bootstrap/session JSON responses may contain it;
the same-origin client keeps it in memory, never URL, logs or persistent storage.
This follows the stateful-session approach described by
[OWASP CSRF guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).

Before login, GET `/bootstrap` under the exact TLS Host creates a bounded 60-second
preauth context/cookie and returns its CSRF token. Require `Sec-Fetch-Site:
same-origin|none` where present; cross-site requests are rejected without state.
An originless top-level navigation may bootstrap, but its later POST must have
exact Origin and token. Bootstrap never returns identity, configuration or secret
material. No CORS means another origin cannot read the challenge. Expire used
context on login, creating a fresh auth session/token. Deny login POST without
preauth CSRF; Origin alone is not the login-CSRF defense.

For every POST, require one valid session/preauth cookie as appropriate, one CSRF
header, exact configured Origin, valid scope and JSON. No missing-Origin fallback
to Referer for mutations; nonbrowser test/client tools must supply exact Origin
plus cookie/token through the same rules. `Origin: null`, multiple origins and
prefix/suffix matches are rejected. GET/HEAD reads with an Origin require exact
match; without Origin reject cross-site Fetch Metadata and rely on auth plus
same-origin read policy. GET must never dispatch verification/reconciliation.

## 6. Host, routing, CORS and framing

- Exactly one Host equal to `127.0.0.1:<configured-port>`; no whitespace tricks,
  userinfo, alternate numeric IP spelling, trailing dot, forwarded-host or
  case-insensitive origin suffix matching. Ignore no proxy metadata: forwarded
  headers are rejected so they cannot alter authorization/TLS interpretation.
- No reverse DNS lookup or use of client-supplied scheme/authority. TLS listener
  and configured origin are the source of truth. Reject absolute-form targets,
  CONNECT, TRACE, upgrade/websocket/h2c, HTTP/2 and HTTP/0.9.
- CORS policy is deny cross-origin: no ACAO, credentials or permissive reflection;
  unknown OPTIONS/preflight returns 403/405 without domain data. A legitimate
  management client must run under the management HTTPS origin. Merely being
  another loopback port grants nothing. Existing monitoring service remains HTTP
  and unchanged; navigation is allowed, secret-bearing cross-origin fetch is not.
- Only fixed registered route templates and UTF-8 JSON bodies. Reject duplicate
  JSON keys, NaN/Infinity, deeply nested structures, unknown fields and invalid
  Unicode. Route handles are UUID grammar, so percent-encoded separators, dot
  segments, path traversal and double decoding are rejected before routing.
- Exactly one valid Content-Length for POST; reject Transfer-Encoding, TE+CL,
  duplicate CL even if equal, chunking, request compression, obs-fold and bare LF.
  Missing CL → 411; excessive → 413. Reject Expect:100-continue with 417 before
  body, trailers and unrecognized framing. One request per TLS connection with
  `Connection: close`; no pipelining or keep-alive parsing ambiguity.
- `Content-Type: application/json` with optional `charset=utf-8` only; reject
  form/text/multipart and other charset/Content-Encoding values. GET/HEAD bodies
  disallowed. HEAD, if enabled, runs GET authorization but emits no response body.
- Allowed query keys only on listed read routes: limit/cursor/account handle.
  Reject unknown keys, duplicates and all secret or evidence values; access logs
  never record the raw target or query. No mutation by GET, DELETE or arbitrary
  PATCH/PUT. No credential-bearing URL parameter is accepted.

## 7. Bounds and time budgets (proposed defaults, not measured SLOs)

| Resource | Hard bound / behavior |
|---|---|
| Listening backlog | 16 sockets; loopback peer check and connection slot before handshake |
| Connections | 8 total including handshake; two handshakes concurrently; excess close |
| TLS handshake | 3 seconds, monotonic deadline; no blocking handshake on accept loop |
| Request line | 2 KiB; HTTP/1.1 only |
| Headers | 32 fields, 8 KiB combined, 2 KiB/field, 3-second absolute header deadline |
| Bodies | 32 KiB; login/reauth 2 KiB; body 5-second absolute deadline; depth 8, 128 JSON nodes |
| Queue / workers | 8 accepted command slots; 2 bounded shared-service dispatch slots, per-resource serialized; no unbounded threads/tasks |
| Ordinary read | 2-second processing budget, maximum 256 KiB response; bounded pages of 50 |
| Domain mutation | 10-second HTTP response budget; 2-second shared DB lock wait where exposed; timeout after dispatch is unknown, never rollback permission |
| Auth/bootstrap | 2 concurrent logins; 32 preauth contexts; bootstrap max 10/minute, 60-second expiry |
| Receipts | 10,000 pending/retained entries budget; saturation rejects before dispatch; unresolved entries never evicted to admit more work |
| Shutdown | Stop accept, cancel nondispatched work, drain dispatched slots for 10 seconds, persist unknown/hold; no force-delete or abandoned work re-dispatch |

Synchronous foundation calls execute in a fixed bounded executor. Timing out
an await does not kill a thread or prove non-application. A stuck call retains
its slot/resource lock until completion or process stop; no replacement worker
may race it. Hung provider calls can render mutations unavailable, which is an
explicit limitation until provider/process isolation is separately qualified.
Do not claim hard execution-time bounds for an arbitrary trusted delegate.

## 8. Error and output policy

Every response, including errors and session/bootstrap, sets `Cache-Control:
no-store`, `Pragma: no-cache`, `X-Content-Type-Options: nosniff`,
`Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin`.
Future management HTML uses `frame-ancestors 'none'`, restrictive CSP and no
third-party scripts; no management UI is built in DM-3. Do not add HSTS to shared
loopback hosts automatically: it can affect other services and cannot provision
trust. No HTTP downgrade exists regardless of HSTS.

Disable default request/access/exception-body logging. Security audit allows only
generated request IDs, named route/action, decision code, principal alias after
authentication, scoped account handle, timestamp and safe status. Raw body,
headers/Cookie/Authorization, URLs, CSRF, secret comparisons, native account/login,
provider messages and traceback locals never persist. Redaction is allowlist
serialization, not regex masking after arbitrary logging. Validation messages
must not embed Pydantic input values; handler failures return fixed code strings.
Response truncation is forbidden: if a safe DTO exceeds its bound, fail without
streaming partial sensitive data. Operational debug dumps remain disabled.

## 9. Residual decisions and approval gates

Certificate provisioning mode and CSRF transport are explicitly selected above;
no decision is left to a caller-supplied boolean. Owner approval must ratify these
choices, auth/bootstrap policy, limits and dedicated origin. Actual CA tooling,
browser profile support, deployment ACL validation and production HTTP runtime
are operational gates, not reasons to enable insecure defaults in DM-3.
The design is limited to offline fixtures until those gates and authoritative
module integrations are independently approved.


## DM3-C05 qualification amendment

The fixture suite uses actual TLS verification with an explicit test CA.
Production server selection, browser trust, cookie isolation and deployment
identity remain operational gates. The offline response deadline leaves an
in-flight command's worker slot occupied until the call returns.
