"""Scalar wire rules for all Phase 2 records."""

import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
from typing import Annotated, Any, Literal, cast

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    WithJsonSchema,
    field_validator,
)

DECIMAL_PATTERN = r"^-?(0|[1-9][0-9]*)(\.[0-9]+)?$"
UTC_PATTERN = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?(Z|\+00:00)$"
MAX_DECIMAL_LENGTH = 128

Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")]
Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Counter = Annotated[int, Field(ge=0)]
Fence = Annotated[int, Field(gt=0)]
Environment = Literal["offline", "demo", "live"]
Side = Literal["buy", "sell"]
Freshness = Literal["fresh", "stale", "unknown"]
DenialReason = Literal[
    "missing_evidence",
    "stale_evidence",
    "account_mismatch",
    "session_mismatch",
    "policy_denied",
    "guardian_blocked",
    "insufficient_budget",
]


def exact_decimal(value: object) -> Decimal:
    if (
        isinstance(value, str)
        and len(value) <= MAX_DECIMAL_LENGTH
        and re.fullmatch(DECIMAL_PATTERN, value)
    ):
        return Decimal(value)
    if isinstance(value, Decimal) and value.is_finite():
        exponent = value.as_tuple().exponent
        if (
            isinstance(exponent, int)
            and -MAX_DECIMAL_LENGTH <= exponent <= MAX_DECIMAL_LENGTH
            and value.adjusted() < MAX_DECIMAL_LENGTH
            and len(format(value, "f")) <= MAX_DECIMAL_LENGTH
        ):
            # Match the wire representation without rounding or changing fractional scale.
            return Decimal(format(value, "f"))
    raise ValueError("Expected a finite Decimal or an exact fixed-point decimal string")


def positive(value: Decimal) -> Decimal:
    if value <= 0:
        raise ValueError("Expected a positive decimal")
    return value


def nonnegative(value: Decimal) -> Decimal:
    if value < 0:
        raise ValueError("Expected a nonnegative decimal")
    return value


def confidence_range(value: Decimal) -> Decimal:
    if not 0 <= value <= 1:
        raise ValueError("Confidence representation must be between zero and one")
    return value


def utc_datetime(value: object) -> datetime:
    if isinstance(value, str) and re.fullmatch(UTC_PATTERN, value):
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime) or value.utcoffset() != timedelta(0):
        raise ValueError("Expected an aware UTC timestamp with at most microsecond precision")
    return value.astimezone(UTC)


def classify_window(observed_at: datetime, expires_at: datetime, at: datetime) -> Freshness:
    """Classify a half-open evidence interval against an explicitly supplied UTC instant."""
    at = utc_datetime(at)
    if at < observed_at:
        return "unknown"
    return "fresh" if at < expires_at else "stale"


ExactDecimal = Annotated[
    Decimal,
    BeforeValidator(exact_decimal),
    PlainSerializer(lambda value: format(value, "f"), return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": DECIMAL_PATTERN, "maxLength": MAX_DECIMAL_LENGTH}),
]
PositiveDecimal = Annotated[ExactDecimal, AfterValidator(positive)]
NonnegativeDecimal = Annotated[ExactDecimal, AfterValidator(nonnegative)]
Confidence = Annotated[ExactDecimal, AfterValidator(confidence_range)]
UtcTime = Annotated[
    datetime,
    BeforeValidator(utc_datetime),
    PlainSerializer(
        lambda value: value.isoformat().replace("+00:00", "Z"), return_type=str, when_used="json"
    ),
    WithJsonSchema({"type": "string", "format": "date-time", "pattern": UTC_PATTERN}),
]


class Contract(BaseModel):
    model_config = ConfigDict(
        strict=True,
        frozen=True,
        extra="forbid",
        revalidate_instances="always",
        hide_input_in_errors=True,
    )

    schema_version: Literal[1]

    @field_validator("schema_version", mode="before")
    @classmethod
    def exact_version(cls, value: object) -> object:
        if type(value) is not int or value != 1:
            raise ValueError("Unsupported schema version")
        return value


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for name, value in pairs:
        if name in values:
            raise ValueError("Duplicate JSON object member")
        values[name] = value
    return values


def _reject_constant(value: str) -> None:
    raise ValueError("Nonfinite JSON constants are forbidden")


def decode_contract[T: Contract](model: type[T], document: bytes | str) -> T:
    """Validate versioned UTF-8 JSON, including duplicate-member rejection."""
    text = document.decode("utf-8") if isinstance(document, bytes) else document
    json.loads(text, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    return model.model_validate_json(text)


@lru_cache(maxsize=512)
def _verified_immutable[T: Contract](model: type[T], payload: bytes, digest: str) -> T:
    if sha256(payload).hexdigest() != digest:
        raise ValueError("Immutable record digest mismatch")
    return decode_contract(model, payload)


def verified_contract[T: Contract](model: type[T], payload: bytes, digest: str) -> T:
    """Cache exact verified bytes and type. Mutable store pointers still require a read."""
    if len(payload) <= 65_536:
        return cast(T, _verified_immutable(model, payload, digest))
    if sha256(payload).hexdigest() != digest:
        raise ValueError("Immutable record digest mismatch")
    return decode_contract(model, payload)


def canonical_bytes(value: Contract) -> bytes:
    checked = type(value).model_validate(value)
    return json.dumps(
        checked.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")
