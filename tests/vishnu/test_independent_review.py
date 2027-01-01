"""Behavioral counterexamples from the independent offline review."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from validation_registry import ValidationRegistry

from research_factory import Dataset
from shared_features import FeatureSpec, FeatureStream
from tests.vishnu.test_artifact import _artifact
from tests.vishnu.test_screening import _account, _bars, _instrument, _strategy
from vishnu.adapters import v11_adapter
from vishnu.artifact import ApprovalLifecycle, ArtifactStore
from vishnu.config import ResearchConfig
from vishnu.contracts import QualificationState
from vishnu.dataset_qualification import DatasetQualifier
from vishnu.feature_qualification import FeatureQualifier
from vishnu.fixtures.synthetic import make_synthetic_bars
from vishnu.robustness import CompatibilityEngine
from vishnu.screening import ValidationEngine


def dataset(bars):
    return Dataset(
        version="synthetic",
        instrument="SYNTH",
        timeframe="M1",
        partition="research",
        start=bars[0].event_at,
        end=bars[-1].event_at + timedelta(minutes=1),
        availability_cutoff=bars[-1].available_at,
        lineage="synthetic",
    )


def qualify(tmp_path, bars, **overrides):
    ds = dataset(bars)
    args = ds.model_dump()
    args.update(overrides)
    return DatasetQualifier(ValidationRegistry(tmp_path / "registry.sqlite")).qualify(bars, **args)


def test_dataset_payload_bound(tmp_path):
    bars = make_synthetic_bars(count=40)
    changed = tuple(b.model_copy(update={"volume": b.volume + 1}) for b in bars)
    assert (
        qualify(tmp_path, bars).identity.manifest_hash
        != qualify(tmp_path, changed).identity.manifest_hash
    )


def test_dataset_provenance_bound(tmp_path):
    bars = make_synthetic_bars(count=40)
    assert (
        qualify(tmp_path, bars).identity.manifest_hash
        != qualify(tmp_path, bars, source_provenance="synthetic:alternate").identity.manifest_hash
    )


def test_feature_payload_and_lineage_bound():
    bars = make_synthetic_bars(count=40)
    changed = tuple(b.model_copy(update={"volume": b.volume + 1}) for b in bars)
    q = FeatureQualifier()
    a = q.qualify(FeatureSpec(name="sma"), dataset(bars), bars=bars)
    b = q.qualify(FeatureSpec(name="sma"), dataset(bars), bars=changed)
    assert a.identity.fingerprint != b.identity.fingerprint


@pytest.mark.parametrize("name", ["rsi", "ema", "macd_signal", "adx_wilder", "ichimoku_span_b"])
def test_actual_feature_semantics(name):
    bars = make_synthetic_bars(count=100)
    spec = FeatureSpec(name=name, period=5)
    stream = FeatureStream(spec)
    expected = [stream.update(bar) for bar in bars]
    actual = FeatureQualifier().stream_value(spec, bars)
    assert [row["value"] for row in actual] == expected
    q = FeatureQualifier().qualify(spec, dataset(bars), bars=bars)
    first = next(
        bar.available_at for bar, value in zip(bars, expected, strict=True) if value is not None
    )
    assert q.available_from == first


def test_feature_future_bar_rejected():
    bars = make_synthetic_bars(count=40)
    ds = dataset(bars).model_copy(update={"availability_cutoff": bars[10].available_at})
    assert (
        FeatureQualifier().qualify(FeatureSpec(name="sma"), ds, bars=bars).state
        == QualificationState.REJECTED
    )


def test_preexisting_engine_drift_rejected(tmp_path, monkeypatch):
    files = v11_adapter._frozen_engine_files()
    changed = tmp_path / "research_job.py"
    changed.write_bytes(files["research_job.py"].read_bytes() + b"\n# drift\n")
    files["research_job.py"] = changed
    monkeypatch.setattr(v11_adapter, "_frozen_engine_files", lambda: files)
    with pytest.raises(v11_adapter.V11EngineDrift):
        v11_adapter.V11FrozenEngine()


def test_arbitrary_commit_label_rejected():
    with pytest.raises(v11_adapter.V11EngineDrift):
        v11_adapter.V11FrozenEngine(commit="unapproved")


def test_rule_limit_not_ignored():
    engine = CompatibilityEngine(rule_resolver=lambda _: {"max_drawdown": "0.01"})
    assert engine.assess_account(1, "synthetic-rule", "0.02").compatible is False


@pytest.mark.parametrize("rule", [{}, {"max_drawdown": "NaN"}, {"max_drawdown": "-1"}])
def test_malformed_rules_unverified(rule):
    assert (
        CompatibilityEngine(rule_resolver=lambda _: rule)
        .assess_account(1, "synthetic-rule", "0.02")
        .compatible
        is None
    )


def test_unqualified_artifact_cannot_be_approved():
    store = ArtifactStore()
    digest = store.store(_artifact())
    lifecycle = ApprovalLifecycle(store, frozenset({"synthetic-reviewer"}))
    with pytest.raises(ValueError, match="qualified"):
        lifecycle.approve(
            digest,
            proposer="synthetic-proposer",
            reviewer="synthetic-reviewer",
            evidence_digest="a" * 64,
            scope=(1,),
            rule_version="synthetic-rule",
            approved_at=datetime(2026, 1, 1, tzinfo=UTC),
        )


def test_approval_not_valid_before_timestamp():
    store = ArtifactStore()
    digest = store.store(_artifact(state=QualificationState.QUALIFIED))
    lifecycle = ApprovalLifecycle(store, frozenset({"synthetic-reviewer"}))
    when = datetime(2026, 1, 1, tzinfo=UTC)
    lifecycle.approve(
        digest,
        proposer="synthetic-proposer",
        reviewer="synthetic-reviewer",
        evidence_digest="a" * 64,
        scope=(1,),
        rule_version="prop-firm-v1",
        approved_at=when,
    )
    assert not lifecycle.is_approval_valid(digest, now=when - timedelta(seconds=1))


def test_validation_folds_do_not_evaluate_training_partition():
    bars = _bars(60)
    result = ValidationEngine(_instrument(), _account()).validate(
        _strategy(), bars[:30], bars[30:], train_window=20, test_window=10, step=5
    )
    assert result.report["folds"]
    assert all(fold["bounds"][1] >= 30 for fold in result.report["folds"])


@pytest.mark.parametrize(
    "change",
    [{"max_rows": 10001}, {"train_window": -1}, {"compute_provider": "kaggle"}, {"spread": "NaN"}],
)
def test_config_rejects_bypass(change):
    with pytest.raises(ValueError):
        ResearchConfig(dataset_version="synthetic", instrument="SYNTH", timeframe="M1", **change)


def test_artifact_approval_identity_is_hashed():
    from vishnu.artifact import artifact_hash_of

    artifact = _artifact()
    assert artifact_hash_of(artifact) != artifact_hash_of(
        replace(artifact, approval_identity="forged")
    )


def test_missing_dataset_bar_rejected(tmp_path):
    bars = make_synthetic_bars(count=40)
    with pytest.raises(ValueError, match="missing or mixed"):
        qualify(tmp_path, bars[:10] + bars[11:])


def test_duplicate_event_with_later_availability_rejected(tmp_path):
    bars = make_synthetic_bars(count=40)
    changed = (
        bars[:10]
        + (bars[9].model_copy(update={"available_at": bars[10].available_at}),)
        + bars[11:]
    )
    with pytest.raises(ValueError, match="duplicate or reversed"):
        qualify(tmp_path, changed)
    assert (
        FeatureQualifier().qualify(FeatureSpec(name="sma"), dataset(bars), bars=changed).state
        == QualificationState.REJECTED
    )


@pytest.mark.parametrize("limit", ["NaN", "Infinity", "-1", "0", "0.05"])
def test_drawdown_envelope_cannot_be_loosened(limit):
    with pytest.raises(ValueError):
        CompatibilityEngine(max_drawdown_risk=limit)


def test_artifact_get_does_not_expose_mutable_evidence():
    store = ArtifactStore()
    digest = store.store(_artifact())
    snapshot = store.get(digest)
    snapshot.parameters["period"] = 99
    assert store.get(digest).parameters["period"] == 14
    assert store.verify(digest)


def test_direct_approval_injection_rejected():
    from vishnu.contracts import ApprovalRecord

    store = ArtifactStore()
    digest = store.store(_artifact())
    forged = ApprovalRecord(
        digest, "forged", "untrusted", "a" * 64, (1,), "rule", datetime(2026, 1, 1, tzinfo=UTC)
    )
    with pytest.raises(PermissionError):
        store.record_approval(digest, forged)


@pytest.mark.parametrize(
    "scope,rule",
    [((), "prop-firm-v1"), ((True,), "prop-firm-v1"), ((4,), "prop-firm-v1"), ((1,), "other-rule")],
)
def test_approval_scope_and_rule_bypasses(scope, rule):
    store = ArtifactStore()
    digest = store.store(_artifact(state=QualificationState.QUALIFIED))
    lifecycle = ApprovalLifecycle(store, frozenset({"synthetic-reviewer"}))
    with pytest.raises(ValueError):
        lifecycle.approve(
            digest,
            proposer="synthetic-proposer",
            reviewer="synthetic-reviewer",
            evidence_digest="a" * 64,
            scope=scope,
            rule_version=rule,
            approved_at=datetime(2026, 1, 1, tzinfo=UTC),
        )


def test_robustness_accepts_fractional_economic_evidence(monkeypatch):
    from fractions import Fraction

    from vishnu import robustness

    monkeypatch.setattr(
        robustness,
        "validate_actual",
        lambda *args, **kwargs: {
            "folds": [
                {"test": {"max_equity_drawdown": Fraction(1, 3), "marked_net": Fraction(2, 3)}}
            ],
            "complete_trade_samples": 1,
            "eligible_for_review": False,
        },
    )
    result = robustness.RobustnessEngine(_instrument(), _account()).assess(_strategy(), _bars())
    assert str(result.drawdown_analysis["max_equity_drawdown"]).startswith("0.333333")


@pytest.mark.parametrize(
    "job,seed,config",
    [("../escape", 0, {}), ("bounded", 1, {}), ("bounded", 0, {"commission": "ignored"})],
)
def test_v11_job_identity_and_silent_config_bypasses(tmp_path, job, seed, config):
    engine = v11_adapter.V11FrozenEngine(checkpoint_dir=tmp_path)
    with pytest.raises(ValueError):
        engine.run_qualification_job(
            job_id=job,
            strategies=[_strategy()],
            bars=_bars(),
            instrument="SYNTH",
            timeframe="M5",
            seed=seed,
            config=config,
        )


def test_source_partition_relabeling_without_source_bytes_rejected(tmp_path):
    bars = make_synthetic_bars(count=40)
    assert qualify(tmp_path, bars).state == QualificationState.QUALIFIED
    relabeled = qualify(
        tmp_path,
        bars,
        version="renamed",
        partition="validation",
        source_bytes=b"different optional caller bytes",
    )
    assert relabeled.state == QualificationState.REJECTED
    assert "same source cannot change partition" in relabeled.rejection_reason


def test_vishnu_cannot_open_holdout(tmp_path):
    with pytest.raises(ValueError, match="sealed holdout"):
        qualify(tmp_path, make_synthetic_bars(count=40), partition="holdout")


def test_screening_equivalent_candidates_rejected():
    from vishnu.screening import ScreeningEngine

    with pytest.raises(ValueError, match="duplicate_candidate"):
        ScreeningEngine(_instrument(), _account()).screen([_strategy(), _strategy()], _bars())


def test_readiness_does_not_claim_drifted_engine_is_ready(monkeypatch):
    from vishnu import readiness

    def drift():
        raise v11_adapter.V11EngineDrift("synthetic drift")

    monkeypatch.setattr(readiness, "compute_engine_provenance", drift)
    result = readiness.build_readiness_report()
    assert not result.vishnu_ready
    assert not next(c for c in result.components if c.name == "vishnu.frozen_v11_integration").ready


def test_dataset_cannot_hide_missing_boundary_bars(tmp_path):
    bars = make_synthetic_bars(count=40)
    with pytest.raises(ValueError, match="incomplete declared"):
        qualify(tmp_path, bars, end=bars[-1].event_at + timedelta(minutes=2))


def test_declared_feature_warmup_enforced():
    bars = make_synthetic_bars(count=60)
    result = FeatureQualifier().qualify(
        FeatureSpec(name="sma"), dataset(bars), bars=bars, warmup_bars=40
    )
    assert result.available_from == bars[40].available_at


def test_numeric_reformat_cannot_relabel_source_partition(tmp_path):
    from decimal import Decimal

    bars = make_synthetic_bars(count=40)
    assert qualify(tmp_path, bars).state == QualificationState.QUALIFIED
    changed = tuple(
        b.model_copy(
            update={
                name: Decimal(format(getattr(b, name), ".5f"))
                for name in ("open", "high", "low", "close", "volume")
            }
        )
        for b in bars
    )
    assert qualify(tmp_path, changed, partition="validation").state == QualificationState.REJECTED


@pytest.mark.parametrize("timeframe,minutes", [("M5", 5), ("M15", 15), ("H1", 60)])
def test_synthetic_completed_bar_not_available_before_close(timeframe, minutes):
    bars = make_synthetic_bars(count=10, timeframe=timeframe, timestamp_basis="bar_open")
    assert all(b.available_at >= b.event_at + timedelta(minutes=minutes) for b in bars)


def test_frozen_v11_refuses_contiguous_bar_open_availability(tmp_path):
    bars = make_synthetic_bars(count=60, timeframe="M5", timestamp_basis="bar_open")
    engine = v11_adapter.V11FrozenEngine(checkpoint_dir=tmp_path)
    with pytest.raises(ValueError, match="noncausal timeframe availability"):
        engine.run_qualification_job(
            job_id="synthetic-open-fixture",
            strategies=[_strategy()],
            bars=bars,
            instrument="SYNTH",
            timeframe="M5",
            config={"train": 30, "test": 15, "step": 5},
        )


def test_partial_drawdown_rule_does_not_certify_full_account_compatibility():
    result = CompatibilityEngine(rule_resolver=lambda _: {"max_drawdown": "0.03"}).assess_account(
        1, "synthetic-rule", "0.01"
    )
    assert result.compatible is None
    assert result.evidence["drawdown_envelope_passed"] is True


def test_descriptive_robustness_does_not_grant_qualification(monkeypatch):
    from vishnu import robustness

    monkeypatch.setattr(
        robustness,
        "validate_actual",
        lambda *args, **kwargs: {
            "folds": [],
            "complete_trade_samples": 1,
            "eligible_for_review": True,
        },
    )
    result = robustness.RobustnessEngine(_instrument(), _account()).assess(_strategy(), _bars())
    assert result.state == QualificationState.UNVERIFIED
