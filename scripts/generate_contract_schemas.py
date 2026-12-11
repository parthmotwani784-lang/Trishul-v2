"""Generate or check the installed Phase 2 version-1 JSON Schema and examples."""

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path
from time import perf_counter_ns
from typing import Any

from pydantic.json_schema import models_json_schema

from trishul.contracts import (
    AccountIdentity,
    AccountSnapshot,
    EventEnvelope,
    ExecutionReport,
    GuardianState,
    InstrumentSpec,
    MarketEvent,
    OrderIntent,
    Prediction,
    ReservationCommit,
    RiskDecision,
    RiskReservation,
    SessionIdentity,
    StrategyIdentity,
    TradeSignal,
    canonical_bytes,
    decode_contract,
)

ROOT = Path(__file__).resolve().parents[1]
MODELS = (
    AccountIdentity,
    InstrumentSpec,
    MarketEvent,
    StrategyIdentity,
    TradeSignal,
    Prediction,
    RiskDecision,
    RiskReservation,
    AccountSnapshot,
    OrderIntent,
    ExecutionReport,
    GuardianState,
    EventEnvelope,
    SessionIdentity,
    ReservationCommit,
)

START = "2026-01-01T12:00:00Z"
OBSERVED = "2026-01-01T12:00:01Z"
CREATED = "2026-01-01T12:00:02Z"
RECEIVED = "2026-01-01T12:00:03Z"
EXPIRY = "2026-01-01T12:01:00Z"
ACCOUNT_SCOPE = "offline"
INSTRUMENT = "fixture-gold"


def record(**fields: Any) -> dict[str, Any]:
    return {"schema_version": 1, **fields}


def synthetic_fixtures() -> dict[str, dict[str, Any]]:
    account = record(
        environment=ACCOUNT_SCOPE,
        broker_id="fixture-broker",
        server_id="fixture-server",
        account_id="fixture-account",
    )
    session = record(account=account, session_id="fixture-session", fencing_token=3)
    instrument = record(
        instrument_id=INSTRUMENT,
        canonical_symbol="XAUUSD",
        valuation_account=account,
        observed_at=START,
        expires_at=EXPIRY,
        quote_currency="USD",
        tick_size="0.01",
        point_size="0.001",
        tick_value="1.2500",
        tick_value_currency="USD",
        quantity_step="0.001",
        minimum_quantity="0.002",
        display_pip="0.10",
    )
    strategy = record(
        strategy_id="fixture-strategy",
        revision="fixture-revision",
        artifact_digest="a" * 64,
    )
    signal = record(
        kind="trade_signal",
        signal_id="fixture-signal",
        environment=ACCOUNT_SCOPE,
        strategy=strategy,
        instrument_id=INSTRUMENT,
        side="buy",
        observed_at=START,
        expires_at=EXPIRY,
    )
    snapshot = record(
        kind="account_snapshot",
        snapshot_id="fixture-snapshot",
        account=account,
        session=session,
        observed_at=START,
        expires_at=EXPIRY,
        currency="USD",
        balance="100.00",
        equity="100.000001",
        available_margin="75.00",
    )
    decision = record(
        kind="risk_decision",
        decision_id="fixture-decision",
        account=account,
        session=session,
        signal=signal,
        snapshot=snapshot,
        instrument=instrument,
        rule_digest="b" * 64,
        decided_at=OBSERVED,
        expires_at=EXPIRY,
        outcome="approved",
        reason=None,
        approved_quantity="0.010",
    )
    reservation = record(
        kind="risk_reservation",
        reservation_id="fixture-reservation",
        decision_id="fixture-decision",
        session=session,
        portfolio_id="fixture-portfolio",
        portfolio_revision="fixture-p-rev",
        account_revision="fixture-a-rev",
        currency="USD",
        reserved_amount="2.5700",
        created_at=CREATED,
        expires_at=EXPIRY,
    )
    intent = record(
        kind="order_intent",
        intent_id="fixture-intent",
        session=session,
        strategy=strategy,
        rule_digest="b" * 64,
        signal_id="fixture-signal",
        instrument_id=INSTRUMENT,
        side="buy",
        quantity="0.010",
        order_type="limit",
        limit_price="2100.031",
        purpose="new_risk",
        risk_decision_id="fixture-decision",
        reservation_id="fixture-reservation",
        protective_authorization_id=None,
        created_at=CREATED,
        expires_at=EXPIRY,
    )
    envelope = record(
        environment=ACCOUNT_SCOPE,
        producer_id="fixture-producer",
        event_id="fixture-event",
        correlation_id="fixture-correlation",
        causation_id=None,
        event_at=CREATED,
        received_at=RECEIVED,
        processing_duration_ns=125,
        payload=intent,
    )
    return {
        "AccountIdentity": account,
        "InstrumentSpec": instrument,
        "MarketEvent": record(
            kind="market_event",
            market_event_id="fixture-market",
            environment=ACCOUNT_SCOPE,
            instrument_id=INSTRUMENT,
            event_at=START,
            received_at=OBSERVED,
            data=record(kind="quote", bid="2100.030", ask="2100.031"),
        ),
        "StrategyIdentity": strategy,
        "TradeSignal": signal,
        "Prediction": record(
            kind="prediction",
            prediction_id="fixture-prediction",
            environment=ACCOUNT_SCOPE,
            model_digest="c" * 64,
            feature_digest="d" * 64,
            instrument_id=INSTRUMENT,
            target_id="fixture-target",
            produced_at=START,
            horizon_end=EXPIRY,
            expires_at=EXPIRY,
            estimate=None,
            confidence=None,
        ),
        "RiskDecision": decision,
        "RiskReservation": reservation,
        "AccountSnapshot": snapshot,
        "OrderIntent": intent,
        "ExecutionReport": record(
            kind="execution_report",
            report_id="fixture-report",
            intent_id="fixture-intent",
            session=session,
            instrument_id=INSTRUMENT,
            side="buy",
            broker_order_id="fixture-order",
            broker_event_id="fixture-fill",
            status="partial_fill",
            requested_quantity="0.010",
            fill_quantity="0.002",
            fill_price="2100.031",
            cumulative_quantity="0.002",
            event_at=CREATED,
            received_at=RECEIVED,
        ),
        "GuardianState": record(
            kind="guardian_state",
            guardian_state_id="fixture-guardian",
            account=account,
            session=None,
            rule_digest=None,
            observed_at=START,
            expires_at=EXPIRY,
            state="unknown",
            kill_latched=None,
            reason="missing_evidence",
        ),
        "EventEnvelope": envelope,
        "SessionIdentity": session,
        "ReservationCommit": record(
            decision=decision,
            reservation=reservation,
            intent=intent,
            outbox=envelope,
        ),
    }


def encoded(document: object) -> bytes:
    return (json.dumps(document, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode()


def benchmark() -> None:
    fixture = ROOT / "tests/fixtures/contracts/v1/examples.json"
    examples = json.loads(fixture.read_bytes())
    workload = [(model, encoded(examples[model.__name__])) for model in MODELS]
    for _ in range(100):
        for model, document in workload:
            canonical_bytes(decode_contract(model, document))

    digest = hashlib.sha256()
    start = perf_counter_ns()
    for _ in range(1_000):
        for model, document in workload:
            digest.update(canonical_bytes(decode_contract(model, document)))
    elapsed = perf_counter_ns() - start
    print(
        json.dumps(
            {
                "contracts": 1_000 * len(workload),
                "elapsed_ns": elapsed,
                "sha256": digest.hexdigest(),
                "sqlite": sqlite3.sqlite_version,
            }
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--benchmark", action="store_true")
    args = parser.parse_args()
    if args.benchmark:
        benchmark()
        return

    refs, definitions = models_json_schema([(model, "validation") for model in MODELS])
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:trishul-v2:contracts:v1",
        "title": "TRISHUL V2 core contracts v1",
        "oneOf": [refs[(model, "validation")] for model in MODELS],
        **definitions,
    }
    fixtures = synthetic_fixtures()
    examples = {
        model.__name__: decode_contract(model, encoded(fixtures[model.__name__])).model_dump(
            mode="json"
        )
        for model in MODELS
    }
    for path, document in (
        (ROOT / "schemas/v1/contracts.schema.json", schema),
        (ROOT / "tests/fixtures/contracts/v1/examples.json", examples),
    ):
        content = encoded(document)
        if args.check:
            if path.read_bytes() != content:
                raise SystemExit(f"Generated artifact is stale: {path.relative_to(ROOT)}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    print(f"Checked schema definitions and round-tripped {len(examples)} synthetic examples")


if __name__ == "__main__":
    main()
