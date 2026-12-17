"""Synthetic registry approval, immutable version and deployment fencing checks."""

import runpy
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from research_factory import Bar
from shared_features import FeatureSpec
from strategy_v6 import feature_combinations
from trishul.a24.brahma import BarEvent
from trishul.a24.decision import Candidate, DecisionEngine
from trishul.a24.features import FeatureCoordinator
from trishul.a24.registry import StrategyRegistry
from trishul.a24.runtime import LiveRuntime
from trishul.contracts.execution import ExecutionReport, OrderIntent
from trishul.contracts.strategy_feedback import StrategyFeedback
from trishul.contracts.strategy_protection import StrategyProtection
from trishul.contracts.types import canonical_bytes, decode_contract
from trishul.shiva.execution import Shiva
from trishul.shiva.simulator import SimulatedBroker


def strategy():
    return next(
        feature_combinations(
            name="fixture",
            instrument="SYNTHETIC",
            timeframe="M1",
            specifications=(FeatureSpec("sma", period=3),),
            thresholds=(Decimal("100"),),
        )
    )


def test_approval_scope_immutability_revoke_and_restart(tmp_path):
    item = strategy()
    path = tmp_path / "registry.sqlite"
    registry = StrategyRegistry(path, frozenset({"reviewer"}))
    registry.propose(item, "proposer")
    registry.propose(item, "proposer")
    assert registry.approval(item, "account-a") is None
    with pytest.raises(PermissionError):
        registry.approve(
            item,
            reviewer="untrusted",
            evidence="a" * 64,
            deployment="active",
            accounts=("account-a",),
        )
    approved = registry.approve(
        item, reviewer="reviewer", evidence="a" * 64, deployment="active", accounts=("account-a",)
    )
    assert approved.strategy_id == item.identity
    reopened = StrategyRegistry(path, frozenset({"reviewer"}))
    assert reopened.approval(item, "account-a") == approved
    assert reopened.approval(item, "account-b") is None
    with pytest.raises(PermissionError):
        reopened.approve(
            item,
            reviewer="reviewer",
            evidence="b" * 64,
            deployment="active",
            accounts=("account-b",),
        )
    reopened.revoke(item, reviewer="reviewer")
    assert reopened.approval(item, "account-a") is None
    with pytest.raises(PermissionError):
        reopened.approve(
            item,
            reviewer="reviewer",
            evidence="c" * 64,
            deployment="active",
            accounts=("account-a",),
        )


def test_runtime_shares_feature_updates_and_fences_signal_replay(tmp_path):
    item = strategy()
    spec = item.components[0].feature
    registry = StrategyRegistry(tmp_path / "registry.sqlite", frozenset({"reviewer"}))
    registry.propose(item, "proposer")
    registry.approve(
        item, reviewer="reviewer", evidence="a" * 64, deployment="active", accounts=("a", "b")
    )
    path = tmp_path / "features.sqlite"
    features = FeatureCoordinator(path, (("SYNTHETIC", "M1", spec),))
    runtime = LiveRuntime(features, registry, ((item, "a"), (item, "b")))
    emitted = ()
    for sequence in range(1, 5):
        at = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=sequence)
        bar = Bar(
            event_at=at,
            available_at=at,
            open=Decimal("101"),
            high=Decimal("102"),
            low=Decimal("100"),
            close=Decimal("101"),
            timeframe="M1",
        )
        generated = runtime.ingest(BarEvent("SYNTHETIC", "M1", sequence, bar), at=at)
        if generated:
            emitted = generated
    assert len(emitted) == 2 and all(item.signal is not None for item in emitted)
    assert features._factory.streams[("SYNTHETIC", "M1", spec)].updates == 4
    first = emitted[0]
    assert not runtime.consume(first.account_alias, first.signal, at=at, desired=Decimal("1"))
    assert runtime.consume(first.account_alias, first.signal, at=at, desired=Decimal("0.1"))
    assert not runtime.consume(first.account_alias, first.signal, at=at, desired=Decimal("0.1"))
    reopened = FeatureCoordinator(path, (("SYNTHETIC", "M1", spec),))
    with pytest.raises(ValueError, match="feedback recovery"):
        LiveRuntime(reopened, registry, ((item, "a"),))


def test_unmapped_protective_proposals_never_reach_risk_or_broker(tmp_path):
    guard = runpy.run_path(str(Path(__file__).with_name("test_guardian.py")))
    fixture = guard["FIXTURE"]
    kit = fixture["prepare"]()
    db, clock, (ready,) = guard["use"](tmp_path / "risk.sqlite", kit)
    pair = guard["healthy"](db, ready)[1]
    item = next(
        feature_combinations(
            name="fixture",
            instrument=ready.request.signal.instrument_id,
            timeframe="M1",
            specifications=(FeatureSpec("sma", period=3),),
            thresholds=(Decimal("100"),),
            quantity=Decimal("1"),
        )
    )
    spec = item.components[0].feature
    registry = StrategyRegistry(tmp_path / "registry.sqlite", frozenset({"reviewer"}))
    registry.propose(item, "proposer")
    registry.approve(
        item, reviewer="reviewer", evidence="a" * 64, deployment="active", accounts=("a",)
    )
    features = FeatureCoordinator(tmp_path / "features.sqlite", ((item.instrument, "M1", spec),))
    runtime = LiveRuntime(features, registry, ((item, "a"),))
    generated = ()
    for sequence in range(1, 4):
        at = clock.at - timedelta(minutes=3 - sequence)
        bar = Bar(
            event_at=at,
            available_at=at,
            open=Decimal("101"),
            high=Decimal("102"),
            low=Decimal("100"),
            close=Decimal("101"),
            timeframe="M1",
        )
        generated = runtime.ingest(BarEvent(item.instrument, "M1", sequence, bar), at=at)
    assert len(generated) == 1 and generated[0].signal is not None
    signal = generated[0].signal
    evidence = runtime.protection_evidence("a", ready.request.session.account, signal)
    assert decode_contract(StrategyProtection, canonical_bytes(evidence)) == evidence
    assert evidence.source_sequence == generated[0].source.source_sequence
    assert evidence.reference_price == generated[0].source.reference_price
    assert evidence.stop == generated[0].source.stop
    assert evidence.take == generated[0].source.take
    assert evidence.quantity_numerator == generated[0].source.quantity_proposal.numerator
    assert evidence.quantity_denominator == generated[0].source.quantity_proposal.denominator
    with pytest.raises(ValueError):
        runtime.protection_evidence("other", ready.request.session.account, signal)
    with pytest.raises(ValueError):
        StrategyProtection.model_validate(evidence.model_dump() | {"stop": evidence.take})
    intent = OrderIntent(
        schema_version=1,
        kind="order_intent",
        intent_id="synthetic-intent",
        session=ready.request.session,
        strategy=signal.strategy,
        rule_digest="a" * 64,
        signal_id=signal.signal_id,
        instrument_id=signal.instrument_id,
        side=signal.side,
        quantity=Decimal("1"),
        order_type="market",
        limit_price=None,
        purpose="new_risk",
        risk_decision_id="decision",
        reservation_id="reservation",
        protective_authorization_id=None,
        created_at=clock.at,
        expires_at=clock.at + timedelta(minutes=1),
    )
    report = ExecutionReport(
        schema_version=1,
        kind="execution_report",
        report_id="synthetic-report",
        intent_id=intent.intent_id,
        session=intent.session,
        instrument_id=intent.instrument_id,
        side=intent.side,
        broker_order_id="fixture-order",
        broker_event_id="fixture-event",
        status="partial_fill",
        requested_quantity=intent.quantity,
        fill_quantity=Decimal("0.5"),
        fill_price=Decimal("101"),
        cumulative_quantity=Decimal("0.5"),
        event_at=clock.at,
        received_at=clock.at,
    )
    feedback = StrategyFeedback(
        schema_version=1,
        kind="strategy_feedback",
        sequence=1,
        protection=evidence,
        intent=intent,
        report=report,
        evidence_digest="b" * 64,
    )
    assert decode_contract(StrategyFeedback, canonical_bytes(feedback)) == feedback
    with pytest.raises(ValueError):
        StrategyFeedback.model_validate(
            feedback.model_dump() | {"intent": intent.model_dump() | {"signal_id": "other"}}
        )
    with pytest.raises(ValueError):
        StrategyFeedback.model_validate(feedback.model_dump() | {"sequence": 0})
    with pytest.raises(ValueError):
        StrategyFeedback.model_validate(
            feedback.model_dump() | {"report": report.model_dump() | {"broker_event_id": None}}
        )
    with pytest.raises(ValueError):
        StrategyFeedback.model_validate(
            feedback.model_dump() | {"intent": intent.model_dump() | {"quantity": Decimal("2")}}
        )
    admission = fixture["admission"](ready, pair)
    admission = admission.model_copy(
        update={"request": admission.request.model_copy(update={"signal": signal})}
    )
    broker = SimulatedBroker()
    engine = DecisionEngine(
        registry, {"a": ready.request.session.account}, db, Shiva(db, broker), runtime
    )
    outcome = engine.route((Candidate("a", item, signal, admission),), at=clock.at)[0]
    assert outcome.reason == "protective_proposal_contract_required"
    assert broker.calls == 0
    assert db.balances(ready.request.session.account)[0].total == 0
