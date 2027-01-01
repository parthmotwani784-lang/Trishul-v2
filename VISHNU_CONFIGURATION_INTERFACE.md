# VISHNU Configuration Interface — V10

**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Stage:** V0 design — dashboard configuration inventory and boundaries (V10)
**Verified baseline:** commit `eb60f493d304a03419e8dfd3364adc8162a50f59`

---

## 1. Purpose

Design V10: the configuration interface for VISHNU research, distinguishing four classes of configuration data — editable research configuration, observed runtime progress, immutable qualification evidence, and trusted approval decisions — without allowing arbitrary dashboard settings to override authoritative research and safety controls. Design document only — no product code. Reuses existing dashboard/risk/rules citations from the baseline only as reference; does not add dashboard server, notification provider, or credential store.

## 2. Existing baseline references (read-only)

| Component | Source | Role |
|---|---|---|
| Dashboard directory (baseline present) | `src/trishul/dashboard/` | Existing read-only dashboard contracts referenced by VISHNU |
| A08 artifact approval | `docs/adr/A08-immutable-artifact-approval.md` | Immutable artifact identity and approval boundary |
| StrategyRegistry | `src/trishul/a24/registry.py` | Trusted approval decisions (shadow/active/revoked) |
| ValidationRegistry | `research/backtesting/validation_registry.py` | Immutable qualification evidence |
| ResearchJob record | `research/backtesting/research_job.py: to_record/from_record` | Job configuration and runtime progress |
| BatchCheckpoint | `research/backtesting/scalable_screen.py: BatchCheckpoint` | Checkpoint/resume options and resume state |

## 3. Four classes of configuration data

### 3.1 Editable research configuration (user-settable)

Fields VISHNU accepts as editable research inputs (synthetic offline qualification only):
- Dataset selection, instrument, timeframe
- Strategy and feature selection
- Parameter search ranges
- Candidate and resource limits (`max_candidates`, `max_replays`, `batch_size`, `max_windows`)
- Training/validation/test windows
- Walk-forward settings
- Cost and slippage assumptions (`spread`, `max_fill`, `portfolio_limit`, `stress_spreads`)
- Validation policy
- Robustness policy
- Rule compatibility scope
- Compute provider (`LocalProvider` default; `MockKaggleProvider` optional)
- Maximum concurrent jobs
- Time and memory budgets
- Checkpoint and resume options
- Notification settings

Constraints: none of these override frozen V11 behavior, Guardian/Risk/Shiva authority, or safety limits. Editable configuration never authorizes runtime activation or orders.

### 3.2 Observed runtime progress (read-only, observed)

Progress observed during a running or completed research job, never directly editable:
- Job status (queued/running/completed/failed/rejected/deferred)
- Candidates screened, rejected, deferred, eligible
- Checkpoint/resume state (`BatchCheckpoint` digest-bound resume marker)
- Runtime budget consumption vs limits
- Current stage within the Night Backtester orchestration pipeline (if orchestrated)
- Last checkpoint timestamp

Progress is derived from `ResearchJob` records and checkpoint stores; it describes what happened, not what may be changed mid-run.

### 3.3 Immutable qualification evidence (content-addressed, write-once)

Qualification evidence that cannot be edited after creation:
- Dataset manifest identity: `Dataset.version`, `lineage`, `manifest_hash` (SHA-256)
- Strategy identity: `configuration_digest`, `identity`, `fingerprint`
- Feature key set used
- Engine version and freeze identity (frozen V11 at `d4a88159`)
- Research configuration and seed
- Validation methodology and results (screen/economic/validation/eligibility)
- Rejection reasons and `deferred_reason`
- Applicable rule evidence references
- `ValidationRegistry` attempts table (started/completed + `result_digest`)
- `reproducible_report()` SHA-256 payload digest

Any change produces a new artifact with a new digest; in-place mutation is fail-closed rejected by `ValidationRegistry` triggers and `StrategyRegistry` identity checks.

### 3.4 Trusted approval decisions (authoritative, reviewer-gated)

Approval decisions that only trusted reviewers can make:
- Approval/rejection of a proposed artifact via `StrategyRegistry.approve`
- Deployment: `shadow` or `active` (not automatic; `suspended` is research-level only)
- Account scope (bounded, unique accounts)
- Evidence digest (64-hex) attached at approval time
- Revocation via `StrategyRegistry.revoke`
- Activation boundary via `entry_fence(strategy, account)` and `LiveRuntime` active-only admission

Dashboard may display approval state but may not set or override it.

## 4. Configuration proposal (structure, design only)

```
ResearchConfig (editable):
  dataset: {instrument, timeframe, partition, start, end}
  strategy: {name, generator, components, parameter_ranges}
  features: [FeatureKey]
  screening: {max_candidates, batch_size, stress_spreads}
  validation: {train, test, step, folds, cost_assumptions}
  resources: {max_replays, max_windows, max_concurrent_jobs, time_budget, memory_budget}
  compute: {provider, checkpoint_resume, notification_settings}

RuntimeProgress (observed):
  job_id, status, candidates_screened, candidates_eligible,
  candidates_rejected, deferred_reasons, checkpoint_digest,
  stage, consumed_budget, last_checkpoint_at

QualificationEvidence (immutable):
  artifact_id, configuration_digest, manifest_hash, engine_freeze_id,
  research_config_digest, seed, eligibility, rejection_reasons,
  report_digest (SHA-256), created_at

ApprovalDecision (trusted):
  artifact_id, reviewer, evidence_digest, deployment,
  accounts, revoked_at, superseded_by
```

## 5. Boundaries

- Editable research configuration may not override safety limits or frozen-engine behavior.
- Observed progress is informational; writing to it is not permitted.
- Immutable qualification evidence is write-once; changes produce new digests.
- Trusted approval decisions are reviewer-only; dashboard display-only for approval state.
- No automatic promotion: configuration changes never auto-activate strategies.

## 6. Stop point

V10 configuration interface complete: four configuration classes, editable vs observed vs immutable vs trusted boundaries, content-addressed immutability, trusted-reviewer gating, no dashboard override of safety controls — mapped to baseline registry/validation_registry/research_job/BatchCheckpoint citations. No product code, no dashboard server, no notification provider, no credential store. Proceed to design document 11, then the design-review ZIP + manifest, then stop and await owner approval before V1–V6.
