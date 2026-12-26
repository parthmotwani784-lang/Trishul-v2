"""Exact, nonsecret binding for an isolated external provider operation."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal


@dataclass(frozen=True)
class WorkerBinding:
    nonce: str
    scope: str
    notification_id: str
    recipient_id: str
    provider: str
    attempt_id: str
    attempt: int
    outbox_id: str
    claim_token: str

    def wire(self) -> dict[str, str | int]:
        return asdict(self)


@dataclass(frozen=True)
class WorkerResult:
    outcome: Literal["success", "failed", "unavailable", "unknown", "quarantined"]
    evidence: dict[str, int | bool]
    quiescent: bool
    cancelled: bool = False


class WorkerQuarantinedError(RuntimeError):
    """Termination is unconfirmed; durable ownership must remain protected."""
