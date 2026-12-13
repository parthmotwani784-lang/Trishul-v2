"""Exact account and legacy drawdown projection over a contiguous offline stream."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
from typing import Literal
from zoneinfo import ZoneInfo

from ..contracts.firm import DrawdownLimit
from ..contracts.policy_integration import Checkpoint, DrawdownState, Enrollment, EquityEvent
from ..contracts.rule_evidence import Interval, ResetClock, record_digest
from ..contracts.rule_policy import DrawdownCheck, Money, Rate
from ..contracts.types import exact_decimal
from ..data_factory.calendar import pinned_zone
from ..firm_intelligence import Drawdown, FirmEvaluation, Reason
from ..rule_evidence.evaluate import _current_reset, _point_metrics, _reset_schedule
from ..rule_evidence.policies import ResolvedPolicy


@dataclass(frozen=True, slots=True)
class Projection:
    policy: ResolvedPolicy
    approval: str
    enrollment: Enrollment
    effective: Interval
    mode: Literal["manual", "automatic", "hybrid"] = "manual"


def _decimal(value: Fraction) -> Decimal:
    with localcontext(Context(prec=512)):
        return exact_decimal(Decimal(value.numerator) / Decimal(value.denominator))


def boundary_token(event: EquityEvent) -> str:
    return sha256(
        (
            record_digest(event.observation.scope)
            + "|"
            + event.event_id
            + "|"
            + event.observation.event_at.isoformat()
        ).encode("ascii"),
    ).hexdigest()


def _zone(clock: ResetClock | None) -> ZoneInfo | None:
    if clock is None:
        return None
    if clock.gap != "reject":
        raise ValueError("Verified external reset adapter unavailable")
    version = None if clock.basis == "fixed_utc" else clock.tzdata_revision
    return pinned_zone(clock.zone, tzdata_version=version)


def _legacy(
    enrollment: Enrollment,
    limit: DrawdownLimit,
    period: Literal["daily", "overall"],
) -> DrawdownCheck:
    native = enrollment.legacy_rule
    schedule = native.reset
    reset = None
    if period == "daily" or limit.high_water == "end_of_day_trailing":
        if schedule.zone == "UTC" and schedule.fold == "reject":
            # Match Phase 4's version pin before projecting into the fixed UTC shape.
            pinned_zone("UTC", tzdata_version=schedule.tzdata_version)
            reset = ResetClock(
                schema_version=1,
                zone="UTC",
                cutoff_minute=60 * schedule.hour + schedule.minute,
                basis="fixed_utc",
                tzdata_revision=None,
                fold="reject",
                gap="reject",
            )
        else:
            reset = ResetClock(
                schema_version=1,
                zone=schedule.zone,
                cutoff_minute=60 * schedule.hour + schedule.minute,
                basis="iana_wall",
                tzdata_revision=schedule.tzdata_version,
                fold=schedule.fold,
                gap="reject",
            )
    value: Money | Rate
    if limit.unit == "amount":
        value = Money(
            schema_version=1, unit="cash", currency=native.currency, amount=limit.threshold
        )
    else:
        value = Rate(
            schema_version=1,
            unit="fraction",
            fraction=limit.threshold,
            denominator="anchor",
        )
    tracking: Literal["static", "intraday", "end_of_day"] = "static"
    if limit.high_water == "intraday_trailing":
        tracking = "intraday"
    elif limit.high_water == "end_of_day_trailing":
        tracking = "end_of_day"
    return DrawdownCheck(
        schema_version=1,
        type="drawdown",
        period=period,
        tracking=tracking,
        basis=limit.basis,
        anchor_basis=limit.basis,
        limit=value,
        breach_when="ge" if limit.equality == "breach_on_equal" else "gt",
        reset=reset,
        fees=native.fees,
        cash_flow=native.cash_flows,
    )


def _project(
    check: DrawdownCheck,
    rule_key: str,
    event: EquityEvent,
    opening: Decimal,
    existing: DrawdownState | None,
    applicable: datetime,
    *,
    currency: str,
) -> tuple[DrawdownState, datetime | None]:
    item = event.observation
    marked, candidate = _point_metrics(item, check)
    clock, zone = check.reset, _zone(check.reset)
    boundary = _current_reset(clock, zone, item.event_at) if clock is not None and zone else None
    changed = existing is not None and boundary != existing.day_start
    following = None
    if clock is not None and zone and boundary is not None:
        local_day = boundary.astimezone(zone).date()
        following = _reset_schedule(clock, zone, local_day + timedelta(days=1))
        if changed and (
            existing is None
            or item.event_at != boundary
            or event.boundary_at != boundary
            or event.boundary_id != boundary_token(event)
            or _reset_schedule(clock, zone, local_day - timedelta(days=1)) != existing.day_start
        ):
            raise ValueError("Missing verified contiguous reset boundary")
    anchor = Fraction(existing.anchor) if existing else candidate
    anchor_boundary = existing.anchor_boundary if existing else boundary_token(event)
    if check.period == "daily" and changed:
        anchor, anchor_boundary = candidate, boundary_token(event)
    elif check.tracking == "intraday" or (changed and check.tracking == "end_of_day"):
        if candidate > anchor:
            anchor, anchor_boundary = candidate, boundary_token(event)
    if isinstance(check.limit, Money):
        if check.limit.currency != currency:
            raise ValueError("Checkpoint allowance currency mismatch")
        allowance = Fraction(check.limit.amount)
    else:
        denominator = anchor if check.limit.denominator == "anchor" else Fraction(opening)
        if denominator <= 0:
            raise ValueError("Checkpoint denominator unavailable")
        allowance = denominator * Fraction(check.limit.fraction)
    loss = max(Fraction(0), anchor - marked)
    equality = check.breach_when == "ge"
    broke = item.event_at >= applicable and (loss > allowance or (equality and loss == allowance))
    first = (
        existing.breached_at
        if existing and existing.breached_at
        else item.event_at
        if broke
        else None
    )
    return DrawdownState(
        schema_version=1,
        rule_key=rule_key,
        day_start=boundary,
        anchor_boundary=anchor_boundary,
        anchor=_decimal(anchor),
        marked=_decimal(marked),
        allowance=_decimal(allowance),
        loss=_decimal(loss),
        equality_breaches=equality,
        breached_at=first,
    ), following


def advance(
    spec: Projection,
    event: EquityEvent,
    previous: Checkpoint | None,
    *,
    carry_latch: bool = False,
) -> Checkpoint:
    enrollment = spec.enrollment
    item = event.observation
    policy_digest = spec.policy.revision_digest
    if (
        policy_digest is None
        or item.scope != enrollment.scope
        or not enrollment.effective.covers(item.event_at)
        or item.currency != enrollment.scope.binding.scope.currency
        or item.gross_balance is None
        or item.fees is None
        or item.floating_pnl is None
        or item.cash_flow is None
        or not (
            enrollment.legacy_rule.effective_from <= item.event_at
            and (
                enrollment.legacy_rule.effective_until is None
                or item.event_at < enrollment.legacy_rule.effective_until
            )
        )
    ):
        raise ValueError("Checkpoint data do not match approved scope")
    if event.boundary_id is not None and event.boundary_id != boundary_token(event):
        raise ValueError("Unverified reset boundary digest")
    event_digest = record_digest(event)
    if previous is None:
        if (
            item.sequence != 1
            or event.predecessor is not None
            or item.event_at != enrollment.legacy_binding.opened_at
            or event.boundary_at != item.event_at
            or event.boundary_id is None
        ):
            raise ValueError("Missing verified opening observation")
        opening_digest, opening_balance = event_digest, item.gross_balance
        old_states = {}
    else:
        prior = previous.latest.observation
        if (
            previous.enrollment_digest != record_digest(enrollment)
            or previous.policy_digest != policy_digest
            or previous.policy_approval_digest != spec.approval
            or item.sequence != prior.sequence + 1
            or event.predecessor != previous.event_digest
            or item.event_at < prior.event_at
            or item.received_at < previous.known_at
            or prior.fees is None
            or item.fees < prior.fees
        ):
            raise ValueError("Checkpoint sequence, policy or receipt watermark mismatch")
        opening_digest, opening_balance = previous.opening_digest, previous.opening_balance
        old_states = {state.rule_key: state for state in previous.policies}
    projected = []
    deadlines = []
    for rule in (*spec.policy.provider, *spec.policy.internal):
        if isinstance(rule.claim.check, DrawdownCheck):
            key = record_digest(rule)
            state, due = _project(
                rule.claim.check,
                key,
                event,
                opening_balance,
                old_states.get(key),
                spec.effective.start,
                currency=item.currency,
            )
            projected.append(state)
            if due is not None:
                deadlines.append(due)
    legacy_states: list[DrawdownState | None] = []
    legacy_specs: tuple[
        tuple[Literal["daily", "overall"], DrawdownLimit | None, DrawdownState | None], ...
    ] = (
        ("daily", enrollment.legacy_rule.daily, previous.legacy_daily if previous else None),
        ("overall", enrollment.legacy_rule.overall, previous.legacy_overall if previous else None),
    )
    for period, limit, legacy in legacy_specs:
        if limit is None:
            legacy_states.append(None)
            continue
        check = _legacy(enrollment, limit, period)
        state, due = _project(
            check,
            record_digest(check),
            event,
            opening_balance,
            legacy,
            enrollment.legacy_rule.effective_from,
            currency=item.currency,
        )
        legacy_states.append(state)
        if due is not None:
            deadlines.append(due)
    latched = (
        carry_latch
        or (previous is not None and previous.latched)
        or any(
            state is not None and state.breached_at is not None
            for state in (*projected, *legacy_states)
        )
    )
    return Checkpoint(
        schema_version=1,
        enrollment_digest=record_digest(enrollment),
        policy_digest=policy_digest,
        effective=spec.effective,
        policy_approval_digest=spec.approval,
        predecessor=record_digest(previous) if previous else None,
        event_digest=event_digest,
        opening_digest=opening_digest,
        opening_balance=opening_balance,
        latest=event,
        known_at=item.received_at,
        latched=latched,
        next_boundary_before=min(deadlines, default=None),
        policies=tuple(projected),
        legacy_daily=legacy_states[0],
        legacy_overall=legacy_states[1],
    )


def legacy_result(checkpoint: Checkpoint) -> FirmEvaluation:
    def output(state: DrawdownState | None) -> Drawdown | None:
        if state is None:
            return None
        return Drawdown(
            anchor=state.anchor,
            value=state.marked,
            loss=state.loss,
            limit=state.allowance,
            breached=state.loss > state.allowance
            or (state.equality_breaches and state.loss == state.allowance),
        )

    dates = [
        x.breached_at
        for x in (checkpoint.legacy_daily, checkpoint.legacy_overall)
        if x is not None and x.breached_at
    ]
    if dates:
        reasons: list[Reason] = []
        if checkpoint.legacy_daily is not None and checkpoint.legacy_daily.breached_at is not None:
            reasons.append("daily_breach")
        if (
            checkpoint.legacy_overall is not None
            and checkpoint.legacy_overall.breached_at is not None
        ):
            reasons.append("overall_breach")
        return FirmEvaluation(
            "breach",
            tuple(reasons),
            output(checkpoint.legacy_daily),
            output(checkpoint.legacy_overall),
            min(dates),
        )
    return FirmEvaluation(
        "clear", ("clear",), output(checkpoint.legacy_daily), output(checkpoint.legacy_overall)
    )
