# Prop firm edge cases and review records

## Denominators, equality and clock scope

- City Traders Imperium's 2-Step product summary says 5% of initial balance
  measured from daily starting balance. Its own explainer instead multiplies
  the daily starting balance by 5%. A synthetic $100,000 initial balance with
  $104,000 at rollover yields $99,000 and $98,800 floors. The agreement,
  applicable purchase version, and one provider-confirmed example are
  needed before selection. [Product page](https://citytradersimperium.com/2-step-challenge/) [Drawdown explainer](https://citytradersimperium.com/2-step-drawdown-mechanics/)
- The Trading Pit prints both a qualifying day of at least 0.5% and a
  strict-greater-than formula in its Prime rules. Alpha Capital Group's
  prose uses both remaining above and falling below a floor. Test exact
  equality as an unresolved case for the affected check. [Trading Pit rules](https://www.thetradingpit.com/trading-rules) [Alpha daily risks](https://help.alphacapitalgroup.uk/en/articles/6934210-what-are-the-daily-risk-limits-and-how-do-they-work)
- BrightFunded gives a 23:30 to 23:59 CET rollover window. Goat Funded Trader
  and FXIFY use EST wording. FundingPips publishes seasonal offsets
  without a full changeover calendar in the chosen article. Record the
  publisher's clock string independently of any implementation mapping.
  Tests need DST gaps/folds, missing reset snapshots, early closes, weekends,
  holidays, zones ahead and behind UTC, and a trusted boundary observation.
  [Bright rules](https://help.brightfunded.com/en/articles/18450320-2-step-bright-evaluation-rules) [Goat model](https://help.goatfundedtrader.com/2-step-goat.html) [FXIFY Pro](https://fxify.com/faqs/all-faqs/two-phase-pro/2-phase-pro-how-do-the-trading-work-is-there-a-minimum-target/) [FundingPips rules](https://help.fundingpips.com/hc/en-us/articles/34501809112081-2-Step-Standard)
- Apex explicitly separates the EOD checkpoint from the next session reset
  and caps Evaluation and PA floors differently. Keep a vendor-qualified
  anchor. Test equality, pre-open activation, EOD loss after a high,
  delayed snapshots and absent vendor identity. [Apex EOD mechanism](https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-drawdown-explained/) [Apex Evaluation](https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-evaluations/)

## Version transitions and position lifecycle

- Goat Guard has distinct versions by purchase date, consequence count and
  position-set identity. Deduplicate the same event and the same qualifying
  position set when the approved rule requires it. Test positions opened,
  reduced, reversed or closed at the same timestamp, restarts after a
  trigger and missing history. [Goat Guard](https://help.goatfundedtrader.com/en/articles/10742107-what-is-goat-guard)
- The My Funded Futures Rapid EOD overview contains a double negative in
  the Sim Funded news section. The DLL edition directly states a
  restriction. Keep default news eligibility unresolved until explicit
  scope and interpretation are confirmed. Keep the optional DLL pause
  distinct from total drawdown. [Rapid EOD](https://help.myfundedfutures.com/en/articles/16158363-rapid-eod-50k-a-comprehensive-look) [DLL edition](https://help.myfundedfutures.com/en/articles/18337038-rapid-eod-with-dll-a-detailed-look)
- Restricted event windows can depend on actual speech end, affected
  instruments, whether an order was opened or closed, age, and a partial
  fill or partial close. Preserve provider-specific adjustments and confirm
  the status of each exit. Internal protective authority remains separate
  even if a provider subsequently reviews a protective execution. [FundingPips news](https://help.fundingpips.com/hc/en-us/articles/34501809112081-2-Step-Standard) [FundedNext news reward](https://help.fundednext.com/en/articles/10701447-is-news-trading-allowed-at-fundednext)
- Qualification, contract renewal, account replacement, withdrawal,
  approved scale, and reset can create different balances and rule revisions.
  Persist the effective event and predecessor IDs. Test the new and old
  revisions independently with an order or pending broker event at the
  cutoff. Never release old reservations solely because a rule or lease changes.

## Strategy compatibility failure cases

- Verify the exact contract and venue like micro versus mini, active month
  versus continuous research series, close schedule, margin, tick and
  currency. Require a validated discrete size after rounding, with no
  minimum-volume uplift and no implicit conversion in a shared portfolio.
- A strategy whose expected drawdown fits can still be incompatible because
  of a prohibited execution style, restricted sessions, an account currently
  near its floor, or an unresolved change in correlation. An adjusted lot
  size cannot make prohibited behavior compliant.
- Excessive losses often arrive while current observations narrow headroom
  alongside outstanding orders. Test race conditions between duplicate
  requests, drawdown and broker updates, payout/repricing, lease rotation,
  reload, vanished venue quotes, and unknown ACK. The Guardian veto and
  separate protective path have independent reason codes and authority.
- A compliance classifier can return a discretionary-review item even when
  deterministic calculations pass. It must never turn ambiguous provider
  wording or missing legal/ownership evidence into a permissive Boolean.

## A-R execution, scope and precedence cases

- A pending entry's placement time and fill time can belong to different
  news windows. Some policies also require the full absence of working
  orders and positions. Attribute by the exact applicable condition.
  [Prime CFD rules](https://www.thetradingpit.com/trading-rules)
  [Take Profit Trader PRO rules](https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15171769361053-PRO-Account-Rules)
- An EA can be allowed in principle but unsupported by the current platform.
  Copy permission can also depend on source direction, tool and acquisition
  date. Keep origin and capability separate from entitlement.
  [ThinkCapital EA FAQ](https://www.thinkcapital.com/tc-faqs/general-faqs/are-expert-advisors-eas-allowed-at-thinkcapital/)
  [GOAT copier policy](https://help.goatfundedtrader.com/en/articles/15945071-copy-trading-and-signals)
- Exactly 50% of the current approved Apex EOD PA payout-cycle profit is
  ineligible under the cited payout wording. The cycle boundary uses the
  last approved payout, which may differ from the request timestamp.
  [EOD payout eligibility](https://apextraderfunding.com/help-center/eod-payouts/eod-payouts/)
- Contrasting permitted CFD and restricted futures hedging does not resolve
  the applicable contract, instrument equivalence or owner. Material
  unknowns remain logged and block affected new risk.
  [Blue Guardian conduct rules](https://blueguardian.com/faq/articles/18426719-prohibited-trading-strategies)
