# A10 — Brahma prediction and regime policy

**Status** DIRECTION APPROVED — 2026-12-11; detailed acceptance and implementation gates pending

**Revision** 0.1, 2026-12-11

**Decision owner** Project owner, with research and risk review

## Context

Phase 0 found heuristic regime descriptors, without calibrated predictor or authorized execution contract. [Pinned verification](../migration/12_phase_zero_verification.md)

## Proposed decision

- Keep independent offline regime and prediction research. Bind every feature and prediction to availability time, target horizon, input data digest, model revision, confidence and freshness metadata.
- Use chronological offline evaluation and calibration. Specify behavior for drift, missing inputs, stale/out-of-scope output and unsupported regimes. Use model rollback and retain versioned manifests and results.
- Provide descriptive research features while execution influence remains disabled. Any later influence requires a separate approved decision policy that consumes validated metadata, is reproducible, and cannot bypass Guardian/Risk Authority.
- Record operator-controlled activation and rollback of an approved model policy, distinct from research visibility.

## Alternatives considered

A heuristic baseline is useful for comparison. Immediate use in live or demo routing would conflate research inference and trading authority.

## Consequences and unresolved details

Temporal features and calibration introduce data and version management. Model quality thresholds, drift method, retraining cadence and fallback policy remain open.

## Acceptance and owner approval

Approve labels, holdout and quality criteria. Test model digest parity, temporal availability, calibration, stale and missing behavior, and disconnection from execution prior to separate promotion approval.

Direction approved by owner on 2026-12-11. Detailed policy, acceptance evidence and dependent phase authorization remain pending. This record proposes the contract and acceptance evidence. It grants no implementation or trading authorization.
