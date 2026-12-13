"""Immutable recovery cursor for bounded, resumable offline drawdown reconstruction."""

from typing import Self

from pydantic import model_validator

from ..contracts.rule_policy import PolicyScope
from ..contracts.types import Contract, Counter, Digest, Fence, UtcTime

MAX_BATCH = 1024


class RebuildCursor(Contract):
    scope: PolicyScope
    enrollment: Digest
    policy: Digest
    approval: Digest
    original_checkpoint: Digest | None
    tail_sequence: Fence
    tail_event: Digest
    sequence: Counter
    checkpoint: Digest | None
    predecessor: Digest | None
    created_at: UtcTime

    @model_validator(mode="after")
    def valid_progress(self) -> Self:
        if self.sequence > self.tail_sequence or (self.sequence == 0) != (self.checkpoint is None):
            raise ValueError("Invalid rebuild progress")
        return self
