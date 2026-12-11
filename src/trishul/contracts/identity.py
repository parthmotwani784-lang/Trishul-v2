"""Opaque identities and account-scoped evidence."""

from datetime import datetime
from typing import Literal, Self

from pydantic import model_validator

from .types import (
    Contract,
    Currency,
    Digest,
    Environment,
    ExactDecimal,
    Fence,
    Freshness,
    Identifier,
    UtcTime,
    classify_window,
)


class AccountIdentity(Contract):
    environment: Environment
    broker_id: Identifier
    server_id: Identifier
    account_id: Identifier


class SessionIdentity(Contract):
    account: AccountIdentity
    session_id: Identifier
    fencing_token: Fence


class StrategyIdentity(Contract):
    strategy_id: Identifier
    revision: Identifier
    artifact_digest: Digest


class AccountSnapshot(Contract):
    kind: Literal["account_snapshot"]
    snapshot_id: Identifier
    account: AccountIdentity
    session: SessionIdentity | None
    observed_at: UtcTime
    expires_at: UtcTime
    currency: Currency | None
    balance: ExactDecimal | None
    equity: ExactDecimal | None
    available_margin: ExactDecimal | None

    @model_validator(mode="after")
    def coherent_snapshot(self) -> Self:
        if self.session is not None and self.session.account != self.account:
            raise ValueError("Snapshot session belongs to a different account")
        if self.expires_at <= self.observed_at:
            raise ValueError("Snapshot expiry must be after its observation time")
        return self

    def freshness_at(self, at: datetime) -> Freshness:
        freshness = classify_window(self.observed_at, self.expires_at, at)
        required = (self.session, self.currency, self.balance, self.equity, self.available_margin)
        return "unknown" if None in required else freshness
