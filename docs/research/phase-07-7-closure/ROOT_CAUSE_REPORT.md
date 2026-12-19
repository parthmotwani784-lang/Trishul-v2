# Phase 7.7 root-cause verification

Source review used draft PR #28 at `6dfdb8c`. The probes ran with standard CPython 3.14.11 and SQLite 3.55.0 using temporary synthetic stores. Diagnostic timings reflect a non-isolated host. [Raw controlled results](diagnostic-root-causes.json) and [reproduction driver](root_cause_experiments.py).

## Controlled observations

| Probe | Observed outcome | Scope |
| --- | --- | --- |
| Peer admissions without maintenance | Both peer admissions committed with independent portfolios and with one shared portfolio. Shared peers lost cache currency after the first reservation. Their Guardian heads and ready exposure remained unchanged, and the original peer offers still cleared Guardian. | Reservation INSERT advances shared admission revisions without marking verified exposure for reconciliation. Peer reservation alone did not cause the hypothesized Guardian evidence conflict. |
| Maintenance without peer admissions | A checkpoint, two exposure feeds and a Guardian observation committed. The maintained account's old offer returned `guardian_evidence_changed` even after cache refresh. A fresh evidence-bound read cleared. The other four independent accounts retained their cache and revisions. In the shared fixture, preparation became stale for all five. | Cache freshness and original-offer authority are different checks. The revision dependency is real. A broad independent-portfolio cache invalidation defect was not reproduced. |
| Overlap | The probe paused maintenance after its checkpoint became visible and before the first exposure feed, then submitted a peer offer. That peer and the second peer both committed in each layout. The maintained account's old offer was refused in both layouts. | One deterministic interleaving permits unrelated progress. The regular burst replay retains additional interleavings and reports shared exposure and reconciliation refusals. |
| Stable snapshot reuse | Across ten unchanged-state pairs, the checked cached snapshot equaled the rebuilt and checked snapshot. Median read-check time was 10.08 ms and median rebuild-plus-check time was 36.26 ms. The peer and maintenance arms show where reuse is unsafe. | Single diagnostic fixture. Measure conditional reuse at specific call sites and preserve the pre-reserve refresh after portfolio mutation. |
| Group transactions | Five independent commits used five write transactions. The prepared group used one and committed all five in each clean layout. A stale maintained offer was refused while the other four committed. The public batch API used one transaction and committed five shared accounts with `max_group_size=2`. | Existing group commit is real. The public size parameter has no effect in this revision. The tested group returns per-offer outcomes while its committed effects share a transaction. |
| Restart and exact accounting | Every transaction probe checked exact liabilities on a reopened ledger and reconciled each original request as `replayed` if committed or `absent` if refused. | Synthetic durable state checks. Process interruption, device power loss and production recovery remain open. |

## Historical singleton and residual fixture skew

The [historical replay](diagnostic-historical-singleton.jsonl) used source and harness `6581aa8`, fixture `e3514c7`, and the archived Stage A cell 0002 configuration. It reproduced **0/6 prospectively eligible** admissions. Three eligible offers returned `guardian_evidence_changed` and three returned `guardian_hold`. All six ineligible offers also returned `guardian_hold`. The historical maintenance emitted 18 `checkpoint_or_policy_unverified` observations. The fixture records original offers before maintenance starts. The existence of a clock defect does not account for every original-offer refusal.

The [current normal-traffic singleton](diagnostic-current-singleton-normal.jsonl) also recorded **0/6**. The six eligible offers returned four `admission_predecessor_changed` and two `guardian_evidence_changed`. Its 16 maintenance observations all verified. All 20 Guardian observations in the current burst singleton also verified.

The paired clock probe ran both the historical maintenance function and the current function on the current runtime. It reused each at zero elapsed fixture seconds and after two seconds, three times per condition.

- At zero seconds both maintenance variants produced aligned exposure and a fresh offer committed.
- At two seconds the historical function published a 12:00:02 checkpoint with 12:00:00 exposure and put Guardian on hold. The current function published exposure at the checkpoint time and Guardian verified it. The original evidence still failed its exact binding.
- A new offer with the refreshed evidence digests but the old 12:00:00 request snapshot cleared the read-only Guardian check and was denied `checkpoint_not_current` by reservation. Changing only the timestamp on the synthetic snapshot yielded `unverified_operational_evidence` because the operational frame remained at the old time. A separate copy with a reviewed matching frame and aligned snapshot committed. This isolates a residual fixture skew that can affect current eligibility. It does not reclassify observed original-offer refusals as clock failures.

## Source corrections

The earlier handoff attributed peer invalidation to exposure-state changes, described the existing batch as per-account writes, and called the intentional pre-reserve refresh a cache defect. The corrected [reuse audit](REUSE_MATRIX.md) identifies the actual triggers, grouped write and revision checks. The earlier experiment script pointed at the docs tree, mixed the fixture namespaces, passed a `PolicyAdmission` where account identity was required and left its group experiment incomplete. It now reuses canonical seed, maintenance, eligibility, contention instrumentation and liability checks, with assertions for the controlled results.

The evidence supports investigating repeated cache work and coherent fixture preparation before scheduling or partition changes. No timing sample identifies one exclusive system-wide cause. The [review sequence](IMPLEMENTATION_SEQUENCE.md) records the owner decisions.
