# DM-4 authority and lifecycle matrix

## Lifecycle contract proposed for DM-6

Each future command requires a durable server operation ID, immutable
account key, expected lifecycle revision, scoped principal/module authority,
original request identity, typed desired transition and fresh authority
evidence. State and safety proof are server-owned. Configuration ETags,
browser state, synthetic login or detached booleans confer no runtime
permission. The registry must retain receipts, tombstones and historical
aliases independently of operational state.

| Action | Authority and evidence required | Success and ambiguous outcome |
|---|---|---|
| Pause | Account-specific Risk Authority/Guardian new-risk fence. Verify committed fence generation and preserve protective orders, reservations, credentials, and recovery paths. | Pause means new risk is blocked. A missing fence acknowledgement blocks further risk and retains the original operation for lookup; the registry cannot declare a fence active without proof. |
| Resume | Fresh authorized principal and current account eligibility, credential and broker evidence, policy and strategy compatibility, no unresolved claims, protective capability and matching fence generation. | Release only the exact pause fence after an authorized reservation-admission decision. A stale generation, unresolved outcome or missing proof keeps risk blocked. |
| Disable | A durable account eligibility denial enforced by existing new-risk authority across restarts, plus evidence that protection can continue. | New risk is denied independently of active policy. Disable cannot revoke credentials or cancel protective obligations. Supersession requires separately approved authority. |
| Archive | Reconciled absence or authorized transfer of all obligations, final risk fence, no pending shared effects, retained legal/audit references, and the exact original lifecycle revision. | Preserve the account identity and alias tombstone. Archive neither deletes credentials nor transfers ownership. Incomplete evidence leaves the account held and unarchived. |

Current officers of record are the shared risk, reservation and Guardian
components. This implementation has no verified adapter that atomically
ties their protection and admission decisions to registry lifecycle
commands. All four runtime commands are gated. The present registered
state is administrative and execution-disabled. Onboarding and version
application cannot enable new risk.

## Operational same-origin HTTPS proposal

The browser workspace has an exact allowlist of immutable bundled HTML,
CSS and JavaScript assets. The test host binds disposable loopback TLS and
runs the unchanged DM-3 request admission on API traffic. It has no disk
path serving, proxy behavior or general file mount.

An operational adapter should serve only an approved asset inventory on
the management HTTPS origin and keep the DM-3 parser, scope checks, CSRF,
timeouts, framing and response limits for all API calls. Deny redirects,
asset methods other than GET and mismatched Origin or Host. Ship no
arbitrary directory, cross-origin credentials or file download handler.
Qualify a separate management host or browser trust/profile boundary from
monitoring, since distinct ports alone do not isolate host cookies.
System Launcher supervision may start distinct services through the
existing reviewed readiness and quiescence contracts. This proposal
changes neither monitoring nor the launcher.

Acceptance requires independent review of the deployment and asset loader,
concurrency and shutdown, TLS hostname and trust behavior, a scoped browser
profile, account context delivery and credential redaction. No operational
server or browser-trust changes accompany this candidate.
