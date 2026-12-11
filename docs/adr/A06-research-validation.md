# A06 — Research provenance and chronological validation

**Status** DIRECTION APPROVED — 2026-12-11; detailed acceptance and implementation gates pending

**Revision** 0.1, 2026-12-11

**Decision owner** Project owner, with research and validation review

## Context

D04/D05. Legacy validation overlaps dates and falls back to different implementations. [Pinned verification](../migration/12_phase_zero_verification.md)

## Proposed decision

- Pin strategy revision, typed hypothesis and exact executable identity, parameters, code/content digest, dataset/feature manifests, time and cost assumptions, engine versions, rule revisions and approval evidence.
- Resolve implementation through an explicit registry. Unsupported algorithms, parameters and invalid timing fail the gate. Verify signal and fill trace parity only for engines with matching semantics.
- Separate chronological train, tune, validation and locked final holdout. Apply purge/embargo as appropriate to feature and label horizons. Restrict holdout access, freeze inputs before final evaluation and log any separately approved re-evaluation.
- Propose ten gates in blueprint order: schema/identity, data quality, causal/no leakage, fast screen, event replay, robustness, locked holdout, prop compliance, forward paper evidence and independent approval. Map statistical significance, Monte Carlo and portfolio-fit evidence explicitly before setting thresholds or paper duration.
- Publish reproducible manifests, seeds, diagnostics and results. Historical profitability can guide research prioritization; it cannot satisfy a V2 validation gate.

## Alternatives considered

Importing legacy approvals expedites review but risks validating a different algorithm or contaminated holdout. A single engine is a useful first screening reference with independent parity still needed where required.

## Consequences and unresolved details

Repeatable manifests and holdout governance constrain ad hoc exploration. Open decisions include exception handling, forward period, drift/revalidation and multi-engine equivalence.

## Acceptance and owner approval

Reject overlap and stale evidence, verify prefix invariance, exact mapping and output identity, and prohibit promotion with missing required gates. Research owner approves gate mapping, thresholds, folds and paper evidence.

Direction approved by owner on 2026-12-11. Detailed policy, acceptance evidence and dependent phase authorization remain pending. This record proposes the contract and acceptance evidence. It grants no implementation or trading authorization.
