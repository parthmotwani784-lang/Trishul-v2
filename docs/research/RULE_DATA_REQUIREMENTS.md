# Prop firm evidence and data requirements

## Evidence inventory and activation gate

| Data | Minimum required fields | Validation and unknown behavior |
| --- | --- | --- |
| Provider and program | Official URL, title, retrieval timestamp/date, market, exact product/stage/tier/vendor, language/region, source kind and coverage | Verify official host or firm-linked help center; label redirects and archival documents. Public pages show documented offerings only. |
| Account terms | Purchase, activation, effective/expiry timestamps and zone, variant/add-ons, contract revision, authoritative scope | Treat inaccessible agreements, checkout selections and conflicting revisions as unknown. Do not infer a customer's terms from marketing. |
| Rule observation | Current/historical status, independently represented formula and amount denomination, equality, observation metric, time/cutoff/DST, phase, exception and consequence | Preserve ambiguity at field level. Separate source-backed rules from internal targets, enforcement and risk cushions. |
| Firm clock | Authoritative zone or signed offset schedule, pinned timezone data, boundary policy, market/trading day identity, holiday/session overrides | Confirm DST changeover and folds/gaps. Reset windows need an authoritative snapshot. Use trusted observation sequence, not a local computer timezone. |
| Account finance | Initial/present balance, marked equity, realized and floating P&L, currency, fees/swaps/commissions, payout and adjustment sequence | Reconcile finance and timestamps. Separate cash movements from performance and retain event and receipt times. |
| Trades and accounting | Order and execution IDs, original fenced session, timestamps, pending actions, position set, remaining and filled quantity, quote and costs | Preserve historical attribution across lease rotations. Resolve duplicates, unknown ACK and conflicting evidence before release. |
| Market and instrument | Provider symbol, economic contract, venue, tick size/value, quantity quantum, currency and conversion, fees, spread, slippage, session, news mapping, margin and contract caps | Use approved account-scoped specs. Missing authoritative value or supported conversion denies new risk. |
| Portfolio | Account identities, ownership, rule variants, correlated group/idea membership, active position risk, reserved and committed amounts, account/shared currency | Check shared budgets transactionally and fail closed on unsupported cross-currency exposure. |
| Strategy risk profile | Immutable strategy/data/parameter/engine versions, qualified size grid, distributions, stress results, validation and review expiry | Distinguish estimates from actual headroom. Validate the specific candidate size and venue. Record where repeat testing is pending. |
| Payout, scaling and compliance | Stage activations, KYC/ownership attestation, cycle counts, caps, approved successor revisions and review outcomes | Use external references without documents or secret values in Git. Treat provider discretion as review, with no automatic activation. |
| Audit record | Stable IDs, scope keys, source URL/date/section, deterministic reason or external review code, predecessor versions and actor | Append-only evidence in a later approved store. Store minimal redacted metadata and enforce retention separately. |

## Evidence lifecycle proposal

1. Collect only permitted, public official material for research. Preserve a
   locator and paraphrase rather than mirroring terms. If the page redirects,
   pin the landed URL and note program/edition wording. Capture content
   fingerprints and publication rights only when separately authorized.
2. Compare official program terms, product/FAQ wording and account-specific
   evidence. Record disagreement without choosing precedence until an
   owner-authorized rule authority verifies it. Test effective dates and
   exact boundaries explicitly.
3. Record optional facts separately from mandatory authorizing evidence.
   A blank metric, date, timezone, sign or denominator cannot act like
   zero, disabled, current, or globally permitted.
4. Publish versioned, immutable rules through a separately approved
   process. Bind decisions to digests and scope, invalidate stale approvals,
   retain reproducible checkpoints, and leave access to protective workflows
   separately authorized.

## A-R ingestion and evidence extensions

Keep an allowed-origin profile, source-policy revision, issuer locale and
capture rights on each collection record. Retain bounded health and attempt
metadata, original and canonical content identities when lawful, and
timestamps for collection and effective applicability. A status or content
hash cannot substitute for field-level evidence. An extracted proposal must
refer back to its capture and anchors and carry reviewer-approved scope
before any publication.

Record copy direction, actual account/control evidence, vendor and platform
capabilities, tool approval and provenance, stage pair, verified trade-idea
grouping, accepted broker event time, modification and pending-order lineage,
and net payout/scale transition history. Keep these in the later controlled
store, with redacted references in logs and research. Do not collect a
login, billing, or account secret in the public-source cold path.
[Capture, review, monitoring, access and retention proposal](RULESWATCHER_V2_DESIGN.md)
