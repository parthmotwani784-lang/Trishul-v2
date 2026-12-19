# Phase 7.7 current-state Guardian shadow

This offline follow-up starts from draft PR #28 at `baa6731`. It uses
`admission_guard`, managed lease and eligibility checks, and the ledger's
existing read-only policy evaluation mode. A dedicated diagnostic ledger
opens SQLite in read-only mode, enables query-only mode and reads both offers
in one transaction. The proposed successor comes from the existing fixture
producers and durably reviewed evidence. The shadow reports scalars and never
passes a generated intent, receipt, authorization or proof into an execution
path.

The original decision is preserved as a strict current read of the immutable
original offer. The synthetic evidence also records the actual original
terminal result on a disposable copy of the same database. The comparator
uses the exact effect captured when the original evidence was valid, including
the selected profile, order terms, quantity and liability. A different amount
or profile is withheld even if current inputs make some other order feasible.

## Structural findings

| Forced condition | Observation |
| --- | --- |
| Healthy independent successor after clock advance | Strict original vetoed on changed Guardian evidence. Both current canonical checks and the exact original effect comparison passed. Reopening found no reservation. The simulated dispatcher refused the original for missing durable authority and recorded zero broker calls. |
| Full shared successor, fixed event time | Publishing the full two-account cut via the existing experimental operation changed the evidence predecessors. The original was vetoed and the shadow found the exact effect would still fit. This isolates predecessor identity from a time mismatch. |
| One shared member advanced its event time | The current successor could still fail `exposure_unreconciled`. A coherent request for one account cannot repair a mixed-time portfolio. |
| Only one exposure feed advanced | Guardian refused unavailable exposure. The shadow withheld the comparison. |
| Numeric liability increased | A current verified exposure increase withheld the old effect. This failure remains even when the supplied successor is causally coherent. |
| Missing frame, crossed session, revoked lease, original expiry | All were withheld. An independently supplied current witness cannot renew the original offer's window. |
| Disconnect, policy replacement, kill followed by a reviewed reset, queued protection | The shadow withheld each case. A healthy latest state after recovery was insufficient to show an unchanged authority history. |
| Original effect already recorded | Reopen returned the original durable effect. Shadow withheld duplicate economic action. |

The previous 20-cell diagnostic retained 1,488 offers. In the optimized
coherent ten-shared arm, 24 eligible refusals were `exposure_unreconciled`,
eight were `reconciliation_pending` and six were `guardian_evidence_changed`.
The deterministic controls show which mechanisms can generate those labels.
They do not assign individual historical refusals to a counterfactual or count
shadow passes as admissions. Genuine publication conflicts and obsolete offer
bindings survive the cache optimization. The next structural experiment can
publish a complete verified cut upstream before constructing a *new* offer
and retain every original offer already in flight for its actual outcome.
Authorizing scoped revalidation requires the separate decision described in
the safety contract. [Prior matrix and fixture evidence](../follow-up/REPORT.md)

## Verification and reproduction

The deterministic cases assert an unchanged logical ledger before and after
shadow evaluation, and reopen the same durable file to reconcile the original.
The query-only failure test attempts a mutation through the comparison
connection and verifies that SQLite refuses it. Existing simulated dispatch,
exact collective allocation, protection priority and lost-acknowledgement tests
cover the active safety boundaries. They do not prove a future authority
contract or physical power-loss recovery.

```powershell
rtk proxy $python -I -B docs/research/phase-07-7-closure/scoped-revalidation/reproduce.py $output
```

Use locked standard CPython 3.14.11. The deterministic output records original
and successor digests, deadlines, exact outcomes and current account and
portfolio constraints, indexed exposure cuts, timing and protection state.
The three-account grouping replay records real transaction counts and exact
liability/reopen assertions, without retaining latency. Neither the synthetic
positive comparisons nor the grouping replay are throughput evidence.
[Deterministic evidence](deterministic_results.json)

[Proposed safety contract](SAFETY_CONTRACT.md) ·
[Separate grouping proposal](GROUPING_PROPOSAL.md) ·
[Isolated benchmark handoff](ISOLATED_WINDOW.md)
