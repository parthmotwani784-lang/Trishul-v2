# Prop firm rule calculations and compatibility

The master CSV records dated observations from official public sources.
The examples below explain differences that affect the proposed design.
An observed rule remains research evidence until the account agreement,
purchase options, and effective revision are confirmed.

## Capital protection

Use exact account-currency amounts and decimal fractions, with an explicit
comparison operator. Store the anchor, the amount denomination, the metric
being tested and the event that advances state separately.

| Calculation | Proposed representation | Source-backed example |
| --- | --- | --- |
| Fixed overall floor | `initial - fraction * initial` or `initial - fixed_cash` | FTMO 2-Step uses a fixed 10% allowance. [FTMO objectives](https://ftmo.com/en/trading-objectives/) |
| Daily fixed amount against changing anchor | `reset_balance - fraction * initial`, or a verified equity or max-of-both anchor | BrightFunded's newer method uses the higher reset value and an initial-size allowance. Its current plan guide gives a rollover window. [Daily permitted loss](https://help.brightfunded.com/en/articles/12291765-how-does-my-daily-permitted-loss-work) [Bright evaluation rules](https://help.brightfunded.com/en/articles/18450320-2-step-bright-evaluation-rules) |
| Daily changing amount against changing anchor | `max(reset_balance, reset_equity) * (1 - fraction)` | Maven's Standard 2 Step example uses the higher value for both roles. [Maven FAQ](https://maventrading.com/faqs) |
| EOD trailing with intraday enforcement | `max(prior eligible EOD balances) - allowance`, capped or locked only where scoped evidence says so | Apex separates vendor-specific evaluation caps from the PA lock and enforces the active floor intraday. [Apex EOD drawdown](https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-drawdown-explained/) |
| Intraday trailing | Advance only from the configured real-time metric, then evaluate every applicable observation | Classic has EOD drawdown in Test and PRO+ and intraday drawdown in PRO. [Take Profit Trader plan comparison](https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40739474201501-Classic-vs-EOD-vs-Intraday-Which-Plan-Is-Right-for-You) |
| Floating loss trigger | Compare aggregate in-scope open P&L to a fixed or account-derived allowance, with event deduplication | Goat Guard tracks purchase cohorts and position-set triggers, and can reduce profit split before a hard breach. [Goat Guard](https://help.goatfundedtrader.com/en/articles/10742107-what-is-goat-guard) |

With synthetic initial capital of $100,000 and a higher reset value of
$107,000, a 4% initial-size allowance yields a $103,000 floor. A 4%
reset-size allowance yields $102,720. Under a below-only comparator,
equality with a floor is inside the researched boundary. A touch-or-below
comparator breaches at equality. Internal new-risk buffers are a separate
policy and can be stricter. When a source says both "stay above" and
"falls below", retain the equality uncertainty.

Track original balance, adjusted balance, marked P&L, equity, swaps,
commissions, fees, credits, deposits, withdrawals and reward debits as
distinct inputs. Use exact snapshot times. Handle opening gaps, simultaneous
adjustments and late events by their effective event time and availability by
receipt time. A prior checkpoint is insufficient evidence for a missed
boundary. A trailing floor can increase even when an intraday loss
allowance has not been recalculated.

## Qualification, consistency and payout

Targets can be fraction-of-initial or fixed cash, can require flat
positions, and can depend on days that meet an explicit trading or net-profit
definition. Store profitable-day cutoff, equality, minimum qualifying
profit, permitted counts and phase. For a best-day ratio, define the
denominator before evaluating it. A highest positive day of 300 with total
positive days of 600 and cumulative net profits of 400 produces 50% and
75% respectively. FTMO 1-Step uses positive-day profit, while Topstep
Combine describes the best day relative to cumulative total profit and
increases the qualifying target when applicable. Model the target increase
separately from a loss breach. [FTMO objectives](https://ftmo.com/en/trading-objectives/) [Topstep consistency](https://help.topstep.com/en/articles/8284208-consistency-at-topstep)

A payout query must pin eligibility timestamp, countable days, net cycle
profit, split, minimum, maximum, buffers, and the payout event that changes
the state. Compare cross-multiplication for exact ratios, with an explicit
undefined outcome when the denominator is zero or negative. A payout,
withdrawal, refund, reset or approved scaling event can create a new rule
or balance state. Capture the authoritative successor record before
recomputing exposure.

## Strategy-to-account compatibility proposal

Treat these as proposed interfaces for later reviewed phases. Keep tagged
source observations separate from internal safety margins. No schema,
evaluator, or enforcement change was made in Phase 6.5A.

| Proposed input | Required evidence |
| --- | --- |
| Validated strategy risk profile | Strategy code/parameter and dataset digests, approved instrument and execution model, sample window and holdout, signed review, exact discrete sizes, daily/overall/trailing drawdown distributions and stressed tails, mark-to-market path and correlations. Include spread, commissions, slippage, gaps, price-limit behavior, leverage, currency and scenario percentile/sample size. |
| Account and policy context | Verified owner/environment/session/fence, rule and approval revisions, tier and enabled grants, venue/platform and contract economics, official clocks and calendars, currency/FX rate, current daily and overall headroom, portfolio exposure, pending reservations, unknown ACK and reconciliation status. |
| Proposed order and constraints | Entry, stop, side, limit or order lifecycle, quantity grid and minimum/maximum, per-order and correlated risk, remaining margin after the order, price/quote freshness, Guardian state and separate protective authority. |
| Decision evidence | Input hashes, varied candidate size, exact limiting constraints, verified units, evaluated scenario envelope, current exposure and expiry, deterministic reason codes and unresolved source fields. |

1. Reject known incompatible behavior or unauthorized symbols, products,
   venue mappings, holding periods, order types, copying or automation.
   A CFD signal cannot be mapped to a futures contract by symbol alone.
2. Return `unknown` for missing, stale, ambiguous or unsupported evidence.
   The execution boundary denies new exposure on `unknown`. Guardian
   can veto new risk independently of the strategy or firm result.
3. Compare a validated proposed risk profile to the account's rule family
   and to remaining actual headroom after separate pending and committed
   exposure, costs and buffers. Check verified available and proposed margin,
   account and portfolio currency, risk per trade/idea, and correlated
   exposure. Strategy drawdown is a distribution or stress estimate, actual
   drawdown is observed state, and per-order stop risk is a prospective
   monetary bound under a specified fill model. Preserve all three.
4. Return `accept` for the exact size if supported and all gates pass.
   Return `resize` only with a separately validated size from the account's
   discrete quantity grid. Recompute and revalidate its costs, margins,
   contracts and aggregate constraints. Return `reject` if evidence
   establishes no eligible size or an explicit prohibition. Never uplift a
   below-minimum order or infer that halving volume halves tail drawdown.
5. Lock the decision to its evidence, duration and revisions. At the Phase 5
   write boundary, re-read current account and portfolio headroom and fencing
   before atomically reserving. A replay supplies historical evidence only.
   Expired authority, storage uncertainty and conflicting broker evidence
   block additional risk. Independent authorized cancel or protective work
   retains its own path.

The illustrative 5% and 3% daily limits and 4% strategy drawdown estimate are
invented values. A 4% estimate leaves at most a nominal 1-point difference
against a 5% rule under like-for-like units, before any costs, buffers or
stress risk. That difference cannot authorize a trade. The same profile
exceeds a 3% bound on that illustration, so an account needs a separately
validated smaller profile, or gets `reject` or `unknown` according to evidence.
The numbers do not describe FTMO or Apex rules and a historical drawdown is
no guarantee of a future maximum.

| Candidate sizing family | Evidence needed for later validation |
| --- | --- |
| Fixed | Exact discrete account-currency cash or lot size and stressed stop-cost distribution. |
| Dynamic | Stable state inputs, baseline anchor, monotonic response bounds, verified discrete sizes and operating regime. |
| Volatility | Causal volatility estimates by venue/session, robust stress scenarios and validated fill costs at each supported size. |
| Drawdown-aware | Exact current firm and portfolio headroom, historical tail calibration and operational pause/recertification rules. |
| Portfolio | Synchronized exposures and correlation stress, separate reserved/committed amounts, exact conversion and shared admission. |
| Firm-specific | Explicit immutable program/stage/acquisition variant and a separately verified strategy profile for that account. |

Full compatibility evaluation belongs to P9/P12. The later review must cover
causal execution and feature availability, locked holdouts, regime stress and
independently approved performance evidence before publication.

## A-R execution and compatibility refinements

Provider guidance distinguishes quota units (requests versus fills), distinct
activities (copying, originating an order, position management), and ownership
vs correlated trade-idea exposure. A numeric guideline conveys no automatic
breach authority. Record scope, numerator, denominator, timestamps and
observed/confirmed event for every quantity. Example source contrasts are
FundingPips' trade-idea guidance and Alpha's separate qualified household and
strategy caps. [FundingPips policy](https://help.fundingpips.com/hc/en-us/articles/47328410434065-Responsible-Trading-Policy)
[Alpha capital allocation](https://help.alphacapitalgroup.uk/en/articles/8804535-how-many-accounts-can-i-have-what-is-the-maximum-allocation-per-strategy)

The later compatibility candidate must first bind exact program, stage, age,
vendor, routed tool and origin. Unsupported or unknown routes prevent new
risk even when estimated drawdown and marked capacity fit. Scope any
authorized copy edge by ownership, lead/follower direction, provider,
stage pair, product and approved platform. Avoid inferring approval from
both endpoints simply being individually eligible. P9/P12 remain required.
