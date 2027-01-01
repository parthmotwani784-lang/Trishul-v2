from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, TypedDict

from pydantic import BaseModel

class Dataset(BaseModel):
    version: str
    instrument: str
    timeframe: str
    partition: Literal["research", "validation", "holdout"]
    start: datetime
    end: datetime
    availability_cutoff: datetime
    lineage: str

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
    def model_dump(self, *, mode: Literal["json", "python"] = ...) -> dict[str, Any]: ...
    def model_dump_json(self) -> str: ...

class SessionGap:
    previous_at: datetime
    next_at: datetime
    reason: str
    def __init__(self, previous_at: datetime, next_at: datetime, reason: str) -> None: ...

class _Partitions(TypedDict):
    train: list[tuple[datetime, datetime]]
    validation: list[tuple[datetime, datetime]]
    test: list[tuple[datetime, datetime]]
    purged: list[tuple[datetime, datetime]]

def partitions(
    samples: Iterable[tuple[datetime, datetime]],
    train_end: datetime,
    validation_end: datetime,
    test_start: datetime,
) -> _Partitions: ...
