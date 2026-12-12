# Prop firm research coverage and unknowns

Observed 2026-12-13 using public issuer websites, rule pages and firm-linked help
centers. The record covers all 20 requested firms across
30 scoped program or stage variants, with 103 rule observations
and 53 opened official sources (51 cited in the master).
The observation statuses are 67 documented, 32 partial,
3 conflicting and 1 historical. Forty-one future acceptance cases
are described. Coverage means the listed issuer publicly documented the
referenced product or historical edition. Current enrollment, regulator
status, trading capability, private agreements, payout performance and
actual account operation were outside the public verification. Archived
BrightFunded Classic content was kept as historical evidence.

## How to use these artifacts

- [Rule master](PROP_FIRM_MASTER_RULES.csv) records observed values,
  applicability, equality, reset semantics, upstream consequences, source
  locators and unresolved dependencies. `documented` describes public
  source evidence. `partial` means a relevant field remains unconfirmed.
  `conflict` preserves incompatible or ambiguous official accounts,
  `historical` is inapplicable to any unverified new purchase and
  `unknown` means the scope or evidence is absent. None grants policy activation.
- [Program comparison](PROP_FIRM_COMPARISON.csv) marks each family per
  program. A family can have more than one status if its records differ.
  `unknown` is an uncovered family, never permission or a claim that the
  provider has no rule. The master says explicitly when an option or
  stage has no published check.
- [Source register](RULE_SOURCE_REGISTER.csv) preserves requested and
  resolved URLs, titles, access dates and publication dates where pinned.
  Accounts require entitlement and authoritative terms at their purchase
  and decision timestamps.
- [Calculations and compatibility](RULE_CALCULATIONS.md),
  [enforcement](RULE_ENFORCEMENT_MATRIX.md), [edge cases](RULE_EDGE_CASES.md),
  [data requirements](RULE_DATA_REQUIREMENTS.md) and the
  [planned test matrix](RULE_TEST_MATRIX.csv) specify proposed engineering
  behavior and future validation. They do not claim provider implementation.

## Coverage by issuer

| Issuer | Program IDs | Rule observations | Master-cited sources |
| --- | --- | --- | --- |
| FTMO | FTMO-1, FTMO-2 | 12 | FTO, FTX, FTR, FTC, FTS |
| FundedNext | FN-2 | 6 | FN, FND, FNC, FNN |
| FundingPips | FP-2 | 5 | FP |
| The5ers | T5-HS | 5 | T5, T5D, T5G |
| Alpha Capital Group | AC-8, AC-10 | 5 | AC, ACD |
| E8 Markets | E8-S | 5 | E8, E8D |
| Goat Funded Trader | GO-2 | 4 | GO, GOG |
| Blue Guardian | BG-I | 5 | BG |
| Funded Trading Plus | FTP-E | 4 | FTP, FTPD |
| FXIFY | FX-2, FX-P | 4 | FXD, FX, FXW |
| City Traders Imperium | CT-2 | 4 | CT, CTD |
| The Trading Pit | TP-P | 4 | TP, TPP |
| BrightFunded | BF-B, BF-C | 7 | BR, BFD, BRH, BF |
| ThinkCapital | TC-I, TC-S | 3 | TC, TCD |
| Maven Trading | MV-2 | 4 | MV, MVF |
| Topstep | TS-C, TS-X | 5 | TS, TSD, TSC, TSS |
| Apex Trader Funding | AX-E, AX-P | 7 | AX, AXD, AXP |
| TradeDay | TD-Q, TD-F | 3 | TD, TDD |
| Take Profit Trader | TPT-E, TPT-C | 6 | TPT, TPTC, TPTL |
| My Funded Futures | MF-E, MF-D | 5 | MF, MFD |

## Coverage by rule family

| Family | Observations | Program variants with an observation |
| --- | --- | --- |
| drawdown | 29 | 25 |
| evaluation | 17 | 17 |
| position risk | 3 | 3 |
| portfolio risk | 1 | 1 |
| consistency | 8 | 8 |
| news | 6 | 6 |
| sessions | 3 | 3 |
| order execution | 1 | 1 |
| prohibited strategies | 1 | 1 |
| automation | 3 | 3 |
| strategy continuity | 1 | 1 |
| multi account | 4 | 4 |
| instruments | 1 | 1 |
| payout | 6 | 6 |
| scaling | 4 | 4 |
| lifecycle | 3 | 3 |
| identity compliance | 2 | 2 |
| costs adjustments | 2 | 2 |
| enforcement | 6 | 6 |
| policy governance | 2 | 2 |

## Priority unresolved evidence

1. Obtain the applicable agreement and explicit dated source hierarchy for
   thin or conflicting practices. Resolve City Traders Imperium's daily
   denominator, exact Prime CFD profitable-day equality, and the My Funded
   Futures default news wording. Keep older BrightFunded Classic separate.
2. Pin authoritative boundary snapshots and timezone rules for named
   server times, EST/CST shorthand, BrightFunded rollover windows,
   restricted news endpoints and purchase-date transitions. Request signed
   or independently reviewable fixtures in later authorized work.
3. Complete effective-date, balance-versus-equity and cash-flow semantics
   for every intended supported variant. Most public pages do not specify
   rounding, revision intervals, all contract sizes or vendor-dependent
   costs exhaustively.
4. Verify caps, symbol mappings, margin, conversions, classifications for
   restricted practices, lifecycle and payout/scaling for all variants the
   owner actually intends to support. The uncovered family cells remain
   explicit unknowns.
5. Preserve the pre-Phase 8 storage performance gate, the separate
   historical data gate and the prior safety requirements: position
   repricing and verified closes, continuous evidence, verified firm
   rules, Guardian and protective execution, and disk/power-loss resilience.

Phase 6.5A ends with source review and acceptance by the owner. The proposed
B, C and D gates in the enforcement matrix require separate review and
authorization. Guardian and all live policy decisions remain outside scope.

## Phase 6.5A-R coverage delta

The opening metrics above are the preserved Phase A snapshot. A-R adds
43 observations across all 20 firms, 25
official sources and 26 planned cases. Program count remains
30. Baseline to A-R totals are 103 to 146 rule
rows, 53 to 78 source entries, and 41
to 67 planned cases. Populated program-family
cells increase from 99 to 140 of 600,
and populated firm-family cells from 90 to 126 of
400. A cell counts scoped documented, partial,
conflicting or historical evidence only. Coverage never grants authority.

| Issuer | Phase A rows | A-R rows total | Baseline families | A-R families total |
| --- | --- | --- | --- | --- |
| FTMO | 12 | 14 | 9 | 11 |
| FundedNext | 6 | 7 | 5 | 5 |
| FundingPips | 5 | 7 | 5 | 7 |
| The5ers | 5 | 6 | 5 | 6 |
| Alpha Capital Group | 5 | 8 | 3 | 5 |
| E8 Markets | 5 | 6 | 5 | 6 |
| Goat Funded Trader | 4 | 5 | 4 | 5 |
| Blue Guardian | 5 | 7 | 5 | 7 |
| Funded Trading Plus | 4 | 5 | 3 | 4 |
| FXIFY | 4 | 6 | 3 | 5 |
| City Traders Imperium | 4 | 6 | 3 | 5 |
| The Trading Pit | 4 | 8 | 4 | 8 |
| BrightFunded | 7 | 8 | 7 | 8 |
| ThinkCapital | 3 | 5 | 2 | 3 |
| Maven Trading | 4 | 5 | 4 | 5 |
| Topstep | 5 | 7 | 5 | 7 |
| Apex Trader Funding | 7 | 12 | 6 | 9 |
| TradeDay | 3 | 6 | 2 | 4 |
| Take Profit Trader | 6 | 9 | 5 | 8 |
| My Funded Futures | 5 | 9 | 5 | 8 |

A-R prioritizes scoped automation and actual platform capability, permitted
copy direction, correlated trade ideas, request/fill boundaries, hedging,
inactivity, session tiers and payout state. Verify exact event, relationship,
instrument and account evidence rather than extrapolating to another plan.
Numeric guidance is distinct from limits. Terms without a proven account or
issuer clock remain unknown, and absent evidence does not mean the activity
is permitted or inapplicable.

Highest-priority remaining gaps include source hierarchy for the existing
denominator/equality conflicts, exact equity/reset and activation clocks;
actual account agreements, checkout options and machine eligibility; precise
broker event and failed-request counting, provider correlation grouping,
platform-specific instrument conversions, thin coverage of payout/scaling
and currency/vendor variants, and any outside the selected public plans.
Any future publication requires separately verified scope and approval.

[Legacy audit](RULESWATCHER_LEGACY_AUDIT.md)
[Design and B?E acceptance proposal](RULESWATCHER_V2_DESIGN.md)
