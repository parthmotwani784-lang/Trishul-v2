# Rule enforcement and authority boundaries

This matrix proposes component responsibilities. Provider effects live in the
source-backed master CSV with the applicable scope. An implementation must
preserve the provider's consequence and the system's independent new-risk
decision as two different fields.

| Family | Primary owner | Check timing / evidence class | Proposed treatment |
| --- | --- | --- | --- |
| Drawdown and capital protection | Firm Intelligence, Guardian | Deterministic after authoritative reset and continuous marked evidence | Persist active floors and evidence; deny new risk on breach or unknown. |
| Evaluation | Strategy Registry, Account Manager | Deterministic metrics plus verified phase evidence | Hold stage advancement until objectives and reviews complete. |
| Position risk | Risk Authority | Pre-reservation, recheck at later execution gate | Apply exact tick, stop, cost, margin and lot/contract rules. |
| Portfolio risk | Risk Authority | Transactional exposure plus external correlation and trade-idea evidence | Fail closed on unknown grouping/FX; retain separate reservations. |
| Consistency | Firm Intelligence, Strategy Registry | Deterministic after cycle, denominator and day definitions | Hold qualification or adjust target only as documented. |
| News | Data Factory, Guardian | Official external calendar, scoped order events, provider review as needed | Evaluate blackout or profit adjustment by stage; separate protective authority. |
| Sessions | Data Factory, Guardian | External venue/calendar and account-specific cutoff | Reject prohibited new orders; evaluate separately authorized exits. |
| Order execution | Shiva, Reconciliation | External lifecycle evidence and deterministic validation | Track original session, pending orders, fills and durations. |
| Prohibited strategies | Decision Engine, Compliance | Deterministic explicit flags; discretionary behavior review | Reject explicit prohibitions; route uncertain behavior to review. |
| Automation | Strategy Registry, Decision Engine | External permission, route provenance, message counts | Allow only evidenced automation within applicable product/stage. |
| Strategy continuity | Strategy Registry, Compliance | Discretionary behavioral assessment and immutable profile history | Quarantine material changes pending evidence. |
| Multi-account | Account Manager, Compliance | Verified ownership, program counts and cross-account grouping | Enforce scoped caps, authorized copying rules and exposure isolation. |
| Instruments | Data Factory, Account Manager | External contract/venue and account allowlist | Deny unmapped CFD/futures products, unknown multiplier and currency. |
| Payout | Firm Intelligence, Operations | Deterministic entitlement with external payout event | Hold until cycle, thresholds and provider approval are verified. |
| Scaling | Account Manager, Operations | Threshold plus discretionary provider approval where stated | Activate new risk limits only after successor version is approved. |
| Lifecycle | Account Manager, Operations | Verified purchase, activity, review and expiration events | Keep effective account limits and activity clocks separate. |
| Identity/compliance | Operations, Compliance | External verified attestation and manual review | Deny new activation absent evidence. Keep identity material out of research logs. |
| Costs and adjustments | Data Factory, Reconciliation | External valuations, fee, swap, transfer, adjustment and correction events | Apply each account-scoped economic effect once. |
| Enforcement | Guardian, Operations | Deterministic state and verified provider acknowledgement | Make hard breach, soft pause, payout withholding, split change and review distinct. |
| Policy governance | Firm Intelligence, Operations | Effective revision and signed scope, with manual resolution | Publish only owner-approved revisions. Quarantine overlap, unknown precedence or missing cohort. |

Broker and provider observations might arrive late or conflict. Key them to
account, original fenced session, order/event identity, immutable source
revision and observed/received times. Pending or disputed acknowledgement
never frees an exposure reservation. A provider liquidation claim is
evidence to reconcile, and cancel and reduce-only workflows need their own
authorization and confirmation.

**Future phase gates**

- **B** requires owner approval of a typed representation that preserves
  verified, partial, conflicting, historical, unknown and explicitly
  disabled rules. Round-trip exact numerics and timestamps, validate
  date/version precedence, and reject unresolved mandatory fields.
- **C** requires deterministic replay, boundary and restart fixtures with
  byte-reproducible decisions, no implicit units and explicit outcomes
  where the same fact triggers different consequences. The test matrix is
  planned evidence.
- **D** requires integration with Phase 4 firm assessments, Phase 5 atomic
  authority and Phase 6 fencing while keeping strategy compatibility
  inert until validated. Check stale sessions, duplicate events, shared
  capacity, failed commits, reconciliation and the independent
  protective path. Guardian remains separately gated.

## A-R revised sequencing

The previous B–D proposal is retained above as Phase A history. The owner’s
current ordering is **B typed schema/versioned store**, **C deterministic
evaluator**, **D background RulesWatcher**, **E integration and compatibility
validation**, then the separate Guardian gate. The current proposal covers
documented admission, publication, and verified protective independence.
[Proposed B–E acceptance and interface boundaries](RULESWATCHER_V2_DESIGN.md)
