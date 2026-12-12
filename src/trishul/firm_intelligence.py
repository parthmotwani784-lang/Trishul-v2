"""Deterministic offline evaluation of synthetic firm rules."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Context, Decimal, localcontext
from hashlib import sha256
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .contracts.firm import DrawdownLimit, FirmBinding, FirmObservation, FirmRule, ResetSchedule
from .contracts.types import canonical_bytes, utc_datetime
from .data_factory.calendar import pinned_zone, wall_utc

Reason = Literal[
    "clear",
    "daily_breach",
    "overall_breach",
    "invalid_evidence",
    "unsupported_source",
    "binding_mismatch",
    "rule_not_effective",
    "missing_observation",
    "missing_reset_snapshot",
    "stale_observation",
    "conflicting_replay",
    "noncausal_replay",
    "missing_money",
    "invalid_fraction_anchor",
    "invalid_reset",
]


@dataclass(frozen=True, slots=True)
class Drawdown:
    anchor: Decimal
    value: Decimal
    loss: Decimal
    limit: Decimal
    breached: bool


@dataclass(frozen=True, slots=True)
class FirmEvaluation:
    status: Literal["clear", "breach", "unavailable"]
    reasons: tuple[Reason, ...]
    daily: Drawdown | None = None
    overall: Drawdown | None = None
    first_breach_at: datetime | None = None


def rule_digest(rule: FirmRule) -> str:
    return sha256(canonical_bytes(rule)).hexdigest()


def _unavailable(reason: Reason) -> FirmEvaluation:
    return FirmEvaluation("unavailable", (reason,))


def _scheduled_reset(schedule: ResetSchedule, zone: ZoneInfo, day: date) -> datetime:
    fold = {"first": 0, "second": 1, "reject": None}[schedule.fold]
    return wall_utc(day, time(schedule.hour, schedule.minute), zone, fold=fold)


def _reset_at(schedule: ResetSchedule, zone: ZoneInfo, at: datetime) -> datetime:
    day = at.astimezone(zone).date()
    start = _scheduled_reset(schedule, zone, day)
    return _scheduled_reset(schedule, zone, day - timedelta(days=1)) if start > at else start


def _assess(policy: DrawdownLimit, value: Decimal, anchor: Decimal) -> Drawdown:
    if policy.unit == "fraction" and anchor <= 0:
        raise ValueError("Fractional limit requires a positive anchor")
    limit = anchor * policy.threshold if policy.unit == "fraction" else policy.threshold
    loss = max(Decimal(0), anchor - value)
    breached = loss >= limit if policy.equality == "breach_on_equal" else loss > limit
    return Drawdown(anchor, value, loss, limit, breached)


def _advance(
    policy: DrawdownLimit | None,
    previous: Drawdown | None,
    balance: Decimal,
    equity: Decimal,
    *,
    new_day: bool,
    daily: bool,
) -> Drawdown | None:
    if policy is None:
        return None
    value = equity if policy.basis == "equity" else balance
    if previous is None or (daily and new_day):
        anchor = value
    elif policy.high_water == "intraday_trailing" or (
        policy.high_water == "end_of_day_trailing" and new_day
    ):
        anchor = max(previous.anchor, value)
    else:
        anchor = previous.anchor
    return _assess(policy, value, anchor)


def _replay(
    rule: FirmRule, binding: FirmBinding, ordered: list[FirmObservation], at: datetime
) -> FirmEvaluation:
    uses_reset = rule.daily is not None or (
        rule.overall is not None and rule.overall.high_water == "end_of_day_trailing"
    )
    zone = (
        pinned_zone(rule.reset.zone, tzdata_version=rule.reset.tzdata_version)
        if uses_reset
        else None
    )
    previous_at = binding.opened_at
    previous_start = _reset_at(rule.reset, zone, previous_at) if zone is not None else None
    daily = overall = None
    first_breach = None
    breach_reasons: list[Reason] = []
    previous_fees = Decimal(0)
    uses_equity = any(policy and policy.basis == "equity" for policy in (rule.daily, rule.overall))
    for sequence, item in enumerate(ordered, start=1):
        if item.sequence != sequence:
            return _unavailable("missing_observation")
        if item.event_at < previous_at:
            return _unavailable("noncausal_replay")
        start = _reset_at(rule.reset, zone, item.event_at) if zone is not None else None
        new_day = start != previous_start
        if new_day and start is not None and zone is not None:
            prior_day = start.astimezone(zone).date() - timedelta(days=1)
            preceding_reset = _scheduled_reset(rule.reset, zone, prior_day)
            if item.event_at != start or preceding_reset != previous_start:
                return _unavailable("missing_reset_snapshot")
        if item.gross_balance is None or (uses_equity and item.floating_pnl is None):
            return _unavailable("missing_money")
        balance = item.gross_balance
        if rule.fees == "net":
            if item.cumulative_fees is None or item.cumulative_fees < previous_fees:
                return _unavailable("missing_money")
            previous_fees = item.cumulative_fees
            balance -= item.cumulative_fees
        if rule.cash_flows == "neutralize":
            if item.cumulative_cash_flow is None:
                return _unavailable("missing_money")
            balance -= item.cumulative_cash_flow
        equity = balance + (item.floating_pnl or Decimal(0))
        try:
            daily = _advance(rule.daily, daily, balance, equity, new_day=new_day, daily=True)
            overall = _advance(rule.overall, overall, balance, equity, new_day=new_day, daily=False)
        except ValueError:
            return _unavailable("invalid_fraction_anchor")

        current: tuple[tuple[Drawdown | None, Reason], ...] = (
            (daily, "daily_breach"),
            (overall, "overall_breach"),
        )
        for assessment, reason in current:
            if assessment is not None and assessment.breached:
                first_breach = first_breach or item.event_at
                if reason not in breach_reasons:
                    breach_reasons.append(reason)
        previous_at, previous_start = item.event_at, start

    if zone is not None and previous_start != _reset_at(rule.reset, zone, at):
        return _unavailable("missing_reset_snapshot")
    age = at - previous_at
    if age.days * 86400 + age.seconds >= rule.max_age_seconds:
        return _unavailable("stale_observation")
    if breach_reasons:
        return FirmEvaluation("breach", tuple(breach_reasons), daily, overall, first_breach)
    return FirmEvaluation("clear", ("clear",), daily, overall)


def evaluate(
    rule: FirmRule, binding: FirmBinding, observations: Iterable[FirmObservation], as_of: datetime
) -> FirmEvaluation:
    """Evaluate replay evidence visible at an explicit UTC cutoff."""
    try:
        at = utc_datetime(as_of)
        rule = FirmRule.model_validate(rule)
        binding = FirmBinding.model_validate(binding)
    except ValueError:
        return _unavailable("invalid_evidence")
    if rule.source.verification != "synthetic":
        return _unavailable("unsupported_source")
    if (
        binding.account.environment != "offline"
        or binding.scope != rule.scope
        or binding.currency != rule.currency
        or binding.rule_digest != rule_digest(rule)
    ):
        return _unavailable("binding_mismatch")
    if (
        not rule.effective_from <= binding.opened_at <= at
        or rule.effective_until is not None
        and at >= rule.effective_until
    ):
        return _unavailable("rule_not_effective")

    visible: dict[int, FirmObservation] = {}
    for candidate in observations:
        try:
            item = FirmObservation.model_validate(candidate)
        except ValueError:
            return _unavailable("invalid_evidence")
        if item.received_at > at:
            continue
        if item.binding != binding:
            return _unavailable("binding_mismatch")
        previous = visible.get(item.sequence)
        if previous is not None and previous != item.model_copy(
            update={"received_at": previous.received_at}
        ):
            return _unavailable("conflicting_replay")
        visible[item.sequence] = item
    ordered = [visible[sequence] for sequence in sorted(visible)]
    if not ordered or ordered[0].event_at != binding.opened_at:
        return _unavailable("missing_observation")

    try:
        # Two 128-character fixed-point operands and their intermediate sums fit exactly.
        with localcontext(Context(prec=512)):
            return _replay(rule, binding, ordered, at)
    except ValueError, ZoneInfoNotFoundError, OverflowError:
        return _unavailable("invalid_reset")
