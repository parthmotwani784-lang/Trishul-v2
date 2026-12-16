# Backtesting engine comparison

Research snapshot 16 December 2026. Recommendations are provisional and require license review, pinned versions and an owner-approved evaluation. No engine was installed or benchmarked.

| Option | License and Python 3.14 | Tick / bid-ask / FX and gold | Multi-account and firm rules | Resource, determinism and integration |
| --- | --- | --- | --- | --- |
| NautilusTrader | LGPL-3.0 core. Release 1.222.0 beta announced 3.14 support with adapter limitations. The 2.x candidate also supports 3.14. Verify the exact package and transitive licenses before redistribution. | Quote-tick backtest documented. XAUUSD requires accurate venue instrument economics and fixture comparison. | Separate account configurations are possible in principle; cross-account shared budgets and approved prop policies need a TRISHUL adapter and verification. | Native event engine may suit detailed replay; Windows 11 wheels, RSS and performance on this laptop remain unmeasured. Event order and seeds require parity tests. Native integration and maintenance are significant. |
| QuantConnect LEAN | Apache-2.0 core. The documented local engine algorithm Python is 3.11; compatibility with the pinned 3.14 host is unverified. | Tick, quote bars, currency and brokerage models are documented. XAUUSD symbol and costs require independent fixture verification. | Multiple runs or custom components are required for TRISHUL account authority; firm rule parity is unproven. | C# engine, Python bridge and typically containers add deployment cost. Native host RSS, deterministic parity and speed remain unmeasured. |
| Open-source vectorbt | Apache-2.0. Current master declares 3.11–3.14; exact pinned release and NumPy/Numba wheel stack need verification. | Array-level screening can use bid/ask arrays; intrabar path and tick execution require explicit models. FX and gold need verified economic inputs. | Accounts can be represented in arrays. Shared risk, order lifecycle and firm policy require separate authority. | Vectorization can accelerate large parameter grids but simultaneous arrays can exceed 16 GB. Floating-point and shared state require parity controls. No local timing or memory measurement. |
| Lightweight Python event prototype | Local project terms. Uses existing Python 3.14 and contracts. | Synthetic quote and close-only bar paths implemented. Real venue tick, volume, currency and liquidity semantics remain open. | One synthetic account and instrument. Approved firm evaluator is a future adapter. | Small and inspectable but Python-level throughput is unmeasured. Explicit deterministic ordering; behavior depends on strategy determinism and input lineage. Highest in-house maintenance burden. |
| Hybrid screening then event validation | Depends on chosen screening and validation components. | Vectorized ranking is a coarse filter; event replay checks bid/ask and execution assumptions on selected candidates. | Shared-account and policy checks require accepted TRISHUL authority in validation. | Bound grid chunks and replay one worker at a time. Higher integration cost but supports differential checks. No benchmark establishes its speed here. |

**Recommendation for research:** keep the dependency-free synthetic event prototype as a correctness oracle, evaluate a hybrid approach later, and compare NautilusTrader and LEAN on identical isolated fixtures before selecting a validation engine. VectorBT is a screening candidate when a separately approved pinned stack and memory budget exist. Current metadata is not proof that any package installs or runs on the reference laptop.

Nautilus installation support and source license: [installation](https://nautilustrader.io/docs/latest/getting_started/installation/), [release notes](https://github.com/nautechsystems/nautilus_trader/blob/develop/RELEASES.md), [license](https://github.com/nautechsystems/nautilus_trader/blob/develop/LICENSE). LEAN: [engine](https://www.quantconnect.com/docs/v2/lean-engine/getting-started), [license](https://github.com/QuantConnect/Lean/blob/master/LICENSE). VectorBT: [package metadata](https://github.com/polakowo/vectorbt/blob/master/pyproject.toml), [license](https://github.com/polakowo/vectorbt/blob/master/LICENSE.md). Branch-head documentation can change and must be rechecked for a chosen release.


## Comparison fixture and LEAN fill semantics

Use the same synthetic quote sequence in research/backtesting/test_prototype.py
for every candidate adapter, including delayed order activation, bid/ask,
partial volume, gaps, costs and a stop. Normalize event availability, position
unit, account currency and terminal state before comparing. An adapter protocol
is in contracts_v2.py. External engine adapters and a cross-engine parity run
remain future work. LEAN documents that its prebuilt backtest fill models assume
full fills and a custom model is required for partial fills. Its backtesting
tick bucketing and default models therefore require explicit parity settings.
[LEAN fill models](https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/trade-fills/key-concepts).
