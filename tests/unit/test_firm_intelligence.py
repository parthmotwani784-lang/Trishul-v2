from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from hashlib import sha256
from typing import Any

import pytest
from pydantic import ValidationError

from trishul.contracts.firm import (
    DrawdownLimit,
    FirmBinding,
    FirmObservation,
    FirmRule,
    FirmScope,
    ResetSchedule,
    RuleSource,
)
from trishul.contracts.identity import AccountIdentity
from trishul.contracts.types import canonical_bytes, decode_contract, utc_datetime
from trishul.firm_intelligence import evaluate, rule_digest

OPEN = utc_datetime("2026-01-01T22:00:00Z")
RESET = OPEN + timedelta(hours=1)
LATER = OPEN + timedelta(minutes=10)


def policy(**changes: Any) -> DrawdownLimit:
    return DrawdownLimit.model_validate(
        {
            "schema_version": 1,
            "basis": "balance",
            "high_water": "static",
            "unit": "amount",
            "threshold": "10",
            "equality": "breach_on_equal",
        }
        | changes
    )


def rule_for(**changes: Any) -> FirmRule:
    source = b"Synthetic drawdown acceptance fixture"
    return FirmRule.model_validate(
        {
            "schema_version": 1,
            "scope": FirmScope(
                schema_version=1, firm_id="fixture", program_id="demo", phase_id="1"
            ),
            "revision": "1",
            "source": RuleSource(
                schema_version=1,
                reference=source.decode("ascii"),
                digest=sha256(source).hexdigest(),
                verification="synthetic",
            ),
            "effective_from": "2025-01-01T00:00:00Z",
            "effective_until": None,
            "currency": "USD",
            "daily": policy(),
            "overall": None,
            "reset": ResetSchedule(
                schema_version=1,
                zone="UTC",
                tzdata_version="2026.6",
                hour=23,
                minute=0,
                fold="reject",
                gap="reject",
            ),
            "fees": "net",
            "cash_flows": "neutralize",
            "max_age_seconds": 1800,
        }
        | changes
    )


def binding_for(rule: FirmRule, opened_at: datetime = OPEN) -> FirmBinding:
    return FirmBinding(
        schema_version=1,
        account=AccountIdentity(
            schema_version=1,
            environment="offline",
            broker_id="fixture-broker",
            server_id="fixture-server",
            account_id="fixture-account",
        ),
        scope=rule.scope,
        currency="USD",
        rule_digest=rule_digest(rule),
        opened_at=opened_at,
    )


def snapshot(
    binding: FirmBinding, sequence: int, event_at: datetime, *, balance: str = "100", **changes: Any
) -> FirmObservation:
    return FirmObservation.model_validate(
        {
            "schema_version": 1,
            "binding": binding,
            "sequence": sequence,
            "event_at": event_at,
            "received_at": event_at,
            "gross_balance": balance,
            "floating_pnl": "0",
            "cumulative_cash_flow": "0",
            "cumulative_fees": "0",
        }
        | changes
    )


@pytest.mark.parametrize("name", ["daily", "overall"])
@pytest.mark.parametrize("unit, amount", [("amount", "10"), ("fraction", "0.10")])
@pytest.mark.parametrize(
    "equality, expected", [("breach_on_equal", "breach"), ("breach_above", "clear")]
)
def test_exact_threshold_equality(name: str, unit: str, amount: str, equality: str, expected: str):
    limit = policy(unit=unit, threshold=amount, equality=equality)
    rule = rule_for(daily=None, overall=limit) if name == "overall" else rule_for(daily=limit)
    binding = binding_for(rule)
    entries = [snapshot(binding, 1, OPEN), snapshot(binding, 2, LATER, balance="90")]
    with localcontext() as context:
        context.prec = 1
        result = evaluate(rule, binding, entries, LATER)
    assert result.status == expected
    assessment = result.daily if name == "daily" else result.overall
    assert assessment is not None and assessment.limit == assessment.loss == Decimal("10")


def test_floating_loss_on_equity_and_missing_required_money():
    rule = rule_for(daily=policy(basis="equity"), overall=policy())
    binding = binding_for(rule)
    opening = snapshot(binding, 1, OPEN)
    current = snapshot(binding, 2, LATER, floating_pnl="-10")
    result = evaluate(rule, binding, [opening, current], LATER)
    assert result.reasons == ("daily_breach",)
    assert result.daily and result.daily.value == Decimal("90")
    assert result.overall and result.overall.value == Decimal("100")
    missing = current.model_copy(update={"floating_pnl": None})
    assert evaluate(rule, binding, [opening, missing], LATER).reasons == ("missing_money",)


@pytest.mark.parametrize(
    "cash_flows, fees, expected",
    [("neutralize", "net", "88"), ("neutralize", "gross", "90"), ("include", "net", "108")],
)
def test_deposits_withdrawals_and_fees(cash_flows: str, fees: str, expected: str):
    rule = rule_for(cash_flows=cash_flows, fees=fees)
    binding = binding_for(rule)
    records = [
        snapshot(binding, 1, OPEN),
        snapshot(binding, 2, LATER, balance="128", cumulative_cash_flow="30", cumulative_fees="1"),
        snapshot(binding, 3, LATER, balance="110", cumulative_cash_flow="20", cumulative_fees="2"),
    ]
    result = evaluate(rule, binding, records, LATER)
    assert result.daily and result.daily.value == Decimal(expected)
    assert (result.status == "breach") == (int(expected) <= 90)


@pytest.mark.parametrize(
    "mode, pre_reset, post_reset",
    [
        ("static", "100", "100"),
        ("intraday_trailing", "124", "124"),
        ("end_of_day_trailing", "100", "120"),
    ],
)
def test_high_water_and_exact_reset(mode: str, pre_reset: str, post_reset: str):
    rule = rule_for(daily=policy(high_water="intraday_trailing"), overall=policy(high_water=mode))
    binding = binding_for(rule)
    entries = [snapshot(binding, 1, OPEN), snapshot(binding, 2, LATER, balance="124")]
    result = evaluate(rule, binding, entries, LATER)
    assert result.daily and result.daily.anchor == Decimal("124")
    assert result.overall and result.overall.anchor == Decimal(pre_reset)
    assert evaluate(rule, binding, entries, RESET).reasons == ("missing_reset_snapshot",)
    entries += [snapshot(binding, 3, RESET, balance="120")]
    result = evaluate(rule, binding, entries, RESET)
    assert result.daily and result.daily.anchor == Decimal("120")
    assert result.overall and result.overall.anchor == Decimal(post_reset)
    entries += [snapshot(binding, 4, RESET + timedelta(seconds=1), balance="110")]
    assert evaluate(rule, binding, entries, entries[-1].event_at).reasons[0] == "daily_breach"


@pytest.mark.parametrize(
    "fold, cutoff", [("first", "2026-11-01T05:30:00Z"), ("second", "2026-11-01T06:30:00Z")]
)
def test_fall_back_respects_selected_instant(fold: str, cutoff: str):
    rule = rule_for(
        reset=ResetSchedule(
            schema_version=1,
            zone="America/New_York",
            tzdata_version="2026.6",
            hour=1,
            minute=30,
            fold=fold,
            gap="reject",
        )
    )
    reset = utc_datetime(cutoff)
    binding = binding_for(rule, reset - timedelta(minutes=1))
    records = [snapshot(binding, 1, binding.opened_at)]
    assert evaluate(rule, binding, records, binding.opened_at).status == "clear"
    assert evaluate(rule, binding, records, reset).reasons == ("missing_reset_snapshot",)
    records.append(snapshot(binding, 2, reset, balance="111"))
    result = evaluate(rule, binding, records, reset)
    assert result.daily and result.daily.anchor == Decimal("111")


@pytest.mark.parametrize(
    "day, hour, zone",
    [
        ("2026-03-08", 2, "America/New_York"),
        ("2026-11-01", 1, "America/New_York"),
        ("2026-01-01", 1, "../invalid"),
        ("2026-01-01", 1, "No/Such_Zone"),
    ],
)
def test_rejects_gap_ambiguous_fold_and_invalid_zones(day: str, hour: int, zone: str):
    rule = rule_for(
        reset=ResetSchedule(
            schema_version=1,
            zone=zone,
            tzdata_version="2026.6",
            hour=hour,
            minute=30,
            fold="reject",
            gap="reject",
        )
    )
    at = utc_datetime(f"{day}T12:00:00Z")
    binding = binding_for(rule, at)
    assert evaluate(rule, binding, [snapshot(binding, 1, at)], at).reasons == ("invalid_reset",)


def test_reset_pins_the_installed_timezone_release():
    original = rule_for()
    rule = rule_for(reset=original.reset.model_copy(update={"tzdata_version": "0"}))
    binding = binding_for(rule)
    assert rule_digest(rule) != rule_digest(original)
    assert evaluate(rule, binding, [snapshot(binding, 1, OPEN)], OPEN).reasons == ("invalid_reset",)


def test_delayed_event_stays_in_prior_firm_day_and_replay_is_immutable():
    rule = rule_for()
    binding = binding_for(rule)
    arrival = RESET + timedelta(seconds=1)
    opening = snapshot(binding, 1, OPEN)
    delayed = snapshot(binding, 2, LATER, balance="90", received_at=arrival)
    boundary = snapshot(binding, 3, RESET, balance="100")
    replay = [boundary, delayed, opening]
    before = [canonical_bytes(item) for item in replay]
    assert evaluate(rule, binding, replay, RESET).reasons == ("missing_observation",)
    result = evaluate(rule, binding, replay, arrival)
    assert result == evaluate(rule, binding, reversed(replay), arrival)
    assert result == evaluate(
        rule,
        binding,
        [*replay, delayed.model_copy(update={"received_at": arrival + timedelta(seconds=1)})],
        arrival + timedelta(seconds=1),
    )
    assert result.status == "breach" and result.first_breach_at == LATER
    assert result.daily and not result.daily.breached
    assert [canonical_bytes(item) for item in replay] == before


def test_rejects_conflicting_sequence_and_event_time_inversion():
    rule = rule_for()
    binding = binding_for(rule)
    opening = snapshot(binding, 1, OPEN)
    current = snapshot(binding, 2, LATER)
    conflict = snapshot(binding, 2, LATER, balance="101")
    assert evaluate(rule, binding, [current, opening, conflict], LATER).reasons == (
        "conflicting_replay",
    )
    inversion = snapshot(binding, 3, LATER - timedelta(seconds=1))
    assert evaluate(rule, binding, [inversion, opening, current], LATER).reasons == (
        "noncausal_replay",
    )


@pytest.mark.parametrize(
    "field, value",
    [
        ("currency", "EUR"),
        ("rule_digest", "0" * 64),
        ("scope", FirmScope(schema_version=1, firm_id="fixture", program_id="other", phase_id="1")),
    ],
)
def test_binding_mismatch(field: str, value: object):
    rule = rule_for()
    binding = binding_for(rule).model_copy(update={field: value})
    assert evaluate(rule, binding, [], OPEN).reasons == ("binding_mismatch",)


def test_account_scoping_staleness_and_effective_interval():
    rule = rule_for(effective_until=RESET)
    binding = binding_for(rule)
    opening = snapshot(binding, 1, OPEN)
    account = binding.account.model_copy(update={"account_id": "other"})
    foreign = snapshot(binding.model_copy(update={"account": account}), 2, LATER)
    assert evaluate(rule, binding, [opening, foreign], LATER).reasons == ("binding_mismatch",)
    assert evaluate(rule, binding, [opening], OPEN + timedelta(minutes=30)).reasons == (
        "stale_observation",
    )
    assert evaluate(rule, binding, [opening], RESET).reasons == ("rule_not_effective",)


def test_overall_intraday_trailing_replays_without_daily_reset_evidence():
    rule = rule_for(daily=None, overall=policy(high_water="intraday_trailing"))
    binding = binding_for(rule)
    after_reset = RESET + timedelta(seconds=1)
    entries = [snapshot(binding, 1, OPEN), snapshot(binding, 2, after_reset, balance="90")]
    result = evaluate(rule, binding, entries, after_reset)
    assert result.reasons == ("overall_breach",)


def test_missing_reset_is_detected_even_with_a_newer_boundary_snapshot():
    rule = rule_for()
    binding = binding_for(rule)
    at = RESET + timedelta(days=1)
    entries = [snapshot(binding, 1, OPEN), snapshot(binding, 2, at)]
    assert evaluate(rule, binding, entries, at).reasons == ("missing_reset_snapshot",)


def test_canonical_frozen_version_and_source_gate():
    rule = rule_for()
    binding = binding_for(rule)
    assert canonical_bytes(decode_contract(FirmRule, canonical_bytes(rule))) == canonical_bytes(
        rule
    )
    with pytest.raises(ValidationError):
        rule.scope.program_id = "other"
    revision = rule_for(revision="2")
    assert rule_digest(revision) != rule_digest(rule)
    assert evaluate(revision, binding, [], OPEN).reasons == ("binding_mismatch",)
    for status in ("verified", "unverified"):
        record = rule_for(source=rule.source.model_copy(update={"verification": status}))
        assert evaluate(record, binding_for(record), [], OPEN).reasons == ("unsupported_source",)


def test_contract_rejects_unsupported_policy_and_unchecked_evidence():
    with pytest.raises(ValidationError):
        rule_for(daily=policy(high_water="end_of_day_trailing"))
    with pytest.raises(ValidationError):
        policy(threshold=0.1)
    with pytest.raises(ValidationError):
        policy(unit="fraction", threshold="1.01")
    rule = rule_for()
    binding = binding_for(rule)
    malformed = snapshot(binding, 1, OPEN).model_copy(
        update={"received_at": OPEN - timedelta(seconds=1)}
    )
    assert evaluate(rule, binding, [malformed], OPEN).reasons == ("invalid_evidence",)
