# Phase 4 Firm Intelligence

Phase 4 implements offline synthetic rule replay under ADRs A03 and A04. The
rule model is an immutable versioned contract. A rule identifies a firm,
program and phase, source reference and SHA-256, verification state, revision,
effective UTC interval and account currency. The binding pins the canonical
rule SHA-256 to one offline account and an opening time. Exact fixed-point
strings are the wire representation for money and fractions. A fraction of
0.05 means 5%. The start of the effective interval is inclusive and its end is
exclusive. Policy and observation records can be validated and encoded using
the existing contract functions.

## Evidence and drawdown

- Supply a contiguous account/program/currency/rule-bound observation sequence
  beginning with number 1 at the exact binding opening time. Each observation
  supplies an event timestamp and a receipt timestamp. Replay sorts visible
  observations by sequence, attributes them by event time and coalesces exact
  re-receipts. Conflicting evidence, sequence gaps and event-time inversions
  make evaluation unavailable. The latest event must be younger than the
  configured maximum age at the requested cutoff.
- Gross balance includes external cash flows and excludes fees. Gross policy
  uses that balance, and net policy subtracts cumulative fees. Neutralized
  policy subtracts signed cumulative external cash flows measured from the same
  origin. Equity adds the reported floating P&L to the adjusted balance.
  Missing required amounts and decreasing cumulative fees make evaluation
  unavailable.
- A disabled daily or overall limit is represented by null. Static anchors are
  the opening account or firm-day value. Intraday trailing anchors track the
  highest observed adjusted value within the applicable scope. Overall
  end-of-day trailing can raise its anchor only from the exact reset snapshot.
  Daily loss restarts at reset, and the reset observation opens the new firm day.
  Fractional limits multiply the positive anchor by the specified fraction.
  The rule spells out whether equality itself breaches the threshold.
- The reset schedule pins the IANA database package release in its digest,
  a local hour and minute, a
  first, second or reject fold policy, and a reject gap policy. Each boundary
  following opening requires evidence at its exact UTC instant when a daily
  limit or overall end-of-day trailing is active. The current
  synthetic scope uses calendar days, including weekends. Opening mid-day
  establishes the first partial day's baseline. Later missing boundary
  snapshots and unresolvable local times fail closed.
- A complete replay yields current assessments, any observed breach reason
  and the earliest breach timestamp. A breach in a closed day remains
  reportable in subsequent complete replays. Unavailable results carry a
  reason, including stale evidence, unresolved reset, missing money, or a
  mismatched binding.

## Review and rollback

Executable fixtures use invented accounts, policies and source evidence.
Provider schedules, verified source publication and migration across active
revisions require separate evidence and approval. Synthetic replay assesses
only supplied observations. It cannot certify intrainterval highs or losses
or infer missing boundary snapshots. Production event continuity, quote
selection, durable account state and protective authority remain pending
under their own gates.

Keep the foundation workflow and dependency lock as accepted. If review rejects
this branch, leave its pull request unmerged. If the change has already been
merged, revert the reviewed Phase 4 change in a separate pull request and run
the same installed-wheel acceptance on both platforms.
