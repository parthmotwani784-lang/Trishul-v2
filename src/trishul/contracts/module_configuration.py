"""Typed configuration contracts for the opt-in DM-2 module extension."""

from typing import Annotated, Literal

from pydantic import Field

from .rule_evidence import record_digest
from .ruleswatcher import Source, WatchReview
from .types import Contract, Digest, Identifier, UtcTime

Version = Annotated[int, Field(ge=1, le=2**63 - 1)]


class RulesWatcherScope(Contract):
    kind: Literal["system"] = "system"
    module: Literal["ruleswatcher"] = "ruleswatcher"
    policy_scope: Digest
    source_id: Identifier

    @property
    def key(self) -> str:
        return record_digest(self)


CanonicalScope = Annotated[RulesWatcherScope, Field(discriminator="module")]


class RulesWatcherSourcePayload(Contract):
    type: Literal["ruleswatcher_source"] = "ruleswatcher_source"
    source: Source


ModulePayload = Annotated[RulesWatcherSourcePayload, Field(discriminator="type")]


class ModuleVersion(Contract):
    scope: CanonicalScope
    version: Version
    payload: ModulePayload
    proposer_epoch: int
    created_at: UtcTime

    @property
    def digest(self) -> str:
        return record_digest(self.payload)


class ModuleApproval(Contract):
    version: Version
    digest: Digest
    scope_key: Digest
    reviewer: Identifier
    reviewer_epoch: int
    decision: Literal["approve", "reject"]
    issued_at: UtcTime
    expires_at: UtcTime


class ModuleIntent(Contract):
    version: Version
    digest: Digest
    scope_key: Digest
    applicant: Identifier
    applicant_epoch: int
    review: WatchReview
