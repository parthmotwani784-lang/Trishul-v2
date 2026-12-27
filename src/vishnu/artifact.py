"""V5 — Strategy artifact and approval lifecycle.

Immutable versioned strategy artifacts binding strategy and experiment identity,
frozen engine provenance, parameters and feature fingerprints, dataset identity,
validation and robustness evidence, cost assumptions, rule and account
compatibility evidence, rejection or qualification status, and trusted approval
identity.

Approval never authorizes broker dispatch. Rejected strategies and their
evidence are preserved.
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from .contracts import (
    ApprovalRecord,
    StrategyArtifact,
)


def _canonical(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def artifact_hash_of(artifact: StrategyArtifact) -> str:
    """Content-addressed hash of an artifact. Any field change produces a
    different hash, enabling tamper detection."""
    payload = {
        "identity": {
            "strategy_id": artifact.identity.strategy_id,
            "experiment_id": artifact.identity.experiment_id,
            "version": artifact.identity.version,
            "engine_provenance": artifact.identity.engine_provenance,
            "parameter_fingerprint": artifact.identity.parameter_fingerprint,
            "feature_fingerprint": artifact.identity.feature_fingerprint,
            "dataset_manifest_hash": artifact.identity.dataset_manifest_hash,
        },
        "parameters": artifact.parameters,
        "cost_assumptions": artifact.cost_assumptions,
        "validation_evidence": artifact.validation_evidence,
        "robustness_evidence": artifact.robustness_evidence,
        "compatibility_evidence": {
            str(account_id): evidence
            for account_id, evidence in artifact.compatibility_evidence.items()
        },
        "state": artifact.state,
        "approval_identity": artifact.approval_identity,
        "rejection_reason": artifact.rejection_reason,
    }
    return hashlib.sha256(_canonical(payload)).hexdigest()


@dataclass
class ArtifactStore:
    """Append-only, content-addressed artifact store.

    Artifacts are immutable once stored. Duplicate identities and tampered
    artifacts are rejected. Rejected strategies and their evidence are
    preserved.
    """

    _artifacts: dict[str, StrategyArtifact] = field(default_factory=dict)
    _identities: set[tuple[str, str, int]] = field(default_factory=set)
    _approvals: dict[str, ApprovalRecord] = field(default_factory=dict)
    _approval_history: list[ApprovalRecord] = field(default_factory=list)

    def store(self, artifact: StrategyArtifact) -> str:
        """Store an artifact immutably and return its content hash.

        Raises ValueError on duplicate identity or tampered (hash-mismatched)
        artifact.
        """
        digest = artifact_hash_of(artifact)
        if artifact.identity.artifact_hash not in ("", digest):
            raise ValueError("declared artifact hash does not match canonical content")
        identity_key = (
            artifact.identity.strategy_id,
            artifact.identity.experiment_id,
            artifact.identity.version,
        )
        if identity_key in self._identities:
            existing = self._artifacts.get(digest)
            if existing is None:
                raise ValueError("duplicate artifact identity with different content")
        if digest in self._artifacts:
            existing = self._artifacts[digest]
            if existing != artifact:
                raise ValueError("artifact content tampered or mismatched")
            return digest
        self._artifacts[digest] = deepcopy(artifact)
        self._identities.add(identity_key)
        return digest

    def get(self, digest: str) -> StrategyArtifact | None:
        return deepcopy(self._artifacts.get(digest))

    def verify(self, digest: str) -> bool:
        """True when the stored artifact still matches its content hash
        (untampered)."""
        artifact = self._artifacts.get(digest)
        if artifact is None:
            return False
        return artifact_hash_of(artifact) == digest

    def record_approval(self, digest: str, approval: ApprovalRecord) -> None:
        raise PermissionError("approval must pass the trusted research lifecycle")

    def _record_reviewed_approval(self, digest: str, approval: ApprovalRecord) -> None:
        if digest not in self._artifacts:
            raise ValueError("unknown artifact")
        if approval.artifact_hash != digest:
            raise ValueError("approval does not match artifact")
        self._approvals[digest] = approval
        self._approval_history.append(approval)

    def approval_history(self) -> tuple[ApprovalRecord, ...]:
        return tuple(self._approval_history)

    def get_approval(self, digest: str) -> ApprovalRecord | None:
        return self._approvals.get(digest)

    def list_artifacts(self) -> list[str]:
        return sorted(self._artifacts)


class ApprovalLifecycle:
    """Trusted approval lifecycle reusing A08 immutable-artifact principles.

    Separates research completion, validation, robustness qualification,
    account compatibility, trusted approval, runtime activation and trade
    admission. Approval never authorizes broker dispatch.

    Only synthetic trusted reviewer identities are accepted. No production
    reviewer enrollment, administrator bypass, caller-supplied approval booleans
    or automatic activation.
    """

    def __init__(self, store: ArtifactStore, trusted_reviewers: frozenset[str]):
        self.store = store
        self.trusted_reviewers = frozenset(trusted_reviewers)

    def approve(
        self,
        artifact_digest: str,
        *,
        proposer: str,
        reviewer: str,
        evidence_digest: str,
        scope: tuple[int, ...],
        rule_version: str,
        approved_at: datetime,
    ) -> ApprovalRecord:
        """Record a trusted approval for an artifact.

        Requires: reviewer is trusted, reviewer != proposer, evidence_digest is
        64-hex SHA-256, scope accounts are unique and within range, artifact
        exists and is untampered.
        """
        artifact = self.store.get(artifact_digest)
        if artifact is None:
            raise ValueError("unknown artifact")
        if not self.store.verify(artifact_digest):
            raise ValueError("artifact tampered; approval refused")
        if artifact.state.value != "qualified":
            raise ValueError("only qualified research artifacts may be approved")
        if reviewer not in self.trusted_reviewers:
            raise ValueError("untrusted reviewer")
        if reviewer == proposer:
            raise ValueError("proposer and reviewer must differ")
        if len(evidence_digest) != 64 or any(c not in "0123456789abcdef" for c in evidence_digest):
            raise ValueError("evidence digest must be 64-hex SHA-256")
        if (
            not scope
            or len(scope) != len(set(scope))
            or any(type(a) is not int or not 1 <= a <= 100 for a in scope)
        ):
            raise ValueError("scope accounts must be unique and within 1-100")
        if not rule_version.strip() or not proposer.strip():
            raise ValueError("explicit proposer and rule version required")
        for account in scope:
            evidence = artifact.compatibility_evidence.get(account)
            if (
                not isinstance(evidence, dict)
                or evidence.get("compatible") is not True
                or evidence.get("rule_version") != rule_version
            ):
                raise ValueError(
                    "scoped compatibility evidence must bind each account and rule version"
                )
        if approved_at.utcoffset() is None:
            raise ValueError("aware approval time required")

        approval = ApprovalRecord(
            artifact_hash=artifact_digest,
            strategy_digest=artifact.identity.parameter_fingerprint,
            reviewer=reviewer,
            evidence_digest=evidence_digest,
            scope=scope,
            rule_version=rule_version,
            approved_at=approved_at.astimezone(UTC),
            revoked=False,
        )
        self.store._record_reviewed_approval(artifact_digest, approval)
        return approval

    def revoke(self, artifact_digest: str, *, revoker: str) -> ApprovalRecord:
        approval = self.store.get_approval(artifact_digest)
        if approval is None:
            raise ValueError("no approval to revoke")
        if revoker not in self.trusted_reviewers:
            raise ValueError("untrusted revoker")
        revoked = ApprovalRecord(
            artifact_hash=approval.artifact_hash,
            strategy_digest=approval.strategy_digest,
            reviewer=approval.reviewer,
            evidence_digest=approval.evidence_digest,
            scope=approval.scope,
            rule_version=approval.rule_version,
            approved_at=approval.approved_at,
            revoked=True,
        )
        self.store._record_reviewed_approval(artifact_digest, revoked)
        return revoked

    def is_approval_valid(
        self,
        artifact_digest: str,
        *,
        now: datetime,
    ) -> bool:
        """True when an approval exists, is not revoked, and the artifact is
        still untampered (not stale). Does not grant execution authority."""
        artifact = self.store.get(artifact_digest)
        if artifact is None or not self.store.verify(artifact_digest):
            return False
        approval = self.store.get_approval(artifact_digest)
        return (
            approval is not None
            and not approval.revoked
            and approval.reviewer in self.trusted_reviewers
            and approval.artifact_hash == artifact_digest
            and approval.strategy_digest == artifact.identity.parameter_fingerprint
            and bool(approval.scope)
            and bool(approval.rule_version.strip())
            and now.utcoffset() is not None
            and approval.approved_at <= now
            and artifact.state.value == "qualified"
        )

    def authorizes_broker_dispatch(self) -> bool:
        """Approval never authorizes broker dispatch."""
        return False
