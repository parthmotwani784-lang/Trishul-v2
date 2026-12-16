# Firm Intelligence and Risk Authority integration

```mermaid
sequenceDiagram
 participant B as Synthetic replay
 participant A as Future scoped policy adapter
 participant P as Accepted PolicyLedger and Guardian
 participant V as Validation evidence
 B->>A: Account, scoped evidence, event and availability time
 A->>P: Reviewed admission with current checkpoint and policy
 P-->>A: Committed, denied, busy, unknown or conflict
 A-->>B: Explicit per-account outcome
 B->>V: Decision, revisions, unknown and retained lineage
```

`PolicyAdapter` describes the future boundary and `MockPolicy` always returns unknown. A caller must refuse new risk on unknown and retain the separate protective path. The mock is not wired into the legacy prototype's boolean test hook. Future offline integration should use accepted `firm_intelligence.evaluate`, `rule_evidence.evaluate_at`, `PolicyLedger.reserve_policy` and Guardian on synthetic isolated stores with valid evidence, scope, lease and review. Capture manual, automatic and hybrid policy revisions and all unavailable rules. Never translate unsupported checks into a pass.

Daily, overall, floating and trailing drawdown, consistency, news, sessions, exposure, maximum risk, minimum days, prohibited behavior and account restrictions depend on actual reviewed policy and inputs. Phase 7.7 safety fixes and the independently reviewed F1/F2 correction are separate dependencies. This prototype has no compliance authority.

