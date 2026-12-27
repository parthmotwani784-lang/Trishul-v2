# VISHNU Strategy Artifact and Approval Design — V5

**Workstream:** VISHNU (TRISHUL V2 strategy research & qualification)
**Stage:** V0 design — artifact and approval lifecycle (V5)
**Verified baseline:** commit `eb60f493d304a03419e8dfd3364adc8162a50f59`

---

## 1. Purpose

Design V5: the immutable strategy artifact and approval lifecycle for VISHNU. Design document only — no product code. Reuses existing A24 artifact/registry mechanisms (A08) rather than building a second registry. VISHNU produces artifacts; approval and activation remain separately gated.

## 2. Existing baseline contracts reused (V5)

| Mechanism | Source | Reuse decision |
|---|---|---|
| Content-addressed strategy identity | `strategy_v5.py: ExecutableStrategy.configuration_digest`, `.identity`; `strategy_v6.py: ComposedStrategy.identity` | Reuse unchanged |
| Strategy fingerprint | `src/night_backtester/contracts/research.py: ResearchStrategy.fingerprint` (SHA-256), `.identity` (uuid7 + fingerprint) | Reuse unchanged |
| Immutable registry (proposed→shadow→active→revoked) | `src/trishul/a24/registry.py: StrategyRegistry` | Reuse unchanged |
| Approval record | `strategy_v5.py: Approval` (strategy_id, configuration_digest, reviewer, evidence_digest, deployment) | Reuse unchanged |
| Trusted reviewers | `StrategyRegistry.__init__(reviewers: frozenset)` | Reuse unchanged |
| Account scope | `StrategyRegistry.approve(accounts: tuple, 1..100 unique)` | Reuse unchanged |
| Revocation | `StrategyRegistry.revoke()` | Reuse unchanged |
| Entry fence (activation boundary) | `StrategyRegistry.entry_fence(strategy, account)` | Reuse unchanged |
| Immutable validation journal | `validation_registry.py: ValidationRegistry` (immutable triggers) | Reuse unchanged |
| Deterministic job manifest | `research_job.py: ResearchJob.to_record()` / `from_record()` (`trishul.research.job.v1`) | Reuse unchanged |
| Reproducible report digest | `validation_v3.py: reproducible_report()` (SHA-256 payload digest) | Reuse unchanged |
| Result schema | `trishul.research.result.v1` | Reuse unchanged |
| A08 decision | `docs/adr/A08-immutable-artifact-approval.md` | Governing direction |

## 3. V5 artifact design

### 3.1 Immutable candidate strategy identity

A VISHNU strategy artifact binds:
- strategy name + version
- configuration digest (`ExecutableStrategy.configuration_digest` / `ComposedStrategy.configuration_digest`)
- feature hashes (the `FeatureKey` set used)
- dataset manifest identity (`Dataset.version`, `lineage`, `manifest_hash`)
- engine version and freeze identity (frozen V11 at `d4a88159`)
- research configuration and seed
- validation methodology (train/test/step, folds, cost assumptions)
- qualification evidence (screen/economic/validation results)
- rejection reasons (if rejected)
- applicable rule evidence (References to RulesWatcher/rule evidence contracts)

Identity = SHA-256 over the canonical artifact JSON (existing pattern: `strategy_v5.digest`, `ResearchStrategy.fingerprint`, `ResearchJob.job_id`).

### 3.2 Artifact immutability

Once registered, an artifact is content-addressed and immutable:
- `ValidationRegistry` SQLite triggers forbid update/delete of datasets, strategies, source_identity.
- `StrategyRegistry` rejects `identity` conflicts (`immutable strategy identity conflict`); `configuration` must match on repropose.
- `BatchCheckpoint` rejects resume when candidate order/identity changed or payload digest mismatched.

Design: VISHNU artifacts are stored by digest; any modification produces a new artifact with a new digest (new version), never an in-place change.

### 3.3 Approval vs activation separated

Following A08:
- Research approval (VISHNU artifact + evidence) is distinct from environment activation (A24 deployment {shadow, active}).
- `StrategyRegistry.approve()` sets deployment `shadow` or `active`; requires trusted reviewer + evidence digest + bounded unique account scope.
- `StrategyRegistry.entry_fence(strategy, account)` serializes activation with revocation of the exact version.
- VISHNU grants no runtime activation or financial authority automatically.

### 3.4 Rejection reasons and evidence

Rejected candidates preserve evidence: `screen()` `reasons`, `screen_batch` ranking, `run_research_job` `eligibility`/`deferred_reason`, `ValidationRegistry` attempts table (started/completed + result_digest). Rejected and incomplete artifacts are preserved for research memory (not deleted).

### 3.5 Revocation and supersession

`StrategyRegistry.revoke()` sets deployment `revoked` and records in `a24_revoked_active`. A superseded strategy is a new artifact (new digest/version); the old artifact remains for traceability. `approval(historical=True)` can read revoked records.

Design: VISHNU artifacts record revocation/supersession; stale approvals do not authorize materially changed strategies (digest mismatch fails closed).

### 3.6 Trusted approval requirements

- Reviewer must be in `StrategyRegistry._reviewers` (frozenset of trusted synthetic reviewers).
- Evidence must be a 64-hex digest (`re.fullmatch(r"[0-9a-f]{64}", evidence)`).
- Proposer ≠ reviewer (`row[1] == reviewer` → PermissionError "strategy review mismatch").
- Deployment ∈ {shadow, active}; `suspended` exists in `strategy_v5.Approval` but A24 approve only allows shadow/active.

## 4. Artifact contents (proposed structure, design only)

```
StrategyArtifact = {
  artifact_id: sha256,              # content-addressed
  strategy: {
    name, version, instrument, timeframe,
    configuration_digest, identity, fingerprint,
    generator: "rule" | "data",
    components, required_features, risk_configuration, lineage,
  },
  dataset: {
    version, instrument, timeframe, partition,
    start, end, availability_cutoff, lineage, manifest_hash,
  },
  feature_keys: [FeatureKey, ...],
  engine: {
    name: "frozen V11",
    version: "d4a88159",            # freeze identity
    adapter: "V11JobExecutor / run_research_job",
  },
  research_config: {
    seed, train, test, step, max_candidates, max_replays,
    spread, max_fill, portfolio_limit, stress_spreads,
  },
  validation_methodology: {folds, purge_embargo, cost_assumptions},
  qualification_evidence: {
    screen: {...}, economic: {...}, validation: {...},
    eligibility: "screened|rejected|deferred|awaiting_independent_review",
    deferred_reason: ... | null,
  },
  rejection_reasons: [...],         # empty if not rejected
  rule_evidence_refs: [...],        # references to RulesWatcher contracts
  approval: {
    reviewer: ... | null,
    evidence_digest: ... | null,
    deployment: "proposed"|"shadow"|"active"|"revoked"|null,
    accounts: [...],
  },
  created_at: datetime (UTC),
}
```

## 5. Approval lifecycle states

| State | Meaning | Transition authority |
|---|---|---|
| proposed | Artifact registered, not reviewed | VISHNU (research) |
| shadow | Approved for shadow (non-executing) | Trusted reviewer via A24 `StrategyRegistry.approve` |
| active | Approved for active signal emission | Trusted reviewer via A24; `LiveRuntime` requires active |
| revoked | Revoked | Trusted reviewer via `StrategyRegistry.revoke` |
| suspended | Research-level suspension | `strategy_v5.Approval.deployment = "suspended"` (research only) |

No automatic promotion from profitable backtest to approved runtime activation. A qualification result is not permission to trade.

## 6. Safety invariants (V5)

1. **Digest-bound artifacts:** artifact_id = SHA-256 of canonical artifact JSON; any field change yields a new artifact_id.
2. **Approval requires digest match:** `StrategyRegistry.approve` requires `row[0] == strategy.configuration_digest`.
3. **Reviewer ≠ proposer:** enforced by registry.
4. **Activation boundary:** `LiveRuntime` admits only `approval.deployment == "active"`; `entry_fence` serializes with revocation.
5. **Stale approval rejected:** `BatchCheckpoint` and `StrategyRegistry` fail on identity/configuration mismatch.
6. **No automatic trade authorization:** VISHNU emits research evidence only; `TradeSignal` emission requires active A24 approval + Guardian/Risk/Shiva authority.

## 7. Stop point

V5 artifact and approval design complete: artifact contents, immutability, approval-vs-activation separation, rejection/revocation/supersession, trusted approval requirements, lifecycle states, safety invariants — all mapped to baseline A24/validation_registry/research_job contracts. No product code, no second registry. Proceed to design documents 9–11, then the design-review ZIP + manifest, then stop and await owner approval before V1–V6.
