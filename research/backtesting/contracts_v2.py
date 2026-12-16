"""Typed future research and execution interfaces, with no live authority."""

from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class Contract(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Instrument(Contract):
    id: str
    currency: str
    tick_size: Decimal = Field(gt=0)
    tick_value: Decimal = Field(gt=0)
    contract_size: Decimal = Field(gt=0)
    volume_step: Decimal = Field(gt=0)
    session_id: str
    metadata_version: str


class Conversion(Contract):
    source_currency: str
    account_currency: str
    rate: Decimal = Field(gt=0)
    available_at: datetime
    expires_at: datetime


class SimulatedOrder(Contract):
    account: str
    instrument: str
    id: str
    side: Literal["buy", "sell"]
    kind: Literal["market", "limit", "stop", "cancel"]
    quantity: Decimal = Field(gt=0)
    trigger: Decimal | None = None
    expires_at: datetime
    protective: bool = False


class PolicyResult(Contract):
    status: Literal["allow", "deny", "unknown"]
    reasons: tuple[str, ...]
    policy_revision: str | None
    evidence_digest: str | None


class PolicyAdapter(Protocol):
    def evaluate(
        self, *, account: str, instrument: str, as_of: datetime, exposure: Decimal
    ) -> PolicyResult: ...


class DataProvider(Protocol):
    def stream(
        self,
        *,
        dataset_version: str,
        instrument: str,
        timeframe: str,
        start: datetime,
        end: datetime,
        availability_cutoff: datetime,
        batch_size: int,
    ): ...


class ExecutionAdapter(Protocol):
    def submit(self, order: SimulatedOrder, at: datetime) -> str: ...


class ValidationManifest(Contract):
    dataset_version: str
    strategy_digest: str
    partition: Literal["research", "validation", "holdout"]
    start: datetime
    end: datetime
    sealed: bool
    attempts: int = Field(ge=0)


class MockPolicy:
    def evaluate(
        self, *, account: str, instrument: str, as_of: datetime, exposure: Decimal
    ) -> PolicyResult:
        return PolicyResult(
            status="unknown",
            reasons=("policy_adapter_unimplemented",),
            policy_revision=None,
            evidence_digest=None,
        )
