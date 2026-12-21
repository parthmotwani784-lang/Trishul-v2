"""Exercise the installed simulator through the canonical synthetic A24 fixture."""

import hashlib
import json
import runpy
import sqlite3
import subprocess
import sys
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from shared_features import FeatureSpec
from strategy_v6 import feature_combinations
from trishul.a24.registry import StrategyRegistry
from trishul.contracts.identity import StrategyIdentity
from trishul.contracts.policy_integration import PolicyAdmission, StrategyProfile
from trishul.contracts.rule_evidence import record_digest
from trishul.data_factory.store import DatasetStore, Partition
from trishul.data_factory.ticks import Tick
from trishul.offline.settings import OfflineSettings, StrategyBinding
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.integration_store import get
from trishul.simulator.authority import (
    AccountEvidence,
    ReplayAuthority,
    ReplayAuthoritySettings,
    provision_reviewed_quote,
)
from trishul.simulator.checkpoint import CheckpointManager, sqlite_digest
from trishul.simulator.contracts import (
    AccountLifecycleStage,
    CashFlowType,
    ChallengeConfig,
    ChallengeType,
    ExecutionScenarioType,
    FeeSchedule,
    FirmAccountBinding,
    SimulatorConfig,
)
from trishul.simulator.orchestrator import ReplayState

A24 = runpy.run_path(str(Path(__file__).parent / "unit/test_a24_lifecycle.py"))
GUARD = A24["GUARD"]
FIXTURE = GUARD["FIXTURE"]
NOW = FIXTURE["NOW"]
SYMBOL = "synthetic-fx"


def provision(root, data, scenario=ExecutionScenarioType.NOMINAL, *, single_account=False):
    root.mkdir()
    registry = StrategyRegistry(root / "registry.sqlite", frozenset({"reviewer"}))
    kits = []
    bindings = []
    settings = []
    for alias, take, stage, threshold, initial in (
        ("gain", "1", AccountLifecycleStage.EVALUATION_ACTIVE, "400", "12000"),
        ("loss", "3", AccountLifecycleStage.CHALLENGE_PURCHASED, "15", "8000"),
    ):
        if (
            scenario == ExecutionScenarioType.LOST_ACKNOWLEDGEMENT or single_account
        ) and alias == "loss":
            continue
        kit = FIXTURE["prepare"](account=alias, initial_balance=initial)
        if scenario == ExecutionScenarioType.PARTIAL_FILLS:
            req = kit.request
            instrument = req.sizing.instrument.model_copy(
                update={
                    "quantity_step": Decimal("0.5"),
                    "minimum_quantity": Decimal("0.5"),
                }
            )
            kit = replace(
                kit,
                request=req.model_copy(
                    update={
                        "risk_ceiling": Decimal(11),
                        "sizing": req.sizing.model_copy(
                            update={
                                "instrument": instrument,
                                "round_trip_fee_per_lot": Decimal(1),
                            }
                        ),
                        "approval": req.approval.model_copy(
                            update={"instrument_digest": record_digest(instrument)}
                        ),
                    }
                ),
            )
        rule = kit.request.rule.model_copy(
            update={
                "overall": kit.request.rule.overall.model_copy(
                    update={"threshold": Decimal(threshold)}
                )
            }
        )
        strategy = next(
            feature_combinations(
                name=f"replay-{alias}",
                instrument=SYMBOL,
                timeframe="M1",
                specifications=(FeatureSpec("sma", period=3),),
                thresholds=(Decimal("99.99"),),
                quantity=Decimal(1),
                stop_distance=Decimal(1),
                take_distance=Decimal(take),
            )
        )
        identity = StrategyIdentity(
            schema_version=1,
            strategy_id=strategy.identity,
            revision=str(strategy.version),
            artifact_digest=strategy.configuration_digest,
        )
        req = kit.request
        binding = FirmAccountBinding(
            account_alias=alias,
            account=req.session.account,
            challenge_config=ChallengeConfig(
                challenge_type=ChallengeType.ONE_STEP,
                account_size=Decimal(initial),
                currency="USD",
                phases=(rule,),
                fee_schedule=FeeSchedule(challenge_fee=Decimal(0)),
                profit_target_pct=Decimal("0.08"),
                min_trading_days=1,
                min_profitable_days=1,
            ),
            firm_rule=rule,
            lifecycle_stage=stage,
            opened_at=req.binding.opened_at,
            challenge_purchased_at=req.binding.opened_at,
        )
        firm = binding.to_firm_binding()
        req = req.model_copy(
            update={
                "rule": rule,
                "binding": firm,
                "observations": (),
                "signal": req.signal.model_copy(update={"strategy": identity}),
                "approval": req.approval.model_copy(
                    update={"strategy": identity, "rule_digest": firm.rule_digest}
                ),
            }
        )
        kits.append(replace(kit, request=req))
        bindings.append(binding)
        settings.append(
            StrategyBinding(
                schema_version=1,
                alias=alias,
                name=f"replay-{alias}",
                instrument=SYMBOL,
                timeframe="M1",
                feature="sma",
                period=3,
                threshold=Decimal("99.99"),
                stop_distance=Decimal(1),
                take_distance=Decimal(take),
                quantity=Decimal(1),
                configuration=strategy.configuration_digest,
            )
        )
        registry.propose(strategy, "proposer")
        registry.approve(
            strategy, reviewer="reviewer", evidence="a" * 64, deployment="active", accounts=(alias,)
        )

    ledger, _, ready = GUARD["use"](root / "risk.sqlite", *kits)
    evidence = {}
    for binding, account in zip(bindings, ready, strict=True):
        alias = binding.account_alias
        policy = GUARD["configuration"](ledger, account)
        template = PolicyAdmission(
            schema_version=1,
            request=account.request,
            enrollment=record_digest(account.enrollment),
            policy=account.checkpoint.policy_digest,
            checkpoint=record_digest(account.checkpoint),
            registry="0" * 64,
            reconciliation="0" * 64,
            frame=record_digest(account.frame),
            profiles=tuple(map(record_digest, account.profiles)),
            desired_quantity=Decimal(1),
            group="fixture-idea",
        )
        evidence[alias] = AccountEvidence(
            schema_version=1,
            enrollment=account.enrollment,
            policy=policy,
            admission=template,
            frame=account.frame,
            margin_per_lot=Decimal(5),
        )
    authority = root / "authority.json"
    authority.write_text(
        ReplayAuthoritySettings(
            schema_version=1,
            evidence=evidence,
            proposer=GUARD["OWNER"],
            reviewer="fixture-reviewer",
            runtime=OfflineSettings(
                schema_version=1,
                trust=ledger.trust,
                accounts={binding.account_alias: binding.account for binding in bindings},
                bindings=tuple(settings),
                reviewers=frozenset({"reviewer"}),
                at=NOW,
            ),
        ).model_dump_json(),
        encoding="utf-8",
    )
    path = root / "config.json"
    path.write_text(
        SimulatorConfig(
            simulator_id="causal-e2e",
            name="Canonical A24 replay",
            start_date=NOW.date(),
            end_date=NOW.date() + timedelta(days=1),
            instruments=(SYMBOL,),
            accounts=tuple(bindings),
            data_root=data,
            output_root=root,
            authority_settings=authority,
            replay_batch_size=30,
            execution_scenario=scenario,
        ).model_dump_json(),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def dataset(tmp_path, monkeypatch):
    root = tmp_path / "data"
    writer = pq.write_table

    def small_groups(*args, **kwargs):
        return writer(*args, row_group_size=2, **kwargs)

    monkeypatch.setattr(pq, "write_table", small_groups)
    quotes = [
        (-180, "99.90"),
        (-179, "100"),
        (-120, "100"),
        (-119, "100"),
        (-60, "100"),
        (-59, "100"),
        (0, "100"),
        (10, "101"),
        (20, "98"),
        (61, "99"),
    ]
    rows = tuple(
        Tick(
            "synthetic",
            SYMBOL,
            SYMBOL,
            f"quote-{i}",
            i,
            at,
            at,
            "event_time_proxy",
            Decimal("99") if offset == 0 else Decimal(price),
            max(Decimal(price), Decimal("100")) if offset == 20 else Decimal(price),
        )
        for i, (offset, price) in enumerate(quotes)
        for at in (NOW + timedelta(seconds=offset),)
    )
    store = DatasetStore(root)
    part = Partition("synthetic", SYMBOL, SYMBOL, NOW.date())
    manifest = store.publish(part, rows, source_digests=("a" * 64,), expected_parent=None)
    _, parquet = store._read(part, manifest.version)
    with pq.ParquetFile(parquet) as reader:
        assert reader.num_row_groups == 5
    return root


def subprocess_replay(config, *flags, check=True):
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "trishul.simulator.cli",
            "run",
            "--config",
            str(config),
            *flags,
        ],
        cwd=config.parent,
        text=True,
        capture_output=True,
        timeout=45,
        check=False,
    )
    if check:
        assert result.returncode == 0, result.stdout + result.stderr
        return json.loads(result.stdout)
    return result


def state(report):
    path = Path(report["checkpoint"])
    checkpoint = CheckpointManager(path.parent).load_checkpoint(path)
    assert checkpoint.simulator_state is not None
    return checkpoint, ReplayState.model_validate_json(checkpoint.simulator_state)


def test_reconciled_pnl_drawdown_lifecycle_and_process_restart(dataset, tmp_path):
    uninterrupted = subprocess_replay(provision(tmp_path / "whole", dataset))
    config = provision(tmp_path / "restart", dataset)
    before = subprocess_replay(config, "--max-events", "8")
    checkpoint, before_state = state(before)
    assert checkpoint.event_sequence == 8
    assert (
        checkpoint.guardian_ledger_digest
        == checkpoint.risk_ledger_digest
        == checkpoint.shiva_broker_state
    )
    assert (
        checkpoint.risk_ledger_digest
        and checkpoint.feature_cache_state
        and checkpoint.registry_digest
    )
    assert before["open_positions"] == {"loss": "1"}
    assert before["account_stages"]["gain"] == "challenge_passed"
    assert [event.amount for event in before_state.accounting] == [Decimal(10)]
    assert before_state.bars[SYMBOL].sequence == 3
    assert len(before_state.bars[SYMBOL].pending) == 2
    result = subprocess_replay(config, "--resume", before["checkpoint"])
    end, end_state = state(result)
    _, uninterrupted_state = state(uninterrupted)
    assert result["trading"] == uninterrupted["trading"]
    assert result["trading"]["total_trades"] == 2
    assert result["trading"]["winning_trades"] == result["trading"]["losing_trades"] == 1
    assert Decimal(result["trading"]["largest_win"]) == Decimal(10)
    assert Decimal(result["trading"]["largest_loss"]) == Decimal(-20)
    assert Decimal(result["trading"]["net_pnl"]) == Decimal(-10)
    assert result["open_positions"] == {}
    assert result["prop_firm"] == uninterrupted["prop_firm"]
    assert result["business"] == uninterrupted["business"]
    assert Decimal(result["business"]["realized_trading_profits"]) == Decimal(-10)
    with sqlite3.connect(config.parent / "risk.sqlite") as risk:
        assert risk.execute(
            "SELECT kind, price FROM a24_protective_exits WHERE resolution IS NOT NULL ORDER BY price"
        ).fetchall() == [
            ("take_profit_execution", "101.000000000000000000"),
            ("stop_loss_execution", "98.000000000000000000"),
        ]
    with sqlite3.connect(config.parent / "features.sqlite") as features:
        (first_payload,) = features.execute(
            "SELECT payload FROM feature_events WHERE sequence=1"
        ).fetchone()
    first_bar = json.loads(first_payload)
    assert Decimal(first_bar["open"]) == Decimal("99.90")
    assert Decimal(first_bar["high"]) == Decimal(100)
    assert Decimal(first_bar["low"]) == Decimal("99.90")
    assert Decimal(first_bar["close"]) == Decimal(100)
    assert Decimal(first_bar["volume"]) == Decimal(2)
    assert {key: Decimal(value) for key, value in result["balances"].items()} == {
        "gain": Decimal(12010),
        "loss": Decimal(7980),
    }
    assert {key: Decimal(value) for key, value in result["account_drawdown"].items()} == {
        "gain": Decimal(0),
        "loss": Decimal(20),
    }
    assert result["account_stages"] == {"gain": "challenge_passed", "loss": "challenge_failed"}
    assert end.event_sequence == 10
    assert end_state.bars[SYMBOL].sequence == 4
    assert end_state.accounting == uninterrupted_state.accounting
    assert end_state.equity_curve == uninterrupted_state.equity_curve
    assert end_state.lifecycles == uninterrupted_state.lifecycles
    assert [event.amount for event in end_state.accounting] == [Decimal(10), Decimal(-20)]
    assert len({event.related_trade_id for event in end_state.accounting}) == 2
    assert [item["transition"] for item in end_state.lifecycles["gain"]["history"]] == [
        "start_verification",
        "pass_challenge",
    ]
    assert [item["transition"] for item in end_state.lifecycles["loss"]["history"]] == [
        "start_evaluation",
        "fail_challenge",
    ]


def test_no_success_on_empty_simulation(tmp_path):
    config = provision(tmp_path / "empty", tmp_path / "absent")
    result = subprocess_replay(config, check=False)
    assert result.returncode != 0
    assert "zero market events" in result.stderr


def test_resume_rejects_stale_authoritative_store(dataset, tmp_path):
    config = provision(tmp_path / "stale", dataset)
    before = subprocess_replay(config, "--max-events", "8")
    subprocess_replay(config, "--resume", before["checkpoint"])
    result = subprocess_replay(config, "--resume", before["checkpoint"], check=False)
    assert result.returncode != 0
    assert "checkpoint authority evidence does not match" in result.stderr


def test_partial_fill_receipts_book_one_exit_per_account(dataset, tmp_path):
    config = provision(tmp_path / "partial", dataset, ExecutionScenarioType.PARTIAL_FILLS)
    before = subprocess_replay(config, "--max-events", "8")
    assert before["open_positions"] == {"loss": "1.0"}
    result = subprocess_replay(config, "--resume", before["checkpoint"])
    _, restored = state(result)
    assert result["trading"]["total_trades"] == 2
    assert [(e.flow_type, e.amount) for e in restored.accounting] == [
        (CashFlowType.TRADING_PNL, Decimal(10)),
        (CashFlowType.COMMISSION, Decimal(-1)),
        (CashFlowType.TRADING_PNL, Decimal(-20)),
        (CashFlowType.COMMISSION, Decimal(-1)),
    ]
    assert Decimal(result["trading"]["net_pnl"]) == Decimal(-12)
    assert Decimal(result["business"]["commissions_paid"]) == Decimal(2)
    with sqlite3.connect(config.parent / "risk.sqlite") as risk:
        reports = [
            json.loads(payload)
            for (payload,) in risk.execute(
                "SELECT payload FROM shiva_bracket_events ORDER BY account, sequence"
            )
        ]
    fills = [r for r in reports if r["status"] in ("partial_fill", "filled")]
    assert [
        (r["status"], Decimal(r["fill_quantity"]), Decimal(r["cumulative_quantity"])) for r in fills
    ] == [
        ("partial_fill", Decimal("0.5"), Decimal("0.5")),
        ("filled", Decimal("0.5"), Decimal(1)),
    ] * 2


def test_experimental_disposable_runtime_settles_protected_trade(dataset, tmp_path):
    from trishul.simulator.orchestrator import SimulatorOrchestrator

    path = provision(tmp_path / "experimental", dataset, ExecutionScenarioType.LOST_ACKNOWLEDGEMENT)
    config = SimulatorConfig.model_validate_json(path.read_bytes())
    result = SimulatorOrchestrator(
        config, experimental_settlement=True, experimental_exit_slippage=Decimal("0.1")
    ).run()
    assert result.success, result.error
    assert result.report.trading.total_trades == 1
    assert result.report.trading.net_pnl == Decimal(9)
    with sqlite3.connect(path.parent / "risk.sqlite") as connection:
        fill_payload = connection.execute(
            "SELECT payload FROM fixture_guardian_close_fills"
        ).fetchone()[0]
        from trishul.contracts.types import decode_contract
        from trishul.risk_authority.guardian_adapter import FixtureCloseFill

        fill = decode_contract(FixtureCloseFill, fill_payload)
        assert fill.price == Decimal("100.9")
        assert connection.execute("SELECT committed FROM reservations").fetchone()[0] == "0"


def test_experimental_runtime_charges_commission_and_partial_entry_fills(dataset, tmp_path):
    from trishul.simulator.orchestrator import SimulatorOrchestrator

    path = provision(
        tmp_path / "experimental-fees",
        dataset,
        ExecutionScenarioType.PARTIAL_FILLS,
        single_account=True,
    )
    config = SimulatorConfig.model_validate_json(path.read_bytes())
    result = SimulatorOrchestrator(
        config, experimental_settlement=True, experimental_exit_slippage=Decimal("0.1")
    ).run()
    assert result.success, result.error
    assert result.report.trading.total_trades == 1
    assert result.report.trading.net_pnl == Decimal(8)
    with sqlite3.connect(path.parent / "risk.sqlite") as connection:
        assert connection.execute("SELECT committed FROM reservations").fetchone()[0] == "0"


@pytest.mark.parametrize("restart", [False, True, "settlement", "equity", "clearance", "guardian"])
def test_experimental_runtime_three_reconciled_trades(tmp_path, monkeypatch, restart):
    from trishul.risk_authority.integration_store import get
    from trishul.simulator.orchestrator import SimulatorOrchestrator

    end = NOW + timedelta(minutes=5)
    raw_fixture = FIXTURE["fixture"]
    monkeypatch.setitem(raw_fixture.__globals__, "END", end)
    monkeypatch.setitem(FIXTURE["install"].__globals__, "END", end)
    claim = FIXTURE["install"].__globals__["new_claim"]
    monkeypatch.setattr(claim, "__defaults__", ("worker", end))
    root = tmp_path / "three-data"
    quotes = [
        (-180, "99.9"),
        (-179, "100"),
        (-120, "100"),
        (-119, "100"),
        (-60, "100"),
        (-59, "100"),
        (0, "100"),
        (10, "101"),
        (59, "100.2"),
        (60, "100.2"),
        (70, "101.2"),
        (119, "100.4"),
        (120, "100.4"),
        (130, "101.4"),
    ]
    rows = tuple(
        Tick(
            "synthetic",
            SYMBOL,
            SYMBOL,
            f"three-{i}",
            i,
            at,
            at,
            "event_time_proxy",
            Decimal(price),
            Decimal(price),
        )
        for i, (offset, price) in enumerate(quotes)
        for at in (NOW + timedelta(seconds=offset),)
    )
    store = DatasetStore(root)
    partition = Partition("synthetic", SYMBOL, SYMBOL, NOW.date())
    store.publish(partition, rows, source_digests=("a" * 64,), expected_parent=None)
    path = provision(
        tmp_path / "three-runtime",
        root,
        ExecutionScenarioType.PARTIAL_FILLS,
        single_account=True,
    )
    config = SimulatorConfig.model_validate_json(path.read_bytes())
    binding = config.accounts[0]
    config = config.model_copy(
        update={
            "accounts": (
                binding.model_copy(
                    update={
                        "challenge_config": binding.challenge_config.model_copy(
                            update={"profit_target_pct": Decimal(1)}
                        ),
                    }
                ),
            ),
        }
    )
    settings = ReplayAuthoritySettings.model_validate_json(config.authority_settings.read_bytes())
    account = settings.evidence["gain"]
    ledger = GuardianLedger(
        path.parent / "risk.sqlite", FIXTURE["TestClock"](), settings.runtime.trust
    )
    with ledger._connect() as db:
        profile = get(db, account.admission.profiles[0], StrategyProfile)
    assert profile is not None
    alternatives = []
    for index, price in enumerate((Decimal("100.2"), Decimal("100.4")), start=1):
        at = NOW + timedelta(minutes=index)
        sizing = account.admission.request.sizing.model_copy(
            update={
                "entry": price,
                "stop": price - 1,
                "observed_at": at,
            }
        )
        exact = profile.model_copy(update={"config_digest": record_digest(sizing)})
        approval = FIXTURE["signed"](exact, record_digest(exact.scope), f"three-profile-{index}")
        assert ledger.register_strategy(exact, approval, GUARD["OWNER"]).status == "committed"
        alternatives.append(
            account.admission.model_copy(
                update={
                    "request": account.admission.request.model_copy(update={"sizing": sizing}),
                    "profiles": (record_digest(exact),),
                }
            )
        )
    updated = settings.model_copy(
        update={
            "evidence": {
                "gain": account.model_copy(update={"additional_admissions": tuple(alternatives)})
            },
        }
    )
    config.authority_settings.write_text(updated.model_dump_json(), encoding="utf-8")
    runtime = SimulatorOrchestrator(
        config, experimental_settlement=True, experimental_exit_slippage=Decimal("0.1")
    )
    interrupted = isinstance(restart, str)
    result = runtime.run(max_events=7 if interrupted else 8 if restart else None)
    assert result.success, result.error
    if restart:
        assert result.report.trading.total_trades == (0 if interrupted else 1)
        saved = result.checkpoints[-1]
        replay_state = ReplayState.model_validate_json(saved.simulator_state)
        assert list(replay_state.experimental_trade_slippage.values()) == (
            [] if interrupted else [Decimal(1)]
        )
        checkpoint_file = tmp_path / "experimental-checkpoint.json"
        checkpoint_file.write_text(saved.model_dump_json(), encoding="utf-8")
        path.write_text(config.model_dump_json(), encoding="utf-8")
        script = """
import json, sys
from decimal import Decimal
from pathlib import Path
from trishul.simulator.contracts import SimulatorCheckpoint, SimulatorConfig
from trishul.simulator.orchestrator import ReplayState, SimulatorOrchestrator
config = SimulatorConfig.model_validate_json(Path(sys.argv[1]).read_bytes())
checkpoint = SimulatorCheckpoint.model_validate_json(Path(sys.argv[2]).read_bytes())
runtime = SimulatorOrchestrator(config, experimental_settlement=True, experimental_exit_slippage=Decimal(sys.argv[3]))
result = runtime.run(checkpoint=checkpoint)
assert result.success, result.error
state = ReplayState.model_validate_json(result.checkpoints[-1].simulator_state)
print(json.dumps({'report': result.report.model_dump(mode='json'), 'trades': [[str(t[k]) for k in ('pnl', 'commission', 'slippage')] for t in runtime._reporter.metrics.trades], 'accounting': [[e.flow_type.value, str(e.amount), e.related_trade_id] for e in state.accounting]}))
"""
        args = [sys.executable, "-I", "-c", script, str(path), str(checkpoint_file)]
        if interrupted:
            crash_script = """
import os, sys
from decimal import Decimal
from pathlib import Path
from trishul.risk_authority.guardian import GuardianLedger
from trishul.simulator.contracts import SimulatorCheckpoint, SimulatorConfig
import trishul.simulator.experimental_settlement as settlement
import trishul.simulator.orchestrator as orchestrator

stage = sys.argv[3]
def crash_after(fn):
    def wrapped(*args, **kwargs):
        result = fn(*args, **kwargs)
        if result.status == 'committed':
            os._exit(73)
        return result
    return wrapped
if stage == 'settlement':
    orchestrator.settle = crash_after(orchestrator.settle)
elif stage == 'equity':
    settlement.publish_equity = crash_after(settlement.publish_equity)
elif stage == 'clearance':
    settlement.prepare_clearance = crash_after(settlement.prepare_clearance)
elif stage == 'guardian':
    GuardianLedger.control_guardian = crash_after(GuardianLedger.control_guardian)
else:
    raise ValueError('unknown crash boundary')
config = SimulatorConfig.model_validate_json(Path(sys.argv[1]).read_bytes())
checkpoint = SimulatorCheckpoint.model_validate_json(Path(sys.argv[2]).read_bytes())
runtime = orchestrator.SimulatorOrchestrator(config, experimental_settlement=True, experimental_exit_slippage=Decimal('0.1'))
result = runtime.run(checkpoint=checkpoint)
raise RuntimeError(f'expected interruption: {result.error}')
"""
            crash = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-c",
                    crash_script,
                    str(path),
                    str(checkpoint_file),
                    restart,
                ],
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )
            assert crash.returncode == 73, crash.stderr
            with sqlite3.connect(path.parent / "risk.sqlite") as connection:
                assert connection.execute(
                    "SELECT count(*) FROM fixture_settlement_events"
                ).fetchone() == (1,)
            durable_before = sqlite_digest(path.parent / "risk.sqlite")
            rejected = subprocess.run(
                [*args, "0.1"], capture_output=True, text=True, timeout=45, check=False
            )
            assert rejected.returncode != 0
            assert "checkpoint authority evidence does not match" in rejected.stderr
            with sqlite3.connect(path.parent / "risk.sqlite") as connection:
                assert connection.execute(
                    "SELECT count(*) FROM fixture_settlement_events"
                ).fetchone() == (1,)
            assert sqlite_digest(path.parent / "risk.sqlite") == durable_before
            return
        changed = subprocess.run(
            [*args, "0.2"], capture_output=True, text=True, timeout=45, check=False
        )
        assert changed.returncode != 0
        assert "slippage evidence does not match" in changed.stderr
        child = subprocess.run(
            [*args, "0.1"],
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
        assert child.returncode == 0, child.stderr
        payload = json.loads(child.stdout)
        assert [[Decimal(value) for value in row] for row in payload["trades"]] == [
            [Decimal(8), Decimal(1), Decimal(1)]
        ] * 3
        assert payload["report"]["trading"]["total_trades"] == 3
        assert Decimal(payload["report"]["trading"]["net_pnl"]) == Decimal(24)
        assert Decimal(payload["report"]["trading"]["total_slippage"]) == Decimal(3)
        assert Decimal(payload["report"]["balances"]["gain"]) == Decimal(12024)
        accounting = payload["accounting"]
        stale = subprocess.run(
            [*args, "0.1"], capture_output=True, text=True, timeout=45, check=False
        )
        assert stale.returncode != 0
        assert "checkpoint authority evidence does not match" in stale.stderr
    else:
        assert result.report.trading.total_trades == 3, (
            result.report.open_positions,
            result.report.account_stages,
            result.report.warnings,
        )
        assert result.report.trading.net_pnl == Decimal(24)
        assert result.report.trading.total_slippage == Decimal(3)
        assert result.report.balances["gain"] == Decimal(12024)
        assert [trade["slippage"] for trade in runtime._reporter.metrics.trades] == [Decimal(1)] * 3
        assert [
            [trade[key] for key in ("pnl", "commission", "slippage")]
            for trade in runtime._reporter.metrics.trades
        ] == [[Decimal(8), Decimal(1), Decimal(1)]] * 3
        final_state = ReplayState.model_validate_json(result.checkpoints[-1].simulator_state)
        accounting = [
            [event.flow_type.value, str(event.amount), event.related_trade_id]
            for event in final_state.accounting
        ]
    assert [(event[0], Decimal(event[1])) for event in accounting] == [
        ("trading_pnl", Decimal(9)),
        ("commission", Decimal(-1)),
    ] * 3
    assert len({event[2] for event in accounting}) == 3
    with sqlite3.connect(path.parent / "risk.sqlite") as connection:
        assert (
            connection.execute("SELECT count(*) FROM fixture_settlement_events").fetchone()[0] == 3
        )
        assert (
            connection.execute("SELECT count(*) FROM fixture_settlement_publications").fetchone()[0]
            == 3
        )
        assert all(
            Decimal(row[0]) == 0 for row in connection.execute("SELECT committed FROM reservations")
        )


def test_lost_ack_reconciles_original_protected_effect(dataset, tmp_path):
    config = provision(tmp_path / "lost", dataset, ExecutionScenarioType.LOST_ACKNOWLEDGEMENT)
    result = subprocess_replay(config)
    assert result["trading"]["total_trades"] == 1
    assert Decimal(result["trading"]["net_pnl"]) == Decimal(10)
    with sqlite3.connect(config.parent / "risk.sqlite") as risk:
        assert risk.execute("SELECT count(*) FROM shiva_brackets").fetchone() == (1,)
        reports = [
            json.loads(payload)["status"]
            for (payload,) in risk.execute(
                "SELECT payload FROM shiva_bracket_events ORDER BY sequence"
            )
        ]
    assert reports == ["accepted", "filled"]


def test_sizing_selection_requires_account_scoped_exact_quote(dataset, tmp_path):
    config_path = provision(tmp_path / "selection", dataset)
    config = SimulatorConfig.model_validate_json(config_path.read_bytes())
    settings = ReplayAuthoritySettings.model_validate_json(config.authority_settings.read_bytes())
    ledger = GuardianLedger(
        config.output_root / "risk.sqlite", FIXTURE["TestClock"](), settings.runtime.trust
    )
    authority = ReplayAuthority(ledger, settings, "gain")
    template = authority.source.admission
    quote = Tick(
        "synthetic",
        SYMBOL,
        SYMBOL,
        "selection",
        0,
        NOW,
        NOW,
        "event_time_proxy",
        Decimal("100"),
        Decimal("100"),
    )
    assert authority.select_admission(quote, NOW, Decimal(100), Decimal(99), "buy") == template
    assert authority.select_admission(quote, NOW, Decimal(101), Decimal(99), "buy") is None
    assert (
        authority.select_admission(
            quote, NOW + timedelta(seconds=1), Decimal(100), Decimal(99), "buy"
        )
        is None
    )
    assert authority.select_admission(quote, NOW, Decimal(100), Decimal(98), "buy") is None
    sizing = template.request.sizing.model_copy(update={"stop": Decimal("99.5")})
    with ledger._connect() as connection:
        existing = get(connection, template.profiles[0], StrategyProfile)
    assert existing is not None
    profile = existing.model_copy(update={"config_digest": record_digest(sizing)})
    approval = FIXTURE["signed"](profile, record_digest(profile.scope), "historical-quote-profile")
    prepared = provision_reviewed_quote(
        ledger, template, sizing, profile, approval, GUARD["OWNER"], quote, NOW
    )
    assert prepared.request.sizing == sizing
    assert prepared.profiles == (record_digest(profile),)
    with ledger._connect() as connection:
        assert get(connection, prepared.profiles[0], StrategyProfile) == profile
    with pytest.raises(ValueError, match="account and quote"):
        provision_reviewed_quote(
            ledger,
            template,
            sizing.model_copy(update={"entry": Decimal(101)}),
            profile,
            approval,
            GUARD["OWNER"],
            quote,
            NOW,
        )
    with pytest.raises(ValueError, match="account and quote"):
        provision_reviewed_quote(
            ledger,
            template,
            sizing,
            profile,
            approval,
            GUARD["OWNER"],
            quote,
            NOW + timedelta(seconds=1),
        )
    with pytest.raises(ValueError, match="account and quote"):
        provision_reviewed_quote(
            ledger,
            settings.evidence["loss"].admission,
            sizing,
            profile,
            approval,
            GUARD["OWNER"],
            quote,
            NOW,
        )
    expired_sizing = template.request.sizing.model_copy(update={"expires_at": NOW})
    expired = template.model_copy(
        update={"request": template.request.model_copy(update={"sizing": expired_sizing})}
    )
    expired_settings = settings.model_copy(
        update={
            "evidence": dict(settings.evidence)
            | {"gain": authority.source.model_copy(update={"admission": expired})}
        }
    )
    expired_authority = ReplayAuthority(ledger, expired_settings, "gain")
    assert expired_authority.select_admission(quote, NOW, Decimal(100), Decimal(99), "buy") is None
    with pytest.raises(ValueError):
        type(template.request.sizing).model_validate_json('{"schema_version":1}')
    later = NOW + timedelta(seconds=10)
    alternate_sizing = template.request.sizing.model_copy(update={"observed_at": later})
    with ledger._connect() as connection:
        original_profile = get(connection, template.profiles[0], StrategyProfile)
    assert original_profile is not None
    revised_profile = original_profile.model_copy(
        update={"config_digest": record_digest(alternate_sizing)}
    )
    review = FIXTURE["signed"](
        revised_profile, record_digest(authority.source.enrollment.scope), "alternate-profile"
    )
    assert ledger.register_strategy(revised_profile, review, GUARD["OWNER"]).status == "committed"
    alternate = template.model_copy(
        update={
            "request": template.request.model_copy(update={"sizing": alternate_sizing}),
            "profiles": (record_digest(revised_profile),),
        }
    )
    alternate_settings = settings.model_copy(
        update={
            "evidence": dict(settings.evidence)
            | {"gain": authority.source.model_copy(update={"additional_admissions": (alternate,)})}
        }
    )
    alternate_authority = ReplayAuthority(ledger, alternate_settings, "gain")
    later_quote = replace(quote, event_at=later, available_at=later)
    assert (
        alternate_authority.select_admission(later_quote, later, Decimal(100), Decimal(99), "buy")
        == alternate
    )
    other = settings.evidence["loss"].admission
    wrong = settings.model_copy(
        update={
            "evidence": dict(settings.evidence)
            | {"gain": authority.source.model_copy(update={"additional_admissions": (other,)})}
        }
    )
    with pytest.raises(ValueError, match="account scope"):
        ReplayAuthority(ledger, wrong, "gain")

    duplicate = settings.model_copy(
        update={
            "evidence": dict(settings.evidence)
            | {"gain": authority.source.model_copy(update={"additional_admissions": (template,)})}
        }
    )
    with pytest.raises(ValueError, match="ambiguous sizing evidence"):
        ReplayAuthority(ledger, duplicate, "gain").select_admission(
            quote, NOW, Decimal(100), Decimal(99), "buy"
        )
    for count in (256, 257):
        bounded = settings.model_copy(
            update={
                "evidence": dict(settings.evidence)
                | {
                    "gain": authority.source.model_copy(
                        update={"additional_admissions": (alternate,) * count}
                    )
                }
            }
        )
        if count == 256:
            ReplayAuthority(ledger, bounded, "gain")
        else:
            with pytest.raises(ValueError, match="capacity exceeded"):
                ReplayAuthority(ledger, bounded, "gain")


def test_selected_alternate_reaches_protected_execution(dataset, tmp_path):
    config_path = provision(tmp_path / "alternate", dataset)
    config = SimulatorConfig.model_validate_json(config_path.read_bytes())
    settings_path = config.authority_settings
    settings = ReplayAuthoritySettings.model_validate_json(settings_path.read_bytes())
    evidence = {}
    for alias, account in settings.evidence.items():
        original = account.admission
        earlier = original.request.sizing.model_copy(
            update={"observed_at": NOW - timedelta(seconds=1)}
        )
        primary = original.model_copy(
            update={"request": original.request.model_copy(update={"sizing": earlier})}
        )
        evidence[alias] = account.model_copy(
            update={"admission": primary, "additional_admissions": (original,)}
        )
    settings_path.write_text(
        settings.model_copy(update={"evidence": evidence}).model_dump_json(), encoding="utf-8"
    )
    report = subprocess_replay(config_path)
    assert report["trading"]["total_trades"] == 2
    assert Decimal(report["trading"]["net_pnl"]) == Decimal(-10)
    with sqlite3.connect(config.output_root / "risk.sqlite") as connection:
        assert connection.execute("SELECT count(*) FROM a24_authorization_evidence").fetchone() == (
            2,
        )
        assert connection.execute(
            "SELECT count(*) FROM a24_protective_exits WHERE resolution IS NOT NULL"
        ).fetchone() == (2,)


def test_changed_admission_settings_reject_checkpoint(dataset, tmp_path):
    config_path = provision(tmp_path / "changed-settings", dataset)
    config = SimulatorConfig.model_validate_json(config_path.read_bytes())
    settings_path = config.authority_settings
    settings = ReplayAuthoritySettings.model_validate_json(settings_path.read_bytes())
    legacy = settings.model_dump(mode="json")
    for evidence in legacy["evidence"].values():
        del evidence["additional_admissions"]
    expected = hashlib.sha256(
        json.dumps(legacy, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    ).hexdigest()
    assert settings.checkpoint_digest() == expected
    before = subprocess_replay(config_path, "--max-events", "8")
    account = settings.evidence["gain"]
    changed = account.model_copy(update={"additional_admissions": (account.admission,)})
    updated = settings.model_copy(update={"evidence": dict(settings.evidence) | {"gain": changed}})
    assert updated.checkpoint_digest() != expected
    settings_path.write_text(updated.model_dump_json(), encoding="utf-8")
    result = subprocess_replay(config_path, "--resume", before["checkpoint"], check=False)
    assert result.returncode != 0
    assert "checkpoint authority evidence does not match" in result.stderr
