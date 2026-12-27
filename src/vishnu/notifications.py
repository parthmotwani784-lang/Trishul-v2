"""V6 — Notification System event interfaces (read-only reuse).

VISHNU can emit these qualification event shapes; no notification provider,
server or credential store is implemented. Existing Notification System
contracts are referenced, not modified.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


@dataclass(frozen=True)
class QualificationEvent:
    """A VISHNU qualification event suitable for Notification System intake."""

    event_type: str
    candidate_id: str
    state: str
    evidence_digest: str | None = None
    rejection_reason: str | None = None
    occurred_at: datetime | None = None
    metadata: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.occurred_at is None:
            object.__setattr__(self, "occurred_at", datetime.now(UTC))


def candidate_screened(candidate_id: str, evidence_digest: str | None = None) -> QualificationEvent:
    return QualificationEvent(
        event_type="vishnu.candidate.screened",
        candidate_id=candidate_id,
        state="screened",
        evidence_digest=evidence_digest,
    )


def candidate_rejected(
    candidate_id: str, rejection_reason: str, evidence_digest: str | None = None
) -> QualificationEvent:
    return QualificationEvent(
        event_type="vishnu.candidate.rejected",
        candidate_id=candidate_id,
        state="rejected",
        rejection_reason=rejection_reason,
        evidence_digest=evidence_digest,
    )


def artifact_qualified(
    candidate_id: str, evidence_digest: str, artifact_hash: str
) -> QualificationEvent:
    return QualificationEvent(
        event_type="vishnu.artifact.qualified",
        candidate_id=candidate_id,
        state="qualified",
        evidence_digest=evidence_digest,
        metadata={"artifact_hash": artifact_hash},
    )


def artifact_approved(
    artifact_hash: str, reviewer: str, scope: tuple[int, ...]
) -> QualificationEvent:
    return QualificationEvent(
        event_type="vishnu.artifact.approved",
        candidate_id=artifact_hash,
        state="approved",
        metadata={"reviewer": reviewer, "scope": scope},
    )
