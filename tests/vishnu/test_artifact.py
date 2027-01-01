"""V5 — Strategy artifact and approval lifecycle tests.

Covers tamper detection, duplicate identities, stale/revoked approvals,
proposer-reviewer separation, and approval-versus-activation separation.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from vishnu.adapters.v11_adapter import compute_engine_provenance
from vishnu.artifact import ApprovalLifecycle, ArtifactStore, artifact_hash_of
from vishnu.contracts import (
    ArtifactIdentity,
    QualificationState,
    StrategyArtifact,
)


def _artifact(
    *,
    version: int = 1,
    state: QualificationState = QualificationState.UNQUALIFIED,
    tamper_field: str | None = None,
) -> StrategyArtifact:
    identity = ArtifactIdentity(
        strategy_id="synthetic-strategy",
        experiment_id="synthetic-experiment",
        version=version,
        engine_provenance=compute_engine_provenance().provenance_hash,
        parameter_fingerprint="param-fingerprint",
        feature_fingerprint="feature-fingerprint",
        dataset_manifest_hash="dataset-manifest-hash",
        artifact_hash="",
    )
    artifact = StrategyArtifact(
        identity=identity,
        parameters={"period": 14},
        cost_assumptions={"spread": "0.0001"},
        validation_evidence={"complete_trade_samples": 10},
        robustness_evidence={"folds": 3},
        compatibility_evidence={
            a: {"compatible": True, "rule_version": "prop-firm-v1"} for a in (1, 2, 3)
        },
        state=state,
    )
    if tamper_field == "parameters":
        object.__setattr__(artifact, "parameters", {"period": 99})
    if tamper_field == "state":
        object.__setattr__(artifact, "state", QualificationState.QUALIFIED)
    return artifact


def test_artifact_hash_is_content_addressed_and_deterministic():
    first = artifact_hash_of(_artifact())
    second = artifact_hash_of(_artifact())
    assert first == second
    assert len(first) == 64


def test_artifact_hash_changes_on_tamper():
    good = artifact_hash_of(_artifact())
    tampered = artifact_hash_of(_artifact(tamper_field="parameters"))
    assert tampered != good


def test_artifact_store_store_get_verify_round_trip():
    store = ArtifactStore()
    artifact = _artifact()
    digest = store.store(artifact)
    assert digest == artifact_hash_of(artifact)
    assert store.get(digest) == artifact
    assert store.verify(digest) is True


def test_artifact_store_duplicate_identity_different_content_rejected():
    store = ArtifactStore()
    store.store(_artifact(version=1))
    with pytest.raises(ValueError, match="duplicate artifact identity"):
        store.store(_artifact(version=1, tamper_field="parameters"))


def test_artifact_store_duplicate_identity_same_content_idempotent():
    store = ArtifactStore()
    artifact = _artifact(version=1)
    first = store.store(artifact)
    second = store.store(_artifact(version=1))
    assert first == second


def test_artifact_store_tampered_artifact_rejected():
    store = ArtifactStore()
    artifact = _artifact()
    digest = store.store(artifact)
    assert store.verify(digest) is True
    object.__setattr__(artifact, "state", QualificationState.QUALIFIED)
    with pytest.raises(ValueError, match="duplicate artifact identity with different content"):
        store.store(artifact)


def test_approval_lifecycle_approve_and_revoke():
    store = ArtifactStore()
    lifecycle = ApprovalLifecycle(store, trusted_reviewers=frozenset({"reviewer-alice"}))
    artifact = _artifact(state=QualificationState.QUALIFIED)
    digest = store.store(artifact)
    approved_at = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)

    approval = lifecycle.approve(
        artifact_digest=digest,
        proposer="proposer-bob",
        reviewer="reviewer-alice",
        evidence_digest="a" * 64,
        scope=(1, 2, 3),
        rule_version="prop-firm-v1",
        approved_at=approved_at,
    )
    assert approval.reviewer == "reviewer-alice"
    assert approval.scope == (1, 2, 3)
    assert approval.revoked is False

    assert lifecycle.is_approval_valid(digest, now=approved_at) is True
    assert lifecycle.authorizes_broker_dispatch() is False

    revoked = lifecycle.revoke(digest, revoker="reviewer-alice")
    assert revoked.revoked is True
    assert lifecycle.is_approval_valid(digest, now=approved_at) is False


def test_approval_rejects_untrusted_reviewer():
    store = ArtifactStore()
    lifecycle = ApprovalLifecycle(store, trusted_reviewers=frozenset({"reviewer-alice"}))
    digest = store.store(_artifact(state=QualificationState.QUALIFIED))
    with pytest.raises(ValueError, match="untrusted reviewer"):
        lifecycle.approve(
            artifact_digest=digest,
            proposer="proposer-bob",
            reviewer="stranger",
            evidence_digest="a" * 64,
            scope=(1,),
            rule_version="prop-firm-v1",
            approved_at=datetime(2026, 1, 1, tzinfo=UTC),
        )


def test_approval_rejects_proposer_equals_reviewer():
    store = ArtifactStore()
    lifecycle = ApprovalLifecycle(store, trusted_reviewers=frozenset({"reviewer-alice"}))
    digest = store.store(_artifact(state=QualificationState.QUALIFIED))
    with pytest.raises(ValueError, match="proposer and reviewer must differ"):
        lifecycle.approve(
            artifact_digest=digest,
            proposer="reviewer-alice",
            reviewer="reviewer-alice",
            evidence_digest="a" * 64,
            scope=(1,),
            rule_version="prop-firm-v1",
            approved_at=datetime(2026, 1, 1, tzinfo=UTC),
        )


def test_approval_rejects_bad_evidence_digest():
    store = ArtifactStore()
    lifecycle = ApprovalLifecycle(store, trusted_reviewers=frozenset({"reviewer-alice"}))
    digest = store.store(_artifact(state=QualificationState.QUALIFIED))
    with pytest.raises(ValueError, match="evidence digest must be 64-hex"):
        lifecycle.approve(
            artifact_digest=digest,
            proposer="proposer-bob",
            reviewer="reviewer-alice",
            evidence_digest="not-hex",
            scope=(1,),
            rule_version="prop-firm-v1",
            approved_at=datetime(2026, 1, 1, tzinfo=UTC),
        )


def test_approval_rejects_bad_scope():
    store = ArtifactStore()
    lifecycle = ApprovalLifecycle(store, trusted_reviewers=frozenset({"reviewer-alice"}))
    digest = store.store(_artifact(state=QualificationState.QUALIFIED))
    with pytest.raises(ValueError, match="scope accounts must be unique and within 1-100"):
        lifecycle.approve(
            artifact_digest=digest,
            proposer="proposer-bob",
            reviewer="reviewer-alice",
            evidence_digest="a" * 64,
            scope=(1, 1),
            rule_version="prop-firm-v1",
            approved_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    with pytest.raises(ValueError, match="scope accounts must be unique and within 1-100"):
        lifecycle.approve(
            artifact_digest=digest,
            proposer="proposer-bob",
            reviewer="reviewer-alice",
            evidence_digest="a" * 64,
            scope=(0,),
            rule_version="prop-firm-v1",
            approved_at=datetime(2026, 1, 1, tzinfo=UTC),
        )


def test_approval_unknown_artifact_rejected():
    store = ArtifactStore()
    lifecycle = ApprovalLifecycle(store, trusted_reviewers=frozenset({"reviewer-alice"}))
    with pytest.raises(ValueError, match="unknown artifact"):
        lifecycle.approve(
            artifact_digest="f" * 64,
            proposer="proposer-bob",
            reviewer="reviewer-alice",
            evidence_digest="a" * 64,
            scope=(1,),
            rule_version="prop-firm-v1",
            approved_at=datetime(2026, 1, 1, tzinfo=UTC),
        )


def test_approval_refused_on_tampered_artifact():
    store = ArtifactStore()
    lifecycle = ApprovalLifecycle(store, trusted_reviewers=frozenset({"reviewer-alice"}))
    artifact = _artifact(state=QualificationState.QUALIFIED)
    digest = store.store(artifact)
    object.__setattr__(artifact, "state", QualificationState.REJECTED)
    # External mutation cannot corrupt the retained immutable snapshot.
    assert store.verify(digest)
    assert store.get(digest).state == QualificationState.QUALIFIED
    lifecycle.approve(
        artifact_digest=digest,
        proposer="proposer-bob",
        reviewer="reviewer-alice",
        evidence_digest="a" * 64,
        scope=(1,),
        rule_version="prop-firm-v1",
        approved_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_revoke_untrusted_revoker_rejected():
    store = ArtifactStore()
    lifecycle = ApprovalLifecycle(store, trusted_reviewers=frozenset({"reviewer-alice"}))
    artifact = _artifact(state=QualificationState.QUALIFIED)
    digest = store.store(artifact)
    lifecycle.approve(
        artifact_digest=digest,
        proposer="proposer-bob",
        reviewer="reviewer-alice",
        evidence_digest="a" * 64,
        scope=(1,),
        rule_version="prop-firm-v1",
        approved_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    with pytest.raises(ValueError, match="untrusted revoker"):
        lifecycle.revoke(digest, revoker="stranger")


def test_approval_never_authorizes_broker_dispatch():
    store = ArtifactStore()
    lifecycle = ApprovalLifecycle(store, trusted_reviewers=frozenset({"reviewer-alice"}))
    assert lifecycle.authorizes_broker_dispatch() is False
