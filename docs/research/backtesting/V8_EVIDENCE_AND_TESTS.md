# V8 bounded synthetic evidence and test record

Python: pinned 3.14.11 environment already installed. One pytest worker. No new dependencies, historical archive access, accepted application suite, benchmark or broker connectivity.

| Check | Observed result |
| --- | --- |
| V7 baseline | 49 research tests passed before V8 edits |
| V8 feature and safety selection | 44 passed in 2.84 seconds |
| Complete research selection after final corrections | 93 passed in 4.62 seconds |
| Ruff check and Git whitespace check | Passed; Git emitted only line-ending conversion notices |
| V6 bounded workflow replay after V8 changes | 2 distinct synthetic candidate histories, with 5 signals per account/strategy and exact per-account open modeled liabilities of `203/2` and `263/2` |

The synthetic workflow's first strategy had two complete trades, closed net `58`, marked net `47`, maximum equity drawdown `11`; the second had two complete trades, closed net `-62`, marked net `-53`, drawdown `72`. This repeats the V7 fixture outcome after V8 changes and is a regression observation, not a performance claim. The feature test exercises 36 registered functions over 82 synthetic bars each; it establishes finite output after warm-up and deterministic update counts, not correctness against independently sourced market indicator references. Separate tests check shared stream identity, duplicate update, missing volume, stale source, older-intent contradiction, protective observation, positive higher-timeframe replay, missing stream rejection, replay/live decision parity and actual-result validation entry points.

The validation engine derives fold results from `simulate_composed`, Monte Carlo samples only from complete-trade net outcomes, and stresses execution through wider synthetic spread. It reports insufficient trade samples as empty Monte Carlo output and cannot claim strategy acceptance. Higher-timeframe validation requires explicit complete streams; no historical archive was opened.

Remaining verification: numerical reference vectors for every indicator and session calendar, fault-injected durable replay, authenticated feedback, cross-currency valuation, latency/slippage calibration, true OS holdout isolation and production integration tests. These gates remain open.
