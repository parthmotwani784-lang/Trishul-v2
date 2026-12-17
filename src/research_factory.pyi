from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

class Bar:
    event_at: datetime
    available_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    timeframe: str | None
    volume: Decimal | None
    volume_kind: Literal["real", "tick"] | None
    def __init__(self, **data: Any) -> None: ...
    @classmethod
    def model_validate(cls, value: object) -> Bar: ...
    @classmethod
    def model_validate_json(cls, value: str | bytes) -> Bar: ...
    def model_dump_json(self) -> str: ...
