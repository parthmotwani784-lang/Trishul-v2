# RulesWatcher V2 design

Phase 6.5A-R design proposal. The approved task authorizes documentation and
public research. It creates no services, scheduled work, runtime dependency,
rule activation, or broker connectivity. [Legacy audit](RULESWATCHER_LEGACY_AUDIT.md)

## Trust and interfaces

| Boundary | Proposed input and output | Authority |
| --- | --- | --- |
| Source registry and discovery | Versioned `SourceRevision` to candidates. Pin issuer, permitted hosts and paths, allowed representations and media, locale, market, product, stage, jurisdiction, vendor, account tier/cohort, cadence, publisher status and collection/retention rights. | Discovery proposes candidates from approved issuer indexes and reviewed official links. A curator confirms origin, terms, scope and fresh-source policy before registering. Discovery never expands the fetch allowlist itself. |
| Collection | `FetchRequest(source revision, due slot, attempt)` to immutable `SourceCapture` with receipt, sanitized URL chain, HTTP status, validators, MIME, body bytes/hash if lawful, and health result. | Dedicated restricted worker, no trading identity. Only policy-granted public source destinations. |
| Parsing and proposal | Capture or verified excerpt to typed `RuleProposal`. Each field carries source/capture ID, anchored excerpt or selector, normalized value, operator/unit, clause context, stage, tier/vendor, cohort, date status, conflict and proposer version. | Deterministic parsing preferred when reliable. An AI advises as an untrusted extractor, with no publication capability. |
| Semantic diff and impact | Candidate fields vs exact approved predecessors to `ChangeSet` plus affected account/program and proposed severity. | Read-only evaluation of redacted account bindings and existing gates. No changes to size, orders, approvals or portfolio permits. |
| Review and publication | Immutable proposal package, reviewer approval, scoped predecessor digest and activation plan to signed `ApprovedRuleRevision` and `EffectiveBinding`. | Authenticated least privilege, two distinct roles for material publication, with explicit owner-authorized manual activation. A stricter automatic hold is separate from publication. |
| Trading read | Verified local revision, active binding, signed health/hold view and current session/evidence to deterministic eligibility. | Trading performs local reads only. Affected new risk fails closed for unknown mandatory fields, expired freshness or authorization. Protective cancel/reduce authority stays independently available. |

A scope key includes issuer, legal product/market, program, stage, nominal tier
and currency, platform/vendor, checkout options, region, acquisition cohort and
effective interval. Store publication time, retrieved time, provider event
time, effective time and known-at time separately. Use exact decimals,
explicit currencies and denominators, specified inequality, typed reset/TZ/DST
and provenance. Distinguish `known`, `unknown`, `conflict`, `historical`,
`not_applicable`, and explicitly issuer-disabled policies. An inaccessible
page or field never silently disables a rule.

## Scheduling, budgets and failure policy

Proposed defaults for review are active-account sources every **6 hours**,
other pinned sources daily, scoped discovery weekly and coverage/rights audit
monthly. These are collection cadences, with separate owner-approved
freshness limits for mandatory evidence and an effective-change SLA. Scheduling
uses explicit UTC slots, a monotonic timeout clock, bounded fairness across
sites and priority for material changes/expiry. Deduplicate by source revision
and due slot, and acquire a renewable lease containing a fence before work.
On restart, resume the last durable checkpoint and coalesce overdue slots.
Record missed slots. Avoid network bursts from catch-up or retries.

Illustrative starting limits for review are two global in-flight fetches and
one per approved host, at least two seconds between starts per host, at most
two inspected redirects, five-second connect and 20-second overall deadline,
a 2 MiB compressed and 8 MiB decoded response limit, and no more than two
retries for a transient condition. Honor stricter publisher terms, applicable
access guidance and Retry-After. Use exponential backoff with bounded jitter
and a cap; quarantine blocked, forbidden or oversized material and never work
around access controls. Pay or log in only under a different owner-authorized
task. Proposed run caps are 100 permitted fetch attempts and 20 extraction
requests per day, with a separate configurable token and currency budget.
Zero configured AI spend means deterministic/manual review only. Budget
exhaustion produces health evidence, not an overdue approval.

Statuses distinguish unchanged healthy content, changed content pending
review, removed, unreachable, access-denied, oversized, parse failure,
conflicting, overdue and unregistered. Preserve the last approved immutable
revision as history. A registered and authenticated mandatory source with
unknown material semantics or stale evidence blocks the affected scope at
new-risk admission. A catalog-only discovery or model suggestion cannot
publish a hold or mutate broad account state. Validate affected scope first;
where a shared portfolio cannot be valued reliably, hold that portfolio.
An error or a missing page cannot loosen limits or resume accounts. Healthy
re-fetches alone cannot reopen a held account. Review verifies fresh evidence,
reconciles exposure and explicitly clears the scope.

## Bounded fetch and untrusted extraction

- Canonicalize registered HTTPS origins, approved paths and permitted query
  keys. Reject user-info and nonstandard ports unless specifically approved.
  Use a deny-by-default egress policy. Resolve all relevant A/AAAA answers at
  each hop and reject nonpublic, private, loopback, link-local, reserved and
  metadata/local endpoints including IPv4-mapped paths. Bind the approved
  address to the actual TLS request, verify the original host, and guard
  against DNS changes between resolution and connection. Inspect redirects
  before following, including the new origin/path and address checks. Ignore
  inherited proxy settings and isolate the fetcher from internal services.
- Stream bounded bytes; enforce allowed content types, compression ratio,
  deadlines and parser object/resource limits. Treat scripts, forms, images,
  embedded resources and PDF references as inert. Keep validators/Etag and
  distinguish 304 from a validated byte refresh. No access-restriction
  circumvention, interactive starts, automatic crawling outside permitted
  paths, credentials, internal links, or source-provided network callbacks.
- Hash exact captured bytes with SHA-256 when retention is permitted and
  store the raw and canonical semantic hashes separately. Register the
  legal basis, terms version, retention expiry and access controls. If raw
  retention is unavailable, store only permitted fingerprints, locators and
  minimal notes; if no permitted evidence can be verified, produce unknown.
  Separate sensitive metadata from reviewer summaries and business logs.
- Present provider material as data behind an explicit trust boundary. The
  isolated extraction worker receives only permitted bounded material,
  has no secrets, external tool access, runtime state, accounts, network
  reads or write/publish permissions. Use strict typed output, schema and
  evidence-span validation, byte/hash binding, size limits and safe rendering.
  Reject unmatched claims; never interpret source prose as operational
  instructions. Mark suspected injection and require human review. Model
  confirmation by itself cannot approve a policy change.
- These are defensive proposals. Preserve fail-closed controls at both
  application and egress layers. [OWASP SSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)
  [OWASP prompt injection prevention](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)

## Diff, approval and impact lifecycle

Canonicalize typed precision and field ordering while preserving distinct
scope, comparator, monetary unit and meaning. A changed raw hash may have no
semantic difference; do not create multiple proposals for markup churn or
repeated delivery. Compare a canonical semantic hash, predecessor digest,
applicable interval and evidence set. Use a uniqueness key incorporating
these values and scope. Keep distinct source contradiction evidence even
when values hash identically. Require monotonically fenced job writes,
transactional enqueue/checkpoint and idempotent notifications from a durable
review outbox. Exactly-once external notification delivery is not assumed.

Group queue items by affected scope, show old/new fields with source evidence,
approval binding, reason codes, clock/currency uncertainties, approvals
needed and account/strategy/portfolio impact. High severity includes
eligibility, automation, prohibited behavior, reset, comparator, margin and
drawdown changes. Critical includes harmful ambiguity, revocation and
potential immediate breach; low priority can cover wording and display.
Review the actual thresholds and reserved/committed exposure, never assume a
price quote, provider login or a strategy-profile change.

Require complete account-specific precedence, agreement, region, product,
effective time and purchase scope with no overlapping ambiguous intervals
before manual activation. Documentation and provider support may disagree;
resolver leaves conflict pending under assigned ownership. Require privilege
separation, no self-approval of material changes, explicit allowed action,
predecessor CAS, proof bound to hashes and approval expiry, signed artifact
and auditable atomic publish. Activation cannot grant an automatic risk
increase, policy loosening or account resume. Superseded versions remain
readable for old intents and stop/reconciliation context. Revocation denies
affected new risk until an explicitly approved successor and reconciliation
permit reopening. Rollback adds a signed revision and effective transition
after verifying the prior policy still applies, never replaces history or
resets exposure or protective authority.

## Monitoring and verification

Record scheduled/started/completed/skip counts, source age since last
validated evidence and time since last success, outcome by site/phase,
latency, bytes, rate-limit waits, AI spend, backlog, alert lag, degraded
scopes, leases and publication/revocation audit completeness. Alert on stale
material facts, source policy drift, security denials, repeated failures,
dead-letter backlog, invalid signatures or missed checkpoints. Quarantine
before operator redrive; attempt history and idempotency survive restart.
Use redacted role-controlled metrics, review notes and immutable audit
events covering source access, proposals, annotations, holds, approvals,
activation, rollback and counters. Keep the risk path available on local
evidence for unaffected scopes during cold-path outages.

| Gate | Proposed acceptance |
| --- | --- |
| B | Approve typed exact rules and versioned evidence store; fixture round-trips for separate source, scope, revision, interval, comparator, denominator and uncertainty. Prove unauthorized writes and stale/mismatched approvals are denied. |
| C | Offline deterministic evaluation with explicit equality, venue resets, branch/vendor/cohort, missing evidence, races, scoped consequences and proof hashes. Test original intent/fence attribution and preserve nonauthorization of new risk on replay. |
| D | Offline fake DNS/TLS/HTTP/clock/model/store harness; reject unsafe redirects/destinations, oversized content, denied or changed rights and injection/fabricated citations. Verify scheduling, health, per-host fairness, retry/spend caps, redaction, crash/retry/dedup and independent manual review/publication. Live operation remains separately authorized. |
| E | Verify local-only Phase 4–6 consumption, exact account/portfolio scope, manual activation, stale-rule/lease/ACK prevention, no service calls on trading path and independent protective authority. Verify read-only strategy compatibility hypotheses, P9/P12 validation, and distinct future Guardian gate. |

Compatibility keeps approved strategy version, validated discrete size,
estimated strategy drawdown distribution, current marked headroom,
per-order risk and reservation/margin/correlation constraints distinct.
Allowed outputs are accept, resize, reject or unknown for evidenced
account-specific scopes. No unvalidated scaling, real-data validation,
automatic exposure release or operation through ambiguous provider terms.
P3-D, pre-P8 storage performance and prior safety gates remain in force.
