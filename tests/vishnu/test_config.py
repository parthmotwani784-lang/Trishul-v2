"""V6 — Shared configuration tests."""

from __future__ import annotations

import pytest

from vishnu.config import ObservedProgress, QualificationProjection, ResearchConfig


def test_research_config_defaults_offline_and_bounded():
    config = ResearchConfig(
        dataset_version="ds-v1",
        instrument="SYNTH",
        timeframe="M5",
    )
    assert config.kaggle_enabled is False
    assert config.compute_provider == "local"
    assert config.max_drawdown_risk == "0.04"
    assert config.max_candidates == 32
    assert config.max_concurrent_jobs == 1
    assert config.notification_enabled is False
    assert config.artifact_approval_status == "unapproved"


def test_research_config_rejects_kaggle():
    with pytest.raises(ValueError, match="Kaggle is not authorized"):
        ResearchConfig(
            dataset_version="ds-v1",
            instrument="SYNTH",
            timeframe="M5",
            kaggle_enabled=True,
        )


def test_research_config_bounds():
    with pytest.raises(ValueError, match="max_candidates must be bounded"):
        ResearchConfig(
            dataset_version="ds-v1", instrument="SYNTH", timeframe="M5", max_candidates=0
        )
    with pytest.raises(ValueError, match="max_replays must be bounded"):
        ResearchConfig(dataset_version="ds-v1", instrument="SYNTH", timeframe="M5", max_replays=0)
    with pytest.raises(ValueError, match="max_concurrent_jobs must be bounded"):
        ResearchConfig(
            dataset_version="ds-v1", instrument="SYNTH", timeframe="M5", max_concurrent_jobs=0
        )
    with pytest.raises(ValueError, match="max_seconds_per_job must be bounded"):
        ResearchConfig(
            dataset_version="ds-v1", instrument="SYNTH", timeframe="M5", max_seconds_per_job=0
        )


def test_observed_progress_defaults():
    progress = ObservedProgress()
    assert progress.jobs_started == 0
    assert progress.jobs_completed == 0
    assert progress.candidates_screened == 0
    assert progress.candidates_rejected == 0
    assert progress.last_updated is None


def test_qualification_projection_defaults():
    projection = QualificationProjection(candidate_id="synthetic", state="qualified")
    assert projection.evidence_digest is None
    assert "does not certify live performance" in projection.projection_note

    stamped = QualificationProjection(
        candidate_id="synthetic",
        state="rejected",
        evidence_digest="a" * 64,
        projection_note="custom note",
    )
    assert stamped.evidence_digest == "a" * 64
