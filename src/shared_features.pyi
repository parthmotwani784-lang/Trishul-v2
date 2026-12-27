from decimal import Decimal

from research_factory import Bar

class FeatureSpec:
    name: str
    period: int
    fast: int
    slow: int
    multiplier: Decimal
    max_bars: int
    signal_period: int
    def __init__(
        self,
        name: str,
        period: int = ...,
        fast: int = ...,
        slow: int = ...,
        multiplier: Decimal = ...,
        max_bars: int = ...,
        signal_period: int = ...,
    ) -> None: ...

class FeatureStream:
    updates: int
    def __init__(self, spec: FeatureSpec) -> None: ...
    def update(self, bar: Bar) -> Decimal | None: ...

class SharedFeatureFactory:
    def __init__(self, *, max_streams: int = ...) -> None: ...
    def register(self, instrument: str, timeframe: str, spec: FeatureSpec) -> FeatureStream: ...
    def update(self, instrument: str, timeframe: str, bar: Bar) -> None: ...
    def value(self, instrument: str, timeframe: str, spec: FeatureSpec) -> Decimal | None: ...
    def reset(self, instrument: str, timeframe: str) -> None: ...
