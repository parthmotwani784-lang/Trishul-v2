from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D

import pytest
from economic_simulator import Simulation
from pipeline_v5 import (
    SyntheticDecision,
    research_approval,
    screen_batch,
    simulate_strategy,
    validate_strategy,
)
from research_factory import Bar, Dataset
from strategy_v5 import StrategyRuntime, calibrated_candidate, rule_candidates
from test_economic_v3 import NOW, account, instrument, order, quote
from validation_registry import ValidationRegistry


def bars():
    prices = (2000, 2001, 2002, 2003, 2000, 1999, 1998, 1997,
              1999, 2001, 2003, 2004)
    return tuple(
        Bar(event_at=NOW + timedelta(minutes=i),
            available_at=NOW + timedelta(minutes=i),
            open=D(price), high=D(price), low=D(price), close=D(price))
        for i, price in enumerate(prices)
    )


def candidates():
    return tuple(rule_candidates(name="synthetic", instrument="XAUUSD", timeframe="M1",
                                 modes=("momentum", "mean_reversion"), periods=(2,)))


def test_distinct_executable_strategies_screen_and_simulate_differently():
    momentum, reversal = candidates()
    data = bars()
    screened = screen_batch((momentum, reversal), data, cost_per_side=D("0.1"))
    assert len(screened) == 2
    assert screened[0]["strategy"] != screened[1]["strategy"]
    assert screened[0]["net"] != screened[1]["net"]
    histories = []
    for strategy in (momentum, reversal):
        sim, signals = simulate_strategy(strategy, data, instrument("XAUUSD"),
                                         (account("a"), account("b")), spread=D("0.1"),
                                         portfolio_limit=D(1000), max_fill=D("0.1"))
        assert signals
        assert sim.accounts["a"].trades != sim.accounts["b"].trades or sim.accounts["a"].trades
        assert sum(sim.liabilities(a) for a in sim.accounts.values()) <= sim.limit
        histories.append((tuple((s.action, s.id) for s in signals),
                          tuple(sim.accounts["a"].trades)))
    assert histories[0] != histories[1]


def test_historical_live_parity_and_unavailable_research():
    strategy = candidates()[0]
    data = bars()
    historical = StrategyRuntime((strategy,), (research_approval(strategy),))
    live = StrategyRuntime((strategy,), (research_approval(strategy),))
    replay = tuple(s for bar in data for s in historical.on_bar("XAUUSD", "M1", bar))
    # No research service is constructed or invoked by the preloaded runtime.
    stream = tuple(s for bar in data for s in live.on_bar("XAUUSD", "M1", bar))
    assert replay == stream
    assert historical.features["XAUUSD", "M1", 2].values == live.features["XAUUSD", "M1", 2].values
    assert live.on_bar("XAUUSD", "M1", data[-1]) == ()
    with pytest.raises(ValueError):
        live.on_bar("XAUUSD", "M1", data[-2])
    with pytest.raises(ValueError):
        live.on_bar("XAUUSD", "M1", data[-1].model_copy(update={"close": D(2500), "high": D(2500)}))


def test_shadow_does_not_publish_and_unsupported_rule_is_rejected(monkeypatch):
    from strategy_v5 import ExecutableStrategy

    strategy = candidates()[0]
    shadow = replace(research_approval(strategy), deployment="shadow")
    runtime = StrategyRuntime((strategy,), (shadow,))

    def unavailable(*_args, **_kwargs):
        raise RuntimeError("research unavailable")

    monkeypatch.setattr("strategy_v5.rule_candidates", unavailable)
    assert all(runtime.on_bar("XAUUSD", "M1", bar) == () for bar in bars())
    assert runtime.signals == []
    with pytest.raises(ValueError):
        ExecutableStrategy("invalid", 1, "XAUUSD", "M1", "unimplemented", 2,
                           D(0), D(10), D(20), D("0.1"), "synthetic")


def test_unapproved_stale_duplicate_and_account_specific_signal_permission():
    strategy = candidates()[0]
    with pytest.raises(PermissionError):
        StrategyRuntime((strategy,), ())
    with pytest.raises(PermissionError):
        StrategyRuntime((replace(strategy, threshold=D(99)),),
                        (research_approval(strategy),))
    runtime = StrategyRuntime((strategy,), (research_approval(strategy),))
    runtime.on_bar("XAUUSD", "M1", bars()[0])
    signal = runtime.on_bar("XAUUSD", "M1", bars()[1])[0]
    decision = SyntheticDecision(frozenset({"a"}))
    assert not decision.admit(signal, "b", at=signal.generated_at)
    assert decision.admit(signal, "a", at=signal.generated_at)
    assert not decision.admit(signal, "a", at=signal.generated_at)
    assert not SyntheticDecision(frozenset({"a"})).admit(signal, "a", at=signal.expires_at)
    assert signal.stop < signal.reference_price < signal.take


def test_calibration_partition_validation_and_source_identity(tmp_path):
    data = bars()
    ds = Dataset(version="synthetic", instrument="XAUUSD", timeframe="M1",
                 partition="research", start=NOW, end=NOW + timedelta(minutes=12),
                 availability_cutoff=NOW + timedelta(minutes=12), lineage="synthetic")
    strategy = calibrated_candidate(ds, data, name="calibrated")
    assert strategy == calibrated_candidate(ds, data, name="calibrated")
    with pytest.raises(PermissionError):
        calibrated_candidate(ds.model_copy(update={"partition": "holdout"}), data,
                             name="forbidden")
    report, report_digest = validate_strategy(strategy, data[:6], data[6:], cost=D("0.1"))
    assert len(report_digest) == 64 and "validation_net" in report
    registry = ValidationRegistry(tmp_path / "registry.sqlite")
    source = b"same synthetic bytes"
    one = registry.register_dataset(registry.holdout_manifest("name one", "synthetic", source),
                                    "holdout", source_bytes=source)
    two = registry.register_dataset(registry.holdout_manifest("renamed", "synthetic", source),
                                    "holdout", source_bytes=source)
    with pytest.raises(PermissionError):
        registry.register_dataset(b"relabeled", "research", source_bytes=b"same synthetic bytes")
    sid = registry.register_strategy(strategy.configuration_digest.encode())
    registry.begin_holdout(one, sid)
    restarted = ValidationRegistry(tmp_path / "registry.sqlite")
    with pytest.raises(PermissionError):
        restarted.begin_holdout(two, sid)


def test_atomic_keyword_offer_and_conflicting_duplicate_liquidity(monkeypatch):
    sim = Simulation((instrument(),), (account("a"),), D(500), lambda *_: "allow")
    q = quote("EURUSD", 0, "1.1000", "1.1002")
    sim.on_quote(q, max_fill=D(1))
    request = order("keyword", "a", "EURUSD", q.available_at)
    original = sim._modeled_risk

    def fault(*args):
        raise RuntimeError("synthetic injected fault")

    with monkeypatch.context() as context:
        context.setattr(sim, "_modeled_risk", fault)
        with pytest.raises(RuntimeError):
            sim.offer(order=request)
    assert "keyword" not in sim.identities and "keyword" not in sim.order_identity
    monkeypatch.setattr(sim, "_modeled_risk", original)
    sim.offer(order=request)
    before = deepcopy((sim.accounts, sim.events))
    sim.offer(order=request)
    assert (sim.accounts, sim.events) == before
    with pytest.raises(ValueError):
        sim.offer(order=replace(request, quantity=D("0.2")))
    with pytest.raises(ValueError):
        sim.on_quote(q, max_fill=D("0.5"))
    assert (sim.accounts, sim.events) == before


def test_invalid_gap_stress_rejected():
    with pytest.raises(ValueError):
        replace(account("a"), gap_stress=D("-1"))
