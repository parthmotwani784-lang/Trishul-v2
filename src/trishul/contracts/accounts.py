"""Immutable synthetic registry and account-affine session evidence."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .firm import FirmScope
from .identity import AccountIdentity, SessionIdentity, StrategyIdentity
from .risk import BudgetConfig
from .types import Contract, Currency, Digest, Identifier, PositiveDecimal, UtcTime


class AccountGrant(Contract):
    strategy: StrategyIdentity
    instrument_id: Identifier


class AccountProfile(Contract):
    account: AccountIdentity
    revision: Annotated[int, Field(gt=0, le=9223372036854775807)]
    currency: Currency
    firm_scope: FirmScope
    rule_digest: Digest
    enabled: bool
    grants: tuple[AccountGrant, ...]
    account_revision: Identifier
    portfolio_id: Identifier
    portfolio_revision: Identifier
    account_limit: PositiveDecimal
    portfolio_limit: PositiveDecimal
    risk_ceiling: PositiveDecimal
    provenance: Literal["synthetic"]

    @model_validator(mode="after")
    def offline_scope(self) -> Self:
        keys = {(grant.strategy, grant.instrument_id) for grant in self.grants}
        if (
            self.account.environment != "offline"
            or len(keys) != len(self.grants)
            or (self.enabled and not self.grants)
        ):
            raise ValueError("Registry requires an offline account with unambiguous grants")
        return self

    def budget_for(self, session: SessionIdentity) -> BudgetConfig:
        return BudgetConfig(
            schema_version=1,
            session=session,
            rule_digest=self.rule_digest,
            currency=self.currency,
            account_revision=self.account_revision,
            portfolio_id=self.portfolio_id,
            portfolio_revision=self.portfolio_revision,
            account_limit=self.account_limit,
            portfolio_limit=self.portfolio_limit,
        )


class LeaseClaim(Contract):
    account: AccountIdentity
    worker_id: Identifier
    session_id: Identifier
    expires_at: UtcTime


class SessionLease(Contract):
    claim: LeaseClaim
    session: SessionIdentity
    issued_at: UtcTime

    @model_validator(mode="after")
    def coherent_lease(self) -> Self:
        if (
            self.session.account != self.claim.account
            or self.session.session_id != self.claim.session_id
            or self.issued_at >= self.claim.expires_at
        ):
            raise ValueError("Lease requires matching identity and a positive lifetime")
        return self
