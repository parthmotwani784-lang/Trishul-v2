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
