# V9 numerical reference evidence

`test_v9_references.py` pins one independent arithmetic vector for every exposed feature name. A 210-bar linear OHLCV sequence supplies closed-form SMA/EMA, manually derived rolling extrema, cost-free volume flow and deterministic Ichimoku offsets. Separate hand-calculated vectors cover Wilder recursion, ROC n-interval indexing, MFI typical-price direction, zero denominators and Supertrend reversal. Calculations use `Decimal`; assertions use an absolute `1e-20` tolerance for recursive decimal division.

| Formula convention checked | Independent reference |
| --- | --- |
| ROC uses the current close and close n periods earlier | [StockCharts ROC](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/rate-of-change-roc) |
| MFI uses typical-price movement to classify positive/negative raw flow | [StockCharts MFI](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/money-flow-index-mfi) |
| RSI starts with simple average gains/losses and Wilder variants smooth recursively | [StockCharts RSI](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/relative-strength-index-rsi) |
| ADX smooths TR and directional movement, seeds with a DX average, then smooths ADX | [StockCharts ADX](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/average-directional-index-adx) |
| True range includes gaps from the previous close | [StockCharts True Range](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/true-range) |
| Fast stochastic %D is the simple average of recent fast %K | [StockCharts Stochastic](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/stochastic-oscillator-fast-slow-and-full) |

The linear sequence `100..309` has final three closes `307,308,309`: SMA(3) `308`, WMA(3) `1850/6`, ROC(3) `100*(309/306-1)`, stochastic %K `%D` `75`, Williams %R `-25`, ATR `2`, CCI `100`, OBV `2090`, rolling VWAP `308`, Donchian upper/lower `309/305`, Ichimoku conversion/base `305/296.5` and projected spans A/B `274.75/257.5`. SMA(200) is `209.5`; the EMA reference uses the independent closed form for a linear series. These values catch the prior ROC indexing error and most family-level arithmetic mistakes.

The Wilder two-period reversal fixture checks RSI `200/3` then `600/7`, ATR `5/2` then `11/4`, and ADX `1100/21` then `24200/483`. The MFI fixture has falling closes but rising typical prices, so it must return 100. Flat OHLCV yields neutral RSI, stochastic and MFI values. A falling-price Supertrend fixture checks band reset on reversal (`98`, `105`, `104`).

Limit: one principal vector per exposed name and selected adversarial vectors do not establish parity for every nonlinear path, warm-up convention, missing-volume mode or calendar. Broader independent cross-library comparison remains a review gate. No external library was installed or imported.
