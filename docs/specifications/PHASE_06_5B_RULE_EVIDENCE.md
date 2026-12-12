# Phase 6.5B rule schema and evidence repository

Phase 6.5B delivers an offline contract and storage candidate. It reads the accepted Phase 6.5A and A-R research as evidence. Synthetic examples exercise publication and historical reads. The existing Phase 4–6 contracts, risk ledger and protective exit authority are independent of this repository. Evaluating a rule, collecting evidence and applying an approved revision to an account each require a separate gate.

## Contracts and provenance

The [version 1 JSON schema](../../schemas/rule_evidence/v1/evidence.schema.json) and [canonical examples](../../tests/fixtures/rule_evidence/v1/examples.json) come from `scripts/generate_rule_evidence.py`. The foundation acceptance script checks their reproducibility from the installed wheel. The Pydantic decoder validates cross-field invariants that the generated structural schema cannot express. It rejects extra fields, invalid typed values and duplicate JSON keys. Canonical JSON uses decimal strings and explicit UTC timestamps. The repository identifies each record by the SHA-256 digest of its canonical bytes.

A product scope identifies the firm, program, stage, tier, nominal size, vendor, region, currency and a sorted set of add-ons. Purchase cohorts and effective intervals use inclusive starts and exclusive ends. UTC instants distinguish when a rule applies from when a revision became known. A session reset uses a cutoff in minutes, fixed UTC or a named wall-clock zone, a timezone-data revision for wall clocks, and explicit handling of folds and gaps. The contract records this information for future evaluation.

A source revision records its preceding revision, public locator, issuer, scope, locale, known time and retention classification. Capture metadata records observation and receipt times, state, media, validator and allowed fingerprint information. A proposal links field evidence to the exact content-addressed capture and asserts values with digests. Known parameters, the provider consequence and any reset cutoff require their own matching assertions. A known status, unknown, conflict, historical, explicit disablement and nonapplicability are distinct. A claim of disablement or nonapplicability requires an assertion of that exact claim. Unknown, conflicting or historical mandatory semantics and all unsupported variants block synthetic publication. Provider consequences and internal admission are separate fields, with admission fixed to `not_authorized`.

The [accepted research CSV](../research/PROP_FIRM_MASTER_RULES.csv) is ingested as 146 raw observations. Each record preserves all 28 original cells, including source references, unknowns and research notes, and carries the digest of the pinned corpus. This path grants no policy authority. A review would still have to establish the rule's semantics, scope, current applicability and evidence rights. Offline example accounts and actors are synthetic.

## Research mapping

The table maps the [research families](../research/RULE_COVERAGE_AND_UNKNOWNS.md) to supported wire shapes. The last column highlights behaviors beyond those shapes. The unsupported registry retains the stable rule type, family, proposal and source capture, product and offline account scope, reason, required evidence, required capability and version, and review state. The canonical fixture includes an unsupported strategy-continuity entry whose authorization flag is false.

| Research family | Typed representation | Example requiring an unsupported entry |
| --- | --- | --- |
| Drawdown | Cash or fraction threshold with observation and reset clock | Trailing high-water lock transitions or interacting limits |
| Evaluation | Cash, fraction or count threshold | Multi-stage graduation with linked contingencies |
| Position risk | Cash, fraction or count threshold | Instrument-specific loss rules requiring contract multipliers and live repricing |
| Portfolio risk | Cash, fraction, count or scoped permission | Correlated netting and cross-account aggregation |
| Consistency | Fraction with explicit denominator or count | Payout-cycle resets and interacting consistency tests |
| News | Event window with explicit included edges and affected actions | Provider calendar exceptions and event reclassification |
| Sessions | Event window or scoped holding permission | Holiday and early-close calendar precedence |
| Order execution | Event window or count | Rolling execution-rate formulas and platform-specific sequencing |
| Prohibited strategies | Scoped permission | Provider discretion over behavioral classification |
| Automation | Scoped permission or count | Classification of signal lineage or execution delegation |
| Strategy continuity | Unsupported placeholder | Drift scoring or equivalence to an evaluated strategy |
| Multi-account | Count or scoped permission | Beneficial-owner matching and group-wide entitlement |
| Instruments | Scoped trading permission | Vendor symbol mapping and contract lifecycle |
| Payout | Cash, fraction or count threshold | Conditional split ladders and withdrawal calculations |
| Scaling | Cash, count or scoped permission | State-dependent funding ladder transitions |
| Lifecycle | Event window or count | Pausing and reinstating eligibility across multiple conditions |
| Identity compliance | Unsupported placeholder | Jurisdiction eligibility or identity verification |
| Costs and adjustments | Cash or fraction threshold | Composite fees and retroactive recalculation |
| Enforcement | Unsupported placeholder with separate provider consequence | Appeals and discretionary remediation |
| Policy governance | Unsupported placeholder | Precedence between contract versions, announcements and private terms |

## Candidate store and recovery

The isolated SQLite database uses application ID and schema version checks, strict tables, foreign keys, DELETE journaling, EXTRA synchronous mode, a bounded busy wait and `BEGIN IMMEDIATE` for writes. Record payloads, revision pointers and committed audit events append atomically. The write API checks stable IDs and canonical content for idempotency. Sources and account histories use explicit predecessor comparison. Publication rejects overlapping account intervals and cohort or scope mismatches. The store checks record digests during reads. A failed commit can be retried with the same operation and approval to determine whether it committed. Busy and unavailable results carry no authority.

Synthetic proposer and reviewer grants are bound to the exact product-scope digest. An approval additionally binds the entire request, including the account, predecessor, operation and interval. The reviewer must differ from the proposer. The store rejects reused approvals, expired approvals and retroactive transitions. A revocation is an append-only event that can supersede a future schedule. A rollback creates a new revision with fresh approval, a valid prior target and current interval eligibility. Historical lookup selects the latest qualifying sequence using both effective and known-at instants. It reports recorded, absent, expired, revoked or unavailable and uses a read-only connection. Audit history retains committed events and their digest references. Rejected attempts are returned to the caller.

A fresh candidate obtains its version only through initialization of an empty database. A version or identity mismatch fails closed. A later schema migration needs a reviewed versioned plan and an offline copy while writers are stopped. Verify SQLite integrity, every canonical record hash, relationships, audit order and equivalent historical lookups before switching to the copy. Retain the verified original as the recovery point. A coding rollback can use a revert commit. A database rollback requires a compatible verified snapshot, review of subsequent writes and preserved lineage. No existing ledger or account data needs migration for this candidate.

Synthetic actor grants test authorization logic. Production authentication, signing, key custody, tamper-resistant auditing, database access controls, retained content handling and tested backup recovery are future work. Process-exit tests cover the commit boundary. Power-loss behavior and production storage performance need separate evidence. The obligatory pre-Phase-8 storage performance gate and the separate Phase 3-D data gate still apply.

## RulesWatcher capacity scenarios

The [source register](../research/RULE_SOURCE_REGISTER.csv) contains 43 entries and 11 issuers in the approved launch set, with the remaining 35 entries and nine issuers retained for research. The expansion case uses all 78 entries from 20 issuers. `scripts/analyze_rule_evidence_capacity.py` strips fragments and counts distinct resolved URLs. The pinned register had 43 and 78 distinct URLs respectively. A shared URL counts once when scope, locale and permitted retrieval agree. Extraction can still split by context, so the one-extraction-per-changed-fetch scenarios may understate actual demand.

For N distinct URLs with A assigned to the six-hour cadence, regular daily fetches equal N + 3A. The mean adds one weekly discovery request per issuer and one monthly audit per URL, approximating a 30-day month. The stress column assumes one retry for 10% of requests. The coincident maximum assumes all discovery and audit work lands on one day and each request uses both retries. Extraction examples round up at a 25% change rate and show the all-changed case. These are modeled counts from the checked-in data, with no observed retry, change or cache-hit rates.

| Scope | Six-hour URLs | Regular fetches/day | Mean attempts with retry stress | Coincident day, no retries | Coincident day, both retries | Extracts, 25% / all changed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Launch | 0 | 43 | 50.61 | 97 | 291 | 11 / 43 |
| Launch | 5 | 58 | 67.11 | 112 | 336 | 15 / 58 |
| Launch | 15 | 88 | 100.11 | 142 | 426 | 22 / 88 |
| Launch | 43 | 172 | 192.51 | 226 | 678 | 43 / 172 |
| Expansion | 0 | 78 | 91.80 | 176 | 528 | 20 / 78 |
| Expansion | 5 | 93 | 108.30 | 191 | 573 | 24 / 93 |
| Expansion | 15 | 123 | 141.30 | 221 | 663 | 31 / 123 |
| Expansion | 78 | 312 | 349.20 | 410 | 1,230 | 78 / 312 |

The proposed daily budgets remain 100 attempts and 20 extractions. At launch with 15 six-hour sources, even the staggered mean exceeds the attempts budget under retry stress. A quarter of regular captures changing would need 22 extractions in that scenario. Expansion with five six-hour sources exceeds both proposed budgets under the same assumptions. Phase D design should stagger audit and discovery, prioritize active-account mandatory evidence, and defer lower-priority work within approved schedules. A spent budget records budget exhaustion, keeps the last validated time and allows freshness to expire. Affected new risk stays blocked pending fresh validated evidence and review. Protective authority has a separate path. A fetch or extraction alone cannot establish freshness or resume risk. Phase B supplies cadence, budget, source-health and freshness types. The [RulesWatcher design](../research/RULESWATCHER_V2_DESIGN.md) and owner authorization govern a later scheduler and adapter evaluation.

Strategy compatibility carries accept, resize, reject or unknown and separates the strategy stress drawdown estimate, actual headroom and proposed order risk. Accept and resize require a strategy-profile reference and a selected validated discrete size. The interface carries no risk authority. Full validation remains in Phases 9 and 12. Phase 6.5B awaits independent review and owner acceptance before any subsequent gate.
