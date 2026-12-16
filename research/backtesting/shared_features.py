"""Bounded causal feature streams shared by synthetic historical and live runtimes."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from research_factory import Bar

SUPPORTED = frozenset(
    {
        "sma",
        "ema",
        "wma",
        "macd",
        "macd_signal",
        "macd_histogram",
        "rsi",
        "rsi_wilder",
        "stochastic",
        "stochastic_d",
        "stoch_rsi",
        "cci",
        "williams_r",
        "roc",
        "atr",
        "atr_wilder",
        "bb_upper",
        "bb_lower",
        "keltner_upper",
        "keltner_lower",
        "donchian_upper",
        "donchian_lower",
        "stddev",
        "vwap",
        "obv",
        "mfi",
        "tick_volume",
        "range",
        "bullish",
        "breakout_high",
        "breakout_low",
        "support",
        "resistance",
        "trend_regime",
        "utc_hour",
        "adx",
        "adx_wilder",
        "supertrend",
        "ichimoku_conversion",
        "ichimoku_base",
        "ichimoku_span_a",
        "ichimoku_span_b",
    }
)
VOLUME_OPS = frozenset({"vwap", "obv", "mfi", "tick_volume"})


@dataclass(frozen=True)
class FeatureSpec:
    name: str
    period: int = 14
    fast: int = 12
    slow: int = 26
    multiplier: Decimal = Decimal(2)
    max_bars: int = 512
    signal_period: int = 9

    def __post_init__(self):
        if (
            self.name not in SUPPORTED
            or not 2 <= self.period < self.max_bars <= 4096
            or not 2 <= self.fast < self.slow < self.max_bars
            or not 2 <= self.signal_period < self.max_bars
            or not self.multiplier.is_finite()
            or self.multiplier <= 0
            or (self.name in {"adx", "adx_wilder"} and 2 * self.period + 1 > self.max_bars)
            or (self.name.startswith("ichimoku_") and self.max_bars < 78)
        ):
            raise ValueError("unsupported or unbounded feature specification")


class FeatureStream:
    """One immutable specification, one update per unique completed bar."""

    def __init__(self, spec: FeatureSpec):
        self.spec = spec
        history = max(
            spec.period + 1,
            spec.slow,
            min(17, spec.max_bars),
            78 if spec.name.startswith("ichimoku_") else 0,
            2 * spec.period + 1 if spec.name in {"adx", "adx_wilder"} else 0,
        )
        self.bars: deque[Bar] = deque(maxlen=min(history, spec.max_bars))
        self.last_key: tuple[datetime, datetime] | None = None
        self.last_bar: Bar | None = None
        self.value: Decimal | None = None
        self.updates = 0
        self._ema: Decimal | None = None
        self._ema_fast: Decimal | None = None
        self._ema_slow: Decimal | None = None
        self._obv = Decimal(0)
        self._rsi_values: deque[Decimal] = deque(maxlen=spec.period)
        self._supertrend: Decimal | None = None
        self._supertrend_direction = 1
        self._signal: Decimal | None = None
        self._signal_count = 0
        self._stochastic_values: deque[Decimal] = deque(maxlen=spec.signal_period)
        self._wilder_gain: Decimal | None = None
        self._wilder_loss: Decimal | None = None
        self._wilder_atr: Decimal | None = None
        self._wilder_tr: Decimal | None = None
        self._wilder_plus: Decimal | None = None
        self._wilder_minus: Decimal | None = None
        self._wilder_adx: Decimal | None = None
        self._dx_seed: deque[Decimal] = deque(maxlen=spec.period)
        self.value_history: deque[Decimal | None] = deque(maxlen=17)
        self.rolling_sum = Decimal(0)
        self.weighted_sum = Decimal(0)
        self.volume_kind: str | None = None

    def update(self, bar: Bar) -> Decimal | None:
        key = (bar.available_at, bar.event_at)
        if self.last_key is not None:
            if key == self.last_key and bar == self.last_bar:
                return self.value
            if key <= self.last_key:
                raise ValueError("out-of-order or conflicting feature bar")
        if self.spec.name in VOLUME_OPS and (bar.volume is None or bar.volume_kind is None):
            raise ValueError("volume provenance required")
        if (
            self.spec.name in VOLUME_OPS
            and self.volume_kind is not None
            and bar.volume_kind != self.volume_kind
        ):
            raise ValueError("volume provenance changed within feature stream")
        if self.spec.name in VOLUME_OPS:
            self.volume_kind = bar.volume_kind
        previous = self.bars[-1] if self.bars else None
        if self.spec.name in {"sma", "wma"}:
            if len(self.bars) >= self.spec.period:
                expired = self.bars[-self.spec.period].close
                if self.spec.name == "wma":
                    self.weighted_sum -= self.rolling_sum
                self.rolling_sum -= expired
            self.rolling_sum += bar.close
            if self.spec.name == "wma":
                self.weighted_sum += min(len(self.bars) + 1, self.spec.period) * bar.close
        self.bars.append(bar)
        self.last_key, self.last_bar = key, bar
        self.updates += 1
        n, name = self.spec.period, self.spec.name
        fast_path = name in {"ema", "macd", "macd_signal", "macd_histogram", "obv"}
        rows = [] if fast_path else list(self.bars)
        value = None
        if name == "ema":
            self._ema = self._ewma(self._ema, bar.close, n)
            value = self._ema if self.updates >= n else None
        elif name in {"macd", "macd_signal", "macd_histogram"}:
            self._ema_fast = self._ewma(self._ema_fast, bar.close, self.spec.fast)
            self._ema_slow = self._ewma(self._ema_slow, bar.close, self.spec.slow)
            if self.updates >= self.spec.slow:
                line = self._ema_fast - self._ema_slow
                self._signal = self._ewma(self._signal, line, self.spec.signal_period)
                self._signal_count += 1
                if name == "macd":
                    value = line
                elif self._signal_count >= self.spec.signal_period:
                    value = self._signal if name == "macd_signal" else line - self._signal
        elif name == "obv":
            if previous is not None:
                self._obv += bar.volume * (
                    1 if bar.close > previous.close else -1 if bar.close < previous.close else 0
                )
            value = self._obv if self.updates >= n else None
        elif name in {"rsi_wilder", "atr_wilder", "adx_wilder"}:
            value = self._update_wilder(bar, previous, rows)
        elif len(rows) >= n:
            window = rows[-n:]
            closes = [b.close for b in window]
            sma = sum(closes, Decimal(0)) / n
            if name == "sma":
                value = self.rolling_sum / n
            elif name == "wma":
                value = self.weighted_sum / (n * (n + 1) // 2)
            elif name == "stddev":
                value = (sum((x - sma) ** 2 for x in closes) / n).sqrt()
            elif name in {"bb_upper", "bb_lower"}:
                dev = (sum((x - sma) ** 2 for x in closes) / n).sqrt()
                value = sma + dev * self.spec.multiplier * (1 if name == "bb_upper" else -1)
            elif name == "roc":
                value = (bar.close / rows[-n - 1].close - 1) * 100 if len(rows) > n else None
            elif name in {"donchian_upper", "resistance", "breakout_high"}:
                prior = rows[-n - 1 : -1]
                value = max(b.high for b in prior) if len(prior) == n else None
                if name == "breakout_high" and value is not None:
                    value = Decimal(int(bar.close > value))
            elif name in {"donchian_lower", "support", "breakout_low"}:
                prior = rows[-n - 1 : -1]
                value = min(b.low for b in prior) if len(prior) == n else None
                if name == "breakout_low" and value is not None:
                    value = Decimal(int(bar.close < value))
            elif name == "rsi" or name == "stoch_rsi":
                changes = (
                    [rows[i].close - rows[i - 1].close for i in range(len(rows) - n, len(rows))]
                    if len(rows) > n
                    else []
                )
                if len(changes) == n:
                    gain = sum((max(x, Decimal(0)) for x in changes), Decimal(0))
                    loss = sum((-min(x, Decimal(0)) for x in changes), Decimal(0))
                    rsi = (
                        Decimal(50)
                        if gain + loss == 0
                        else Decimal(100)
                        if loss == 0
                        else 100 * gain / (gain + loss)
                    )
                    self._rsi_values.append(rsi)
                    if name == "rsi":
                        value = rsi
                    elif len(self._rsi_values) == n:
                        lo, hi = min(self._rsi_values), max(self._rsi_values)
                        value = 100 * (rsi - lo) / (hi - lo) if hi > lo else Decimal(50)
            elif name in {"stochastic", "stochastic_d", "williams_r"}:
                low, high = min(b.low for b in window), max(b.high for b in window)
                value = 100 * (bar.close - low) / (high - low) if high > low else Decimal(50)
                if name == "williams_r":
                    value -= 100
                elif name == "stochastic_d":
                    self._stochastic_values.append(value)
                    value = (
                        sum(self._stochastic_values, Decimal(0)) / self.spec.signal_period
                        if len(self._stochastic_values) == self.spec.signal_period
                        else None
                    )
            elif name == "cci":
                typical = [(b.high + b.low + b.close) / 3 for b in window]
                center = sum(typical, Decimal(0)) / n
                dev = sum((abs(x - center) for x in typical), Decimal(0)) / n
                value = (typical[-1] - center) / (Decimal("0.015") * dev) if dev else Decimal(0)
            elif name == "atr" or name.startswith("keltner"):
                pairs = (
                    [(rows[i], rows[i - 1]) for i in range(len(rows) - n, len(rows))]
                    if len(rows) > n
                    else []
                )
                if len(pairs) == n:
                    atr = (
                        sum(
                            (
                                max(b.high - b.low, abs(b.high - p.close), abs(b.low - p.close))
                                for b, p in pairs
                            ),
                            Decimal(0),
                        )
                        / n
                    )
                    value = (
                        atr
                        if name == "atr"
                        else sma
                        + atr * self.spec.multiplier * (1 if name.endswith("upper") else -1)
                    )
            elif name == "vwap":
                total = sum((b.volume for b in window), Decimal(0))
                value = (
                    sum((((b.high + b.low + b.close) / 3) * b.volume for b in window), Decimal(0))
                    / total
                    if total
                    else None
                )
            elif name == "mfi":
                pairs = (
                    [(rows[i], rows[i - 1]) for i in range(len(rows) - n, len(rows))]
                    if len(rows) > n
                    else []
                )
                if len(pairs) == n:
                    pos = neg = Decimal(0)
                    for b, p in pairs:
                        flow = (b.high + b.low + b.close) / 3 * b.volume
                        prior_typical = (p.high + p.low + p.close) / 3
                        typical = (b.high + b.low + b.close) / 3
                        if typical > prior_typical:
                            pos += flow
                        elif typical < prior_typical:
                            neg += flow
                    value = (
                        Decimal(50)
                        if pos + neg == 0
                        else Decimal(100)
                        if neg == 0
                        else 100 * pos / (pos + neg)
                    )
            elif name == "tick_volume":
                value = bar.volume
            elif name == "range":
                value = bar.high - bar.low
            elif name == "bullish":
                value = Decimal(int(bar.close > bar.open))
            elif name == "trend_regime":
                value = Decimal(1 if bar.close > sma else -1 if bar.close < sma else 0)
            elif name == "utc_hour":
                value = Decimal(bar.event_at.hour)
            elif name == "adx":
                if len(rows) >= 2 * n + 1:
                    dx = []
                    for end in range(len(rows) - n + 1, len(rows) + 1):
                        section = rows[end - n - 1 : end]
                        plus = minus = tr = Decimal(0)
                        for current, prior in zip(section[1:], section[:-1], strict=False):
                            up = current.high - prior.high
                            down = prior.low - current.low
                            plus += up if up > down and up > 0 else 0
                            minus += down if down > up and down > 0 else 0
                            tr += max(
                                current.high - current.low,
                                abs(current.high - prior.close),
                                abs(current.low - prior.close),
                            )
                        dx.append(
                            100 * abs(plus - minus) / (plus + minus) if plus + minus else Decimal(0)
                        )
                    value = sum(dx, Decimal(0)) / n
            elif name == "supertrend":
                if len(rows) > n:
                    pairs = list(zip(rows[-n:], rows[-n - 1 : -1], strict=True))
                    atr = (
                        sum(
                            (
                                max(b.high - b.low, abs(b.high - p.close), abs(b.low - p.close))
                                for b, p in pairs
                            ),
                            Decimal(0),
                        )
                        / n
                    )
                    mid = (bar.high + bar.low) / 2
                    upper = mid + self.spec.multiplier * atr
                    lower = mid - self.spec.multiplier * atr
                    prior_direction = self._supertrend_direction
                    if self._supertrend is None:
                        self._supertrend_direction = 1 if bar.close >= mid else -1
                    elif self._supertrend_direction == 1 and bar.close < self._supertrend:
                        self._supertrend_direction = -1
                    elif self._supertrend_direction == -1 and bar.close > self._supertrend:
                        self._supertrend_direction = 1
                    candidate = lower if self._supertrend_direction == 1 else upper
                    self._supertrend = (
                        max(candidate, self._supertrend)
                        if self._supertrend is not None
                        and self._supertrend_direction == prior_direction == 1
                        else min(candidate, self._supertrend)
                        if self._supertrend is not None
                        and self._supertrend_direction == prior_direction == -1
                        else candidate
                    )
                    value = self._supertrend
            elif name.startswith("ichimoku_"):

                def midpoint(count):
                    segment = rows[-count:]
                    return (max(b.high for b in segment) + min(b.low for b in segment)) / 2

                if name == "ichimoku_conversion" and len(rows) >= 9:
                    value = midpoint(9)
                elif name == "ichimoku_base" and len(rows) >= 26:
                    value = midpoint(26)
                elif name in {"ichimoku_span_a", "ichimoku_span_b"} and len(rows) >= 78:
                    past = rows[:-26]

                    def past_mid(count):
                        section = past[-count:]
                        return (max(b.high for b in section) + min(b.low for b in section)) / 2

                    value = (past_mid(9) + past_mid(26)) / 2 if name.endswith("a") else past_mid(52)
        self.value = value
        self.value_history.append(value)
        return value

    def _update_wilder(self, bar: Bar, previous: Bar | None, rows: list[Bar]):
        if previous is None:
            return None
        n = self.spec.period
        name = self.spec.name
        change = bar.close - previous.close
        gain, loss = max(change, Decimal(0)), max(-change, Decimal(0))
        tr = max(bar.high - bar.low, abs(bar.high - previous.close), abs(bar.low - previous.close))
        up, down = bar.high - previous.high, previous.low - bar.low
        plus = up if up > down and up > 0 else Decimal(0)
        minus = down if down > up and down > 0 else Decimal(0)
        if name == "rsi_wilder":
            if self._wilder_gain is None and self.updates >= n + 1:
                changes = [
                    b.close - p.close for b, p in zip(rows[-n:], rows[-n - 1 : -1], strict=True)
                ]
                self._wilder_gain = sum((max(x, Decimal(0)) for x in changes), Decimal(0)) / n
                self._wilder_loss = sum((max(-x, Decimal(0)) for x in changes), Decimal(0)) / n
            elif self._wilder_gain is not None:
                self._wilder_gain = (self._wilder_gain * (n - 1) + gain) / n
                self._wilder_loss = (self._wilder_loss * (n - 1) + loss) / n
            if self._wilder_gain is None:
                return None
            total = self._wilder_gain + self._wilder_loss
            return Decimal(50) if total == 0 else 100 * self._wilder_gain / total
        if name == "atr_wilder":
            if self._wilder_atr is None and self.updates >= n + 1:
                pairs = zip(rows[-n:], rows[-n - 1 : -1], strict=True)
                self._wilder_atr = (
                    sum(
                        (
                            max(b.high - b.low, abs(b.high - p.close), abs(b.low - p.close))
                            for b, p in pairs
                        ),
                        Decimal(0),
                    )
                    / n
                )
            elif self._wilder_atr is not None:
                self._wilder_atr = (self._wilder_atr * (n - 1) + tr) / n
            return self._wilder_atr
        if self._wilder_tr is None and self.updates >= n + 1:
            section = rows[-n - 1 :]
            sums = [Decimal(0), Decimal(0), Decimal(0)]
            for b, p in zip(section[1:], section[:-1], strict=True):
                rise, fall = b.high - p.high, p.low - b.low
                sums[0] += max(b.high - b.low, abs(b.high - p.close), abs(b.low - p.close))
                sums[1] += rise if rise > fall and rise > 0 else 0
                sums[2] += fall if fall > rise and fall > 0 else 0
            self._wilder_tr, self._wilder_plus, self._wilder_minus = sums
        elif self._wilder_tr is not None:
            self._wilder_tr = self._wilder_tr - self._wilder_tr / n + tr
            self._wilder_plus = self._wilder_plus - self._wilder_plus / n + plus
            self._wilder_minus = self._wilder_minus - self._wilder_minus / n + minus
        if self._wilder_tr is None:
            return None
        directional = self._wilder_plus + self._wilder_minus
        dx = (
            100 * abs(self._wilder_plus - self._wilder_minus) / directional
            if directional
            else Decimal(0)
        )
        if self._wilder_adx is None:
            self._dx_seed.append(dx)
            if len(self._dx_seed) == n:
                self._wilder_adx = sum(self._dx_seed, Decimal(0)) / n
        else:
            self._wilder_adx = (self._wilder_adx * (n - 1) + dx) / n
        return self._wilder_adx

    @staticmethod
    def _ewma(old: Decimal | None, new: Decimal, period: int) -> Decimal:
        return new if old is None else old + (new - old) * Decimal(2) / (period + 1)


class SharedFeatureFactory:
    def __init__(self, *, max_streams: int = 1024):
        if not 1 <= max_streams <= 4096:
            raise ValueError("bounded feature registry required")
        self.max_streams = max_streams
        self.streams: dict[tuple[str, str, FeatureSpec], FeatureStream] = {}
        self.by_scope: dict[tuple[str, str], list[FeatureStream]] = {}

    def register(self, instrument: str, timeframe: str, spec: FeatureSpec) -> FeatureStream:
        key = (instrument, timeframe, spec)
        stream = self.streams.get(key)
        if stream is None:
            if len(self.streams) >= self.max_streams:
                raise ValueError("feature registry capacity exceeded")
            stream = FeatureStream(spec)
            self.streams[key] = stream
            self.by_scope.setdefault((instrument, timeframe), []).append(stream)
        return stream

    def update(self, instrument: str, timeframe: str, bar: Bar):
        streams = self.by_scope.get((instrument, timeframe), ())
        if bar.timeframe is not None and bar.timeframe != timeframe:
            raise ValueError("bar timeframe disagrees with feature scope")
        if (bar.volume is None or bar.volume_kind is None) and any(
            stream.spec.name in VOLUME_OPS for stream in streams
        ):
            raise ValueError("volume provenance required")
        if any(
            stream.spec.name in VOLUME_OPS
            and stream.volume_kind is not None
            and stream.volume_kind != bar.volume_kind
            for stream in streams
        ):
            raise ValueError("volume provenance changed within feature scope")
        for stream in streams:
            stream.update(bar)

    def value(self, instrument: str, timeframe: str, spec: FeatureSpec) -> Decimal | None:
        stream = self.streams.get((instrument, timeframe, spec))
        return stream.value if stream is not None else None

    def reset(self, instrument: str, timeframe: str):
        self.by_scope.pop((instrument, timeframe), None)
        self.streams = {
            key: value for key, value in self.streams.items() if key[:2] != (instrument, timeframe)
        }


@dataclass(frozen=True)
class Tick:
    event_at: datetime
    available_at: datetime
    price: Decimal
    volume: Decimal | None = None


class CompletedBarAggregator:
    """Emit a bucket only after the first tick of its successor is available."""

    def __init__(self, minutes: int, *, max_ticks_per_bar: int = 4096):
        if minutes not in {1, 5, 15, 60} or not 1 <= max_ticks_per_bar <= 65536:
            raise ValueError("unsupported aggregation period")
        self.minutes = minutes
        self.max_ticks_per_bar = max_ticks_per_bar
        self.bucket = None
        self.count = 0
        self.open = self.high = self.low = self.close = None
        self.volume = Decimal(0)
        self.volume_known = None
        self.last_at = None

    def push(self, tick: Tick) -> Bar | None:
        if (
            tick.event_at.utcoffset() != timedelta(0)
            or tick.available_at.utcoffset() != timedelta(0)
            or tick.available_at < tick.event_at
            or not tick.price.is_finite()
            or tick.price <= 0
            or (tick.volume is not None and (not tick.volume.is_finite() or tick.volume < 0))
            or (self.last_at is not None and tick.event_at <= self.last_at)
        ):
            raise ValueError("invalid or noncausal tick")
        bucket = tick.event_at.replace(
            minute=tick.event_at.minute // self.minutes * self.minutes, second=0, microsecond=0
        )
        finished = None
        if self.bucket is not None and bucket != self.bucket:
            if bucket < self.bucket:
                raise ValueError("out-of-order tick bucket")
            finished = Bar(
                event_at=self.bucket + timedelta(minutes=self.minutes),
                available_at=max(tick.available_at, self.bucket + timedelta(minutes=self.minutes)),
                open=self.open,
                high=self.high,
                low=self.low,
                close=self.close,
                timeframe="H1" if self.minutes == 60 else f"M{self.minutes}",
                volume=self.volume if self.volume_known else None,
                volume_kind="tick" if self.volume_known else None,
            )
            self.count = 0
            self.volume = Decimal(0)
            self.volume_known = None
        if self.count >= self.max_ticks_per_bar:
            raise OverflowError("tick bucket capacity exceeded; explicit feed recovery required")
        if self.volume_known is not None and self.volume_known != (tick.volume is not None):
            raise ValueError("mixed tick volume provenance")
        self.bucket = bucket
        self.open = tick.price if self.count == 0 else self.open
        self.high = tick.price if self.count == 0 else max(self.high, tick.price)
        self.low = tick.price if self.count == 0 else min(self.low, tick.price)
        self.close = tick.price
        self.count += 1
        self.volume_known = tick.volume is not None
        if tick.volume is not None:
            self.volume += tick.volume
        self.last_at = tick.event_at
        return finished
