import json
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from trishul import contracts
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
    compare_event,
    decode_contract,
)
from trishul.contracts.types import Contract

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/contracts/v1/examples.json"
SCHEMA = Path(__file__).resolve().parents[2] / "schemas/v1/contracts.schema.json"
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


@pytest.fixture
def examples() -> dict[str, dict[str, Any]]:
    return json.loads(FIXTURES.read_bytes())


def wire[T: Contract](model: type[T], data: dict[str, Any]) -> T:
    return decode_contract(model, json.dumps(data))


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model.__name__)
def test_roundtrip_and_schema_registration(model: type[Contract], examples: dict[str, Any]) -> None:
    fixture = examples[model.__name__]
    copy = wire(model, fixture)
    assert copy.model_dump(mode="json") == fixture
    assert decode_contract(model, canonical_bytes(copy)) == copy
    doc = json.loads(SCHEMA.read_bytes())
    assert {"$ref": f"#/$defs/{model.__name__}"} in doc["oneOf"]
    fields = doc["$defs"][model.__name__]
    assert fields["additionalProperties"] is False
    assert fields["properties"]["schema_version"]["const"] == 1
    assert "schema_version" in fields["required"]


@pytest.mark.parametrize("version", [None, True, "1", 1.0, 2])
def test_schema_version_rejects_coercion(examples: dict[str, Any], version: object) -> None:
    payload = examples["EventEnvelope"]
    payload["schema_version"] = version
    with pytest.raises(ValidationError, match="Unsupported schema version"):
        wire(EventEnvelope, payload)


def test_missing_nested_version_and_extra_fields_are_rejected(examples: dict[str, Any]) -> None:
    payload = examples["OrderIntent"]
    del payload["session"]["schema_version"]
    payload["unexpected_field"] = "fixture-extra"
    with pytest.raises(ValidationError) as result:
        wire(OrderIntent, payload)
    assert {entry["type"] for entry in result.value.errors()} == {"missing", "extra_forbidden"}


def test_duplicate_keys_and_nonfinite_json_are_rejected() -> None:
    with pytest.raises(ValueError, match="Duplicate JSON object member"):
        decode_contract(AccountIdentity, '{"schema_version":2,"schema_version":1}')
    with pytest.raises(ValueError, match="Nonfinite JSON constants"):
        decode_contract(AccountIdentity, '{"schema_version":NaN}')


@pytest.mark.parametrize("value", [0.01, 1, True, "NaN", "Infinity", "1e-4", "00.10", "9" * 129])
def test_wire_never_coerces_decimal_values(examples: dict[str, Any], value: object) -> None:
    examples["InstrumentSpec"]["tick_size"] = value
    with pytest.raises(ValidationError, match="fixed-point decimal string"):
        wire(InstrumentSpec, examples["InstrumentSpec"])


@pytest.mark.parametrize("value", [Decimal("sNaN"), Decimal("Infinity"), Decimal("1e-200")])
def test_native_decimal_must_be_finite_and_representable(
    examples: dict[str, Any], value: Decimal
) -> None:
    examples["InstrumentSpec"]["tick_size"] = value
    with pytest.raises(ValidationError, match="fixed-point decimal string"):
        InstrumentSpec.model_validate(examples["InstrumentSpec"])


def test_decimal_preserves_precision_and_scale_under_small_context(
    examples: dict[str, Any],
) -> None:
    exact = "0.000000000000000013700000000000100"
    examples["AccountSnapshot"]["equity"] = exact
    with localcontext() as ctx:
        ctx.prec = 2
        snapshot = wire(AccountSnapshot, examples["AccountSnapshot"])
        assert snapshot.equity == Decimal(exact)
        assert json.loads(canonical_bytes(snapshot))["equity"] == exact
    with pytest.raises(ValidationError, match="frozen"):
        snapshot.equity = Decimal("1")


@pytest.mark.parametrize(
    "time",
    [
        "2026-01-01T12:00:00",
        "2026-01-01T12:00:00+01:00",
        "2026-01-01T12:00:00.0000001Z",
        1767268800,
    ],
)
def test_naive_non_utc_and_lossy_timestamps_are_rejected(
    examples: dict[str, Any], time: object
) -> None:
    examples["MarketEvent"]["event_at"] = time
    with pytest.raises(ValidationError, match="UTC timestamp"):
        wire(MarketEvent, examples["MarketEvent"])


def test_utc_normalization_and_half_open_freshness(examples: dict[str, Any]) -> None:
    examples["TradeSignal"]["observed_at"] = "2026-01-01T12:00:00+00:00"
    signal = wire(TradeSignal, examples["TradeSignal"])
    assert signal.observed_at.tzinfo == UTC
    assert json.loads(canonical_bytes(signal))["observed_at"].endswith("Z")
    assert signal.freshness_at(signal.observed_at) == "fresh"
    assert signal.freshness_at(signal.expires_at) == "stale"
    assert signal.freshness_at(datetime(2025, 12, 31, tzinfo=UTC)) == "unknown"
    with pytest.raises(ValueError, match="aware UTC"):
        signal.freshness_at(datetime(2026, 1, 1))


def test_gold_display_and_broker_increments_are_independent(examples: dict[str, Any]) -> None:
    spec = wire(InstrumentSpec, examples["InstrumentSpec"])
    assert (spec.display_pip, spec.tick_size, spec.point_size) == (
        Decimal("0.10"),
        Decimal("0.01"),
        Decimal("0.001"),
    )
    examples["InstrumentSpec"]["display_pip"] = examples["InstrumentSpec"]["tick_size"]
    with pytest.raises(ValidationError, match="display pip"):
        wire(InstrumentSpec, examples["InstrumentSpec"])


@pytest.mark.parametrize(
    ("section", "field", "value", "match"),
    [
        ("instrument", "tick_size", None, "complete, fresh evidence"),
        ("instrument", "valuation_account", None, "valuation scoped to its account"),
        ("instrument", "tick_value_currency", "JPY", "tick value in the account currency"),
        ("instrument", "expires_at", "2026-01-01T12:00:01Z", "complete, fresh evidence"),
        ("snapshot", "equity", None, "complete, fresh evidence"),
        ("snapshot", "expires_at", "2026-01-01T12:00:02Z", "outlive its evidence"),
        ("signal", "observed_at", "2026-01-01T12:00:02Z", "complete, fresh evidence"),
        ("session", "fencing_token", 4, "same fenced session"),
    ],
)
def test_approval_rejects_unknown_stale_and_mismatched_evidence(
    examples: dict[str, Any],
    section: str,
    field: str,
    value: object,
    match: str,
) -> None:
    payload = examples["RiskDecision"]
    payload[section][field] = value
    with pytest.raises(ValidationError, match=match):
        wire(RiskDecision, payload)


def test_explicit_risk_denial_and_missing_guardian_state(examples: dict[str, Any]) -> None:
    payload = examples["RiskDecision"]
    payload.update(
        outcome="denied",
        reason="missing_evidence",
        approved_quantity=None,
        session=None,
        snapshot=None,
        instrument=None,
        rule_digest=None,
    )
    assert wire(RiskDecision, payload).reason == "missing_evidence"
    payload["reason"] = None
    with pytest.raises(ValidationError, match="Denial needs a reason"):
        wire(RiskDecision, payload)

    guard = examples["GuardianState"]
    guard["state"] = "clear"
    with pytest.raises(ValidationError, match="known unlatched"):
        wire(GuardianState, guard)


def test_quote_bar_and_receipt_invariants(examples: dict[str, Any]) -> None:
    event = examples["MarketEvent"]
    event["data"]["bid"] = "2200.00"
    with pytest.raises(ValidationError, match="bid cannot exceed ask"):
        wire(MarketEvent, event)
    event["data"] = {
        "schema_version": 1,
        "kind": "bar",
        "opens_at": "2026-01-01T11:59:00Z",
        "open": "-1.00",
        "high": "0.50",
        "low": "-2.00",
        "close": "0.00",
    }
    assert wire(MarketEvent, event).data.kind == "bar"
    event["received_at"] = "2026-01-01T11:59:59Z"
    with pytest.raises(ValidationError, match="Receipt must not precede"):
        wire(MarketEvent, event)


def test_intent_keeps_protective_authority_separate(examples: dict[str, Any]) -> None:
    intent = examples["OrderIntent"]
    intent.update(purpose="protective")
    with pytest.raises(ValidationError, match="separate authorization"):
        wire(OrderIntent, intent)
    intent.update(
        protective_authorization_id="fixture-protection", reservation_id=None, risk_decision_id=None
    )
    assert wire(OrderIntent, intent).purpose == "protective"
    intent.update(order_type="market")
    with pytest.raises(ValidationError, match="Limit price"):
        wire(OrderIntent, intent)


def test_intent_idempotency_scope_contains_account_and_environment(
    examples: dict[str, Any],
) -> None:
    body = examples["OrderIntent"]
    intent = wire(OrderIntent, body)
    body["session"]["account"]["environment"] = "demo"
    demo = wire(OrderIntent, body)
    assert intent.idempotency_key == (intent.session.account, intent.intent_id)
    assert intent.intent_id == demo.intent_id
    assert intent.idempotency_key != demo.idempotency_key


@pytest.mark.parametrize(
    ("change", "value", "match"),
    [
        ("status", "filled", "Fill status"),
        ("fill_quantity", "0.003", "increment"),
        ("cumulative_quantity", "0.030", "exceed requested"),
        ("broker_event_id", None, "Fill requires identity"),
        ("fill_price", None, "Fill requires identity"),
        ("fill_quantity", "0", "positive decimal"),
    ],
)
def test_execution_fills_are_coherent(
    examples: dict[str, Any],
    change: str,
    value: object,
    match: str,
) -> None:
    report = examples["ExecutionReport"]
    report[change] = value
    with pytest.raises(ValidationError, match=match):
        wire(ExecutionReport, report)


def test_report_must_match_intent_and_account(examples: dict[str, Any]) -> None:
    report = examples["ExecutionReport"]
    intent = wire(OrderIntent, examples["OrderIntent"])
    record = wire(ExecutionReport, report)
    record.validate_for(intent)
    assert record.broker_event_key == (intent.session.account, "fixture-fill")
    report["session"]["account"]["account_id"] = "fixture-foreign"
    with pytest.raises(ValueError, match="fenced account"):
        wire(ExecutionReport, report).validate_for(intent)


@pytest.mark.parametrize(
    ("component", "field", "value", "match"),
    [
        ("reservation", "reservation_id", "fixture-other", "committed reservation"),
        ("reservation", "currency", "JPY", "snapshot"),
        ("intent", "side", "sell", "direction"),
        ("intent", "quantity", "0.011", "approved quantity"),
        ("intent", "expires_at", "2026-01-01T12:02:00Z", "reservation lifetime"),
    ],
)
def test_reservation_bundle_rejects_broken_links(
    examples: dict[str, Any],
    component: str,
    field: str,
    value: object,
    match: str,
) -> None:
    payload = examples["ReservationCommit"]
    payload[component][field] = value
    with pytest.raises(ValidationError, match=match):
        wire(ReservationCommit, payload)


def test_reservation_bundle_rejects_foreign_account_and_outbox(examples: dict[str, Any]) -> None:
    payload = examples["ReservationCommit"]
    payload["outbox"]["payload"]["intent_id"] = "fixture-other"
    with pytest.raises(ValidationError, match="exact intent"):
        wire(ReservationCommit, payload)
    payload["reservation"]["session"]["account"]["account_id"] = "fixture-foreign"
    with pytest.raises(ValidationError, match="fenced account"):
        wire(ReservationCommit, payload)


def test_duplicate_event_identity_and_conflicting_content(examples: dict[str, Any]) -> None:
    payload = examples["EventEnvelope"]
    first = wire(EventEnvelope, payload)
    assert compare_event(None, first) == "new"
    payload["received_at"] = "2026-01-01T12:00:04Z"
    payload["processing_duration_ns"] = 180
    duplicate = wire(EventEnvelope, payload)
    assert first != duplicate
    assert compare_event(first, duplicate) == "duplicate"
    payload["payload"]["quantity"] = "0.011"
    assert compare_event(first, wire(EventEnvelope, payload)) == "conflict"
    payload["producer_id"] = "fixture-other-producer"
    with pytest.raises(ValueError, match="incoming event identity"):
        compare_event(first, wire(EventEnvelope, payload))
    payload["environment"] = "demo"
    with pytest.raises(ValidationError, match="payload scope"):
        wire(EventEnvelope, payload)


@pytest.mark.parametrize("duration", [-1, True, 1.0, "1"])
def test_monotonic_duration_is_not_a_timestamp_or_coerced_value(
    examples: dict[str, Any],
    duration: object,
) -> None:
    payload = examples["EventEnvelope"]
    payload["processing_duration_ns"] = duration
    with pytest.raises(ValidationError, match="processing_duration_ns"):
        wire(EventEnvelope, payload)


def test_public_contract_import_surface() -> None:
    assert all(getattr(contracts, model.__name__) is model for model in MODELS)
