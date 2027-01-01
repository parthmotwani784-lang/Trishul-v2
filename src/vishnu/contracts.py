"""VISHNU shared contracts and types.

All types here are VISHNU-owned. They reuse baseline research contracts
(read-only) but introduce no frozen-engine, Night Backtester, A24, or
financial-policy changes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Final

VISHNU_ENGINE_VERSION: Final[str] = "vishnu-research-v1.0"
MAX_BARS: Final[int] = 4096
MAX_ROWS: Final[int] = 10_000
MAX_SENSITIVITY_VARIANTS: Final[int] = 8
MAX_STRESS_SPREADS: Final[int] = 8
MAX_WALK_FORWARD_FOLDS: Final[int] = 8
MAX_SCREEN_BATCH: Final[int] = 32


class QualificationState(StrEnum):
    """Lifecycle state of a qualified artifact or evidence item."""

    UNQUALIFIED = "unqualified"
    QUALIFIED = "qualified"
    REJECTED = "rejected"
    DEFERRED = "deferred"
    UNVERIFIED = "unverified"


class EvidenceKind(StrEnum):
    DATASET = "dataset"
    FEATURE = "feature"
    SCREENING = "screening"
    VALIDATION = "validation"
    ROBUSTNESS = "robustness"
    COMPATIBILITY = "compatibility"
    ARTIFACT = "artifact"
    APPROVAL = "approval"


@dataclass(frozen=True)
class DatasetIdentity:
    """Immutable identity of a qualified synthetic dataset."""

    version: str
    instrument: str
    timeframe: str
    partition: str
    start: datetime
    end: datetime
    availability_cutoff: datetime
    lineage: str
    source_provenance: str
    manifest_hash: str
    row_count: int
    volume_kind: str | None = None


@dataclass(frozen=True)
class QualifiedDataset:
    identity: DatasetIdentity
    state: QualificationState = QualificationState.UNQUALIFIED
    evidence: dict[str, object] = field(default_factory=dict)
    rejection_reason: str | None = None


@dataclass(frozen=True)
class FeatureIdentity:
    """Immutable identity of a qualified feature configuration."""

    dataset_version: str
    implementation: str
    parameters: tuple[tuple[str, str], ...]
    window: int
    lineage: str
    fingerprint: str


@dataclass(frozen=True)
class QualifiedFeature:
    identity: FeatureIdentity
    state: QualificationState = QualificationState.UNQUALIFIED
    available_from: datetime | None = None
    warmup_bars: int = 0
    rejection_reason: str | None = None


@dataclass(frozen=True)
class ScreeningResult:
    candidate_id: str
    state: QualificationState = QualificationState.UNQUALIFIED
    score: object = None
    rejection_reason: str | None = None
    evidence: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ValidationResult:
    candidate_id: str
    state: QualificationState = QualificationState.UNQUALIFIED
    report: dict[str, object] = field(default_factory=dict)
    rejection_reason: str | None = None


@dataclass(frozen=True)
class RobustnessResult:
    candidate_id: str
    state: QualificationState = QualificationState.UNQUALIFIED
    sensitivity: dict[str, object] = field(default_factory=dict)
    regime_results: dict[str, object] = field(default_factory=dict)
    cost_sensitivity: dict[str, object] = field(default_factory=dict)
    drawdown_analysis: dict[str, object] = field(default_factory=dict)
    rejection_reason: str | None = None


@dataclass(frozen=True)
class CompatibilityResult:
    account_id: int
    rule_version: str
    compatible: bool | None = None  # None = unverified/unsupported
    evidence: dict[str, object] = field(default_factory=dict)
    rejection_reason: str | None = None


@dataclass(frozen=True)
class ArtifactIdentity:
    strategy_id: str
    experiment_id: str
    version: int
    engine_provenance: str
    parameter_fingerprint: str
    feature_fingerprint: str
    dataset_manifest_hash: str
    artifact_hash: str


@dataclass(frozen=True)
class StrategyArtifact:
    identity: ArtifactIdentity
    parameters: dict[str, object]
    cost_assumptions: dict[str, object]
    validation_evidence: dict[str, object]
    robustness_evidence: dict[str, object]
    compatibility_evidence: dict[int, object]
    state: QualificationState = QualificationState.UNQUALIFIED
    approval_identity: str | None = None
    rejection_reason: str | None = None


@dataclass(frozen=True)
class ApprovalRecord:
    artifact_hash: str
    strategy_digest: str
    reviewer: str
    evidence_digest: str
    scope: tuple[int, ...]
    rule_version: str
    approved_at: datetime
    revoked: bool = False


@dataclass(frozen=True)
class QualificationVerdict:
    candidate_id: str
    state: QualificationState
    reasons: tuple[str, ...] = ()
    evidence: dict[str, object] = field(default_factory=dict)
