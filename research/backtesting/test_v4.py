from copy import deepcopy
from datetime import timedelta
from decimal import Decimal as D
from fractions import Fraction

import pytest
from economic_simulator import Simulation
from test_economic_v3 import NOW, account, instrument, order, quote
from validation_registry import ValidationRegistry


def test_atomic_replay_and_conservation_on_mid_event_exception(monkeypatch):
    sim = Simulation((instrument(),), (account("a"), account("b")), D(500), lambda *_: "allow")
    q = quote("EURUSD", 0, "1.1000", "1.1002")
    sim.on_quote(q, max_fill=D(1))
    sim.offer(order("a", "a", "EURUSD", q.available_at))
    sim.offer(order("b", "b", "EURUSD", q.available_at))
    before = deepcopy((sim.accounts, sim.quotes, sim.last_key, sim.events, sim.day_rollover))
    original = sim._mark
    calls = 0

    def fault(value):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("injected after a financial mutation")
        return original(value)

    next_quote = quote("EURUSD", 1, "1.1000", "1.1002")
    with monkeypatch.context() as context:
        context.setattr(sim, "_mark", fault)
        with pytest.raises(RuntimeError):
            sim.on_quote(next_quote, max_fill=D(1))
    assert (sim.accounts, sim.quotes, sim.last_key, sim.events, sim.day_rollover) == before
    sim.on_quote(next_quote, max_fill=D(1))
    after = deepcopy((sim.accounts, sim.events))
    sim.on_quote(next_quote, max_fill=D(1))
    assert (sim.accounts, sim.events) == after
    for account_state in sim.accounts.values():
        assert sim.liabilities(account_state) == sum(
            (lot.risk for lot in account_state.lots), Fraction(0)
        ) + sum((pending.liability for pending in account_state.pending), Fraction(0))


def test_calculated_risk_ignores_caller_and_rollback_on_invalid_stop():
    sim = Simulation((instrument(),), (account("a"),), D(500), lambda *_: "allow")
    q = quote("EURUSD", 0, "1.1000", "1.1002")
    sim.on_quote(q, max_fill=D(1))
    req = order("x", "a", "EURUSD", q.available_at, risk="0", stop_loss=D("1.0900"))
    sim.offer(req)
    assert sim.liabilities(sim.accounts["a"]) == Fraction(522, 5)
    with pytest.raises(ValueError):
        sim.offer(order("invalid", "a", "EURUSD", q.available_at, stop_loss=D("1.2")))
    assert "invalid" not in sim.identities


def test_holdout_registry_persists_and_rejects_modified_strategy(tmp_path):
    path = tmp_path / "validation.sqlite"
    registry = ValidationRegistry(path)
    source = b"immutable synthetic holdout"
    manifest = registry.holdout_manifest("fixture", "synthetic", source)
    dataset = registry.register_dataset(manifest, "holdout", source_bytes=source)
    one = registry.register_strategy(b"strategy v1")
    two = registry.register_strategy(b"strategy changed")
    for consumer in ("vishnu", "screening", "validation"):
        with pytest.raises(PermissionError):
            registry.view(dataset, consumer=consumer)
    attempt = registry.begin_holdout(dataset, one)
    restarted = ValidationRegistry(path)
    with pytest.raises(PermissionError):
        restarted.begin_holdout(dataset, one)
    with pytest.raises(PermissionError):
        restarted.begin_holdout(dataset, two)
    restarted.finish(attempt, b"sealed report")
    with pytest.raises(ValueError):
        restarted.finish(attempt, b"overwrite")
    with pytest.raises(ValueError):
        restarted.register_dataset(manifest, "research")


def test_gap_stress_increases_calculated_risk():
    base = Simulation((instrument(),), (account("a"),), D(1000), lambda *_: "allow")
    from dataclasses import replace

    changed = replace(account("a"), gap_stress=D("0.001"))
    stress = Simulation((instrument(),), (changed,), D(1000), lambda *_: "allow")
    q = quote("EURUSD", 0, "1.1000", "1.1002")
    for sim in (base, stress):
        sim.on_quote(q, max_fill=D(1))
        sim.offer(order("x", "a", "EURUSD", q.available_at))
    assert stress.liabilities(stress.accounts["a"]) > base.liabilities(base.accounts["a"])


def test_workflow_and_accepted_sizing_oracle():
    import runpy
    from pathlib import Path

    from risk_oracle_adapter import accepted_sizing
    from workflow_v4 import run

    evidence = run()
    assert evidence["eligibility"] == "awaiting_independent_review"
    fixture = runpy.run_path(str(Path("tests/unit/test_risk_authority.py")))
    request = fixture["request_for"]()
    actual = accepted_sizing(
        request.sizing, request.signal.side, request.snapshot.currency, D(100), request.requested_at
    )
    assert actual == fixture["size_position"](
        request.sizing, request.signal.side, request.snapshot.currency, D(100), request.requested_at
    )


def test_partial_entry_exit_cost_attribution():
    from trade_analytics import summarize

    sim = Simulation((instrument(),), (account("a"),), D(500), lambda *_: "allow")
    first = quote("EURUSD", 0, "1.1000", "1.1002")
    sim.on_quote(first, max_fill=D("0.05"))
    sim.offer(order("a", "a", "EURUSD", first.available_at))
    sim.on_quote(quote("EURUSD", 1, "1.1001", "1.1003"), max_fill=D("0.05"))
    sim.on_quote(quote("EURUSD", 2, "1.1002", "1.1004"), max_fill=D("0.05"))
    sim.offer(
        order(
            "close",
            "a",
            "EURUSD",
            NOW + timedelta(seconds=2),
            side="sell",
            kind="close",
            qty="0.05",
            risk="0",
        )
    )
    sim.on_quote(quote("EURUSD", 3, "1.1013", "1.1015"), max_fill=D("0.05"))
    result = summarize(sim.accounts["a"])
    assert result["closed_net"] == Fraction(24, 5)
    assert result["by_instrument"]["EURUSD"]["count"] == 1
    assert result["fragments"][0]["duration_seconds"] == 2
