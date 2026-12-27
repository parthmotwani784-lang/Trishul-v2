# DM-6 lifecycle and protection design

DM-4 registry status is administrative. A registered or applied account
remains execution-disabled until a separately authorized runtime eligibility
path exists. DM-4's synthetic identity namespace is not an admitted MAM
offline identity. Any future bridge must provision an exact, verified
mapping with an approved owner and refuse implicit environment conversion.

## Common command prerequisites

Require immutable account key, exact authority account identity, expected
lifecycle revision, expected fence generation where relevant, explicit
action scope, recent authentication, original operation key and current
policy/authority context. Evaluate dependencies inside the owning
authority's transactional admission boundary. Holds are source-specific.
A lifecycle transition cannot override independent Guardian, Risk Authority,
credential, execution or original-operation holds.

| Transition | Required authoritative effect | Protection and failure handling |
|---|---|---|
| Pause | MAM/Risk Authority commits an account-specific new-risk fence with a monotonic generation, observed by every new-risk path including prepared writers and final dispatch admission. | Preserve protective credentials, protective leases, exit/cancel authority, open reservations and reconciliation. In-flight external effects remain attached to the original state. Unverified or unknown fence state blocks admission and remains held. |
| Resume | Separate authorization references the exact pause and current generation. Revalidate account lease, credentials, applicable policy and strategy, fresh observations, risk readiness, protection, and outstanding effects. Atomically clear only the requested lifecycle fence and issue a fresh generation. | No effect if any mandatory input is unknown, independent hold remains, or authority scope/generation changed. Resume cannot undo Disable by default. A late or stale result cannot reopen the gate. |
| Disable | Persist an indefinite new-risk eligibility denial under the same admission authority and fence in-flight new-risk work. Re-enablement requires separate authority and acceptance. | No credential revocation or session lease revocation as a substitute. Continue protective work until competent authority has reconciled it. |
| Archive | Keep the risk fence. Require a complete trusted reconciliation of orders, positions, liabilities, reserves, uncertain effects and credential-retirement obligations. Initial design accepts resolved obligations only. | Freeze the resource for new work during the final compare-and-swap. Preserve identity, historical aliases, audit, receipt locators and evidence. Archive does not delete trades, credentials or audit history. An obligation transfer requires a separate approved protocol. |

## Existing mechanisms and the gap

Candidate `register_profile` in the rolling MAM implementation revokes
active session leases on profile change. Candidate Guardian scope checks
depend on a lease. Therefore profile replacement, lease revocation or
setting an administrative enabled flag cannot implement a scoped pause
with protection preservation. The owner must approve a narrow admission
extension that fences new risk without removing the protective session
and prove both paths in the same restart, race and recovery matrix.

The gate applies to reservation, prepared permits/claims, final new-risk
dispatch, and startup restoration. A pause racing a dispatch can fence
future dispatch but cannot assert that a broker-held original never took
effect. Retain the original operation ID and leave unknowns held until
competent reconciliation. A UI timeout cannot establish pause, resume,
disable, archive, order cancellation or a safe position. If protection
cannot continue under the proposed authority, management exposes an
unavailable lifecycle action rather than invoking a broad shutdown.

All four runtime lifecycle commands are unavailable until the shared
authority and preservation proofs are approved and qualified. DM-7 owns
process supervision and launcher integration. A process start, stop or
readiness indication is not a lifecycle authority.
