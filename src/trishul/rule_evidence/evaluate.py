"""Pure deterministic evaluation of reviewed offline policy evidence."""

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from operator import eq, ge, gt, le, lt
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..contracts.rule_evidence import ResetClock, record_digest
from ..contracts.rule_policy import (
    Assessment,
    Basis,
    ConsistencyCheck,
    CycleEvidence,
    DrawdownCheck,
    EquityPoint,
    EvaluationInput,
    Lots,
    MeasurementCheck,
    Money,
    NewsCheck,
    PermissionCheck,
    PolicyEvaluation,
    PolicyRule,
    QualifyingDaysCheck,
    Rate,
)
from ..data_factory.calendar import pinned_zone, wall_utc
from .policies import PolicyStore, ResolvedPolicy

COMPARATORS = {"lt": lt, "le": le, "eq": eq, "ge": ge, "gt": gt}
CAPABILITIES = {
    "drawdown": 1,
    "measurement": 1,
    "consistency": 1,
    "permission": 1,
    "qualifying_days": 1,
    "news": 1,
}
Outcome = Literal["pass", "breach", "pending", "unknown", "unsupported", "not_applicable"]


def _visible(
    observed: datetime, received: datetime, until: datetime, data: EvaluationInput
) -> bool:
    return observed <= data.observed_at and observed <= received <= data.known_at < until


def _result(breach: bool, rule: str) -> tuple[Outcome, str]:
    return ("breach", f"{rule}_breach") if breach else ("pass", f"{rule}_clear")


def _basis_value(basis: Basis, balance: Fraction, equity: Fraction) -> Fraction:
    if basis == "higher_balance_equity":
        return max(balance, equity)
    return equity if basis == "equity" else balance


def _point_metrics(item: EquityPoint, check: DrawdownCheck) -> tuple[Fraction, Fraction]:
    if item.gross_balance is None or (
        (check.basis != "balance" or check.anchor_basis != "balance") and item.floating_pnl is None
    ):
        raise ValueError("Missing equity evidence")
    balance = Fraction(item.gross_balance)
    if check.fees == "net":
        if item.fees is None:
            raise ValueError("Missing fees")
        balance -= Fraction(item.fees)
    if check.cash_flow == "neutralize":
        if item.cash_flow is None:
            raise ValueError("Missing cash-flow evidence")
        balance -= Fraction(item.cash_flow)
    equity = balance + Fraction(item.floating_pnl or Decimal(0))
    return _basis_value(check.basis, balance, equity), _basis_value(
        check.anchor_basis, balance, equity
    )


def _reset_schedule(clock: ResetClock, zone: ZoneInfo, day: date) -> datetime:
    cut = time(clock.cutoff_minute // 60, clock.cutoff_minute % 60)
    return wall_utc(day, cut, zone, fold={"first": 0, "second": 1, "reject": None}[clock.fold])


def _current_reset(clock: ResetClock, zone: ZoneInfo, at: datetime) -> datetime:
    local_day = at.astimezone(zone).date()
    today = _reset_schedule(clock, zone, local_day)
    return today if today <= at else _reset_schedule(clock, zone, local_day - timedelta(days=1))


def _ordered_equity(data: EvaluationInput) -> tuple[EquityPoint, ...]:
    visible: dict[int, EquityPoint] = {}
    for point in data.equity:
        if point.event_at > data.observed_at or point.received_at > data.known_at:
            continue
        if point.scope != data.scope or point.currency != data.scope.binding.scope.currency:
            raise ValueError("Equity scope mismatch")
        prior = visible.get(point.sequence)
        if prior is not None:
            left = prior.model_dump(exclude={"received_at"})
            right = point.model_dump(exclude={"received_at"})
            if left != right:
                raise ValueError("Conflicting equity point")
            if point.received_at >= prior.received_at:
                continue
        visible[point.sequence] = point
    points = tuple(visible[k] for k in sorted(visible))
    if not points or points[0].event_at != data.opened_at:
        raise ValueError("Missing account opening")
    if data.observed_at - points[-1].event_at >= timedelta(seconds=data.max_equity_age_seconds):
        raise ValueError("Stale equity")
    prior_at = points[0].event_at
    for i, point in enumerate(points, 1):
        if point.sequence != i or point.event_at < prior_at:
            raise ValueError("Gap or noncausal sequence")
        prior_at = point.event_at
    return points


def _drawdown(
    check: DrawdownCheck,
    data: EvaluationInput,
    effective_from: datetime,
) -> tuple[Outcome, str]:
    points = _ordered_equity(data)
    if points[-1].event_at < effective_from:
        return "unknown", "missing_current_revision_equity"
    clock = check.reset
    zone = None
    if clock is not None:
        if clock.gap != "reject":
            return "unsupported", "external_reset_checkpoint"
        if clock.basis == "fixed_utc":
            zone = pinned_zone("UTC")
        else:
            assert clock.tzdata_revision is not None
            zone = pinned_zone(clock.zone, tzdata_version=clock.tzdata_revision)
    _, anchor = _point_metrics(points[0], check)
    initial_balance = points[0].gross_balance
    previous_stamp = None
    previous_fees = Decimal(0)
    breached = False
    for item in points:
        stamp = _current_reset(clock, zone, item.event_at) if clock and zone else None
        if (
            clock
            and zone
            and stamp is not None
            and previous_stamp is not None
            and stamp != previous_stamp
        ):
            preceding = _reset_schedule(
                clock, zone, stamp.astimezone(zone).date() - timedelta(days=1)
            )
            if item.event_at != stamp or previous_stamp != preceding:
                return "unknown", "missing_reset_snapshot"
        if check.fees == "net":
            if item.fees is None or item.fees < previous_fees:
                return "unknown", "invalid_fee_history"
            previous_fees = item.fees
        value, anchor_value = _point_metrics(item, check)
        reset = previous_stamp is not None and stamp != previous_stamp
        if check.period == "daily" and reset:
            anchor = anchor_value
        elif check.tracking == "intraday" or (check.tracking == "end_of_day" and reset):
            anchor = max(anchor, anchor_value)
        if isinstance(check.limit, Money):
            if check.limit.currency != data.scope.binding.scope.currency:
                return "unknown", "drawdown_currency_mismatch"
            threshold = Fraction(check.limit.amount)
        else:
            denominator = (
                anchor
                if check.limit.denominator == "anchor"
                else (Fraction(initial_balance) if initial_balance is not None else Fraction(0))
            )
            if denominator <= 0:
                return "unknown", "invalid_drawdown_denominator"
            threshold = denominator * Fraction(check.limit.fraction)
        if item.event_at >= effective_from:
            breached |= COMPARATORS[check.breach_when](max(Fraction(0), anchor - value), threshold)
        previous_stamp = stamp
    if clock and zone and previous_stamp != _current_reset(clock, zone, data.observed_at):
        return "unknown", "missing_reset_snapshot"
    return _result(breached, "drawdown")


def _measurement(
    check: MeasurementCheck, data: EvaluationInput, opening: Decimal | None
) -> tuple[Outcome, str]:
    currency: str | None
    if check.topic in {"trade_risk", "day_risk", "idea_risk", "portfolio_risk"}:
        groups = [
            group
            for group in data.exposures
            if group.metric == check.topic
            and group.group == check.target
            and group.scope == data.scope
            and group.complete
            and group.observed_at == data.observed_at
            and _visible(group.observed_at, group.received_at, group.fresh_until, data)
        ]
        if len(groups) != 1:
            return "unknown", "exposure_group_missing_or_conflict"
        group = groups[0]
        unit, currency = "cash", group.currency
        measured = sum((Fraction(m.cash.amount) for m in group.members), Fraction(0))
    else:
        matches = [
            x
            for x in data.measurements
            if x.scope == data.scope
            and x.topic == check.topic
            and x.target == check.target
            and _visible(x.observed_at, x.received_at, x.fresh_until, data)
        ]
        if len(matches) != 1:
            return "unknown", "measurement_missing_or_conflict"
        fact = matches[0]
        unit, currency, measured = fact.unit, fact.currency, Fraction(fact.value)
    if isinstance(check.limit, Rate):
        initial = opening if opening is not None else _ordered_equity(data)[0].gross_balance
        if initial is None or initial <= 0 or unit != "cash":
            return "unknown", "measurement_denominator_missing"
        bound = Fraction(initial) * Fraction(check.limit.fraction)
    else:
        if check.limit.unit != unit:
            return "unknown", "measurement_unit_mismatch"
        if isinstance(check.limit, Money) and check.limit.currency != currency:
            return "unknown", "measurement_currency_mismatch"
        bound = Fraction(
            check.limit.amount if isinstance(check.limit, Money | Lots) else check.limit.count,
        )
    if currency is not None and currency != data.scope.binding.scope.currency:
        return "unknown", "measurement_currency_mismatch"
    return _result(COMPARATORS[check.breach_when](measured, bound), "measurement")


def _cycle(cycle_id: str, data: EvaluationInput) -> CycleEvidence | None:
    matches = [
        cycle
        for cycle in data.cycles
        if cycle.scope == data.scope
        and cycle.cycle == cycle_id
        and cycle.currency == data.scope.binding.scope.currency
        and cycle.complete
        and cycle.opened_at <= cycle.through
        and _visible(cycle.through, cycle.received_at, cycle.fresh_until, data)
    ]
    if len(matches) != 1:
        return None
    cycle = matches[0]
    closes = tuple(day.closes_at for day in cycle.completed_days)
    if tuple(sorted(set(closes))) != closes or any(
        not cycle.opened_at < at <= cycle.through for at in closes
    ):
        return None
    return cycle


def _qualifying_days(check: QualifyingDaysCheck, data: EvaluationInput) -> tuple[Outcome, str]:
    cycle = _cycle(check.cycle, data)
    if cycle is None or check.daily_profit.currency != data.scope.binding.scope.currency:
        return "unknown", "cycle_missing_or_conflict"
    qualifies = COMPARATORS[check.qualifies_when]
    days = sum(
        qualifies(Fraction(day.net_profit), Fraction(check.daily_profit.amount))
        for day in cycle.completed_days
    )
    if days < check.minimum_days:
        return "pending", "qualifying_days_pending"
    return "pass", "qualifying_days_clear"


def _consistency(check: ConsistencyCheck, data: EvaluationInput) -> tuple[Outcome, str]:
    cycle = _cycle(check.cycle, data)
    if cycle is None:
        return "unknown", "cycle_missing_or_conflict"
    profits = tuple(Fraction(day.net_profit) for day in cycle.completed_days)
    positive = tuple(p for p in profits if p > 0)
    denominator = sum(positive if check.limit.denominator == "positive_days" else profits)
    if not positive or denominator <= 0:
        return "unknown", "consistency_denominator_missing"
    return _result(
        COMPARATORS[check.breach_when](max(positive), denominator * Fraction(check.limit.fraction)),
        "consistency",
    )


def _permission(check: PermissionCheck, data: EvaluationInput) -> tuple[Outcome, str]:
    matches = [
        x
        for x in data.behaviors
        if x.scope == data.scope
        and x.behavior == check.behavior
        and x.target == check.target
        and _visible(x.observed_at, x.received_at, x.fresh_until, data)
    ]
    if len(matches) != 1:
        return "unknown", "behavior_missing_or_conflict"
    return _result(matches[0].occurs and not check.allowed, "permission")


def _news(check: NewsCheck, data: EvaluationInput) -> tuple[Outcome, str]:
    at = data.observed_at
    window = check.window
    earliest = at - timedelta(seconds=window.after_seconds)
    latest = at + timedelta(seconds=window.before_seconds)
    matches = [
        x
        for x in data.news
        if x.scope == data.scope
        and x.calendar == check.calendar
        and x.target == check.target
        and x.event == window.event
        and x.complete
        and x.received_at <= data.known_at < x.fresh_until
        and x.coverage.covers(earliest)
        and x.coverage.covers(latest)
    ]
    if len(matches) != 1:
        return "unknown", "calendar_missing_or_conflict"
    news = matches[0]
    if news.action not in window.applies_to:
        return "not_applicable", "action_outside_window"
    if len(set(news.event_times)) != len(news.event_times) or any(
        not news.coverage.covers(x) for x in news.event_times
    ):
        return "unknown", "calendar_evidence_invalid"
    start = ge if window.start_included else gt
    end = le if window.end_included else lt
    # The check is a restriction on the action around the scheduled event.
    return _result(
        any(
            start(at, event - timedelta(seconds=window.before_seconds))
            and end(at, event + timedelta(seconds=window.after_seconds))
            for event in news.event_times
        ),
        "news",
    )


def _rule(
    rule: PolicyRule, data: EvaluationInput, effective_from: datetime, opening: Decimal | None
) -> tuple[Outcome, str]:
    claim = rule.claim
    if claim.state in {"disabled", "not_applicable"}:
        return "not_applicable", claim.state
    if claim.state == "unsupported":
        return "unsupported", "capability_unavailable"
    check = claim.check
    try:
        match check:
            case DrawdownCheck():
                return _drawdown(check, data, effective_from)
            case MeasurementCheck():
                return _measurement(check, data, opening)
            case ConsistencyCheck():
                return _consistency(check, data)
            case QualifyingDaysCheck():
                return _qualifying_days(check, data)
            case PermissionCheck():
                return _permission(check, data)
            case NewsCheck():
                return _news(check, data)
    except ValueError, OverflowError, ZoneInfoNotFoundError:
        return "unknown", "invalid_or_incomplete_observations"
    return "unknown", "mandatory_semantics_unknown"


def evaluate(
    policy: ResolvedPolicy,
    supplied: EvaluationInput,
    *,
    checkpoint_outcomes: Mapping[str, bool] | None = None,
    opening: Decimal | None = None,
) -> PolicyEvaluation:
    """Assess a policy snapshot without ever authorizing an order."""
    data = EvaluationInput.model_validate(supplied)
    proof = record_digest(data)
    effective_from = policy.effective_from or data.opened_at
    assessments = []
    valid = (
        policy.status == "resolved"
        and policy.manifest is not None
        and len({r.requirement.rule_id for r in policy.provider}) == len(policy.provider)
        and all(rule.provenance != "internal_limit" for rule in policy.provider)
        and all(rule.provenance == "internal_limit" for rule in policy.internal)
        and policy.manifest.scope == data.scope
        and policy.manifest.effective.covers(data.observed_at)
        and effective_from <= data.observed_at
        and data.scope.binding.purchased_at <= data.opened_at <= data.observed_at <= data.known_at
    )
    if valid and policy.manifest is not None:
        expected = policy.manifest.requirements
        provider = {r.requirement.rule_id: r for r in policy.provider}
        extra = sorted(provider.keys() - {r.rule_id for r in expected})
        for rule_id in extra:
            assessments.append(
                Assessment(
                    schema_version=1,
                    rule_id=rule_id,
                    origin=provider[rule_id].provenance,
                    capability_version=1,
                    outcome="unknown",
                    provider_consequence=None,
                    evidence_digest=proof,
                    reason="unexpected_provider_rule",
                )
            )
        for requirement in expected:
            candidate = provider.get(requirement.rule_id)
            if candidate is None or candidate.requirement != requirement:
                assessments.append(
                    Assessment(
                        schema_version=1,
                        rule_id=requirement.rule_id,
                        origin="missing",
                        capability_version=1,
                        outcome="unknown",
                        provider_consequence=None,
                        evidence_digest=proof,
                        reason="missing_mandatory_rule",
                    )
                )
            else:
                assessments.append(
                    _assess(candidate, data, proof, effective_from, checkpoint_outcomes, opening)
                )
        assessments.extend(
            _assess(r, data, proof, effective_from, checkpoint_outcomes, opening)
            for r in policy.internal
        )
    else:
        assessments.append(
            Assessment(
                schema_version=1,
                rule_id="policy",
                origin="missing",
                capability_version=1,
                outcome="unknown",
                provider_consequence=None,
                evidence_digest=proof,
                reason="unverified_policy_or_scope",
            )
        )
    return PolicyEvaluation(
        schema_version=1,
        scope=data.scope,
        observed_at=data.observed_at,
        known_at=data.known_at,
        policy_digest=policy.revision_digest,
        input_digest=proof,
        assessments=tuple(assessments),
        blocks_new_risk=any(a.outcome in {"breach", "unknown", "unsupported"} for a in assessments),
        protective_authority="independent",
        authorizes_new_risk=False,
    )


def _assess(
    rule: PolicyRule,
    data: EvaluationInput,
    proof: str,
    effective_from: datetime,
    checkpoint_outcomes: Mapping[str, bool] | None,
    opening: Decimal | None,
) -> Assessment:
    outcome: Outcome
    if checkpoint_outcomes is not None and isinstance(rule.claim.check, DrawdownCheck):
        breached = checkpoint_outcomes.get(record_digest(rule))
        if breached is None:
            outcome, reason = "unknown", "checkpoint_rule_absent"
        else:
            outcome, reason = _result(breached, "checkpoint_drawdown")
    else:
        outcome, reason = _rule(rule, data, effective_from, opening)
    consequence = rule.claim.provider_consequence
    qualification = rule.requirement.rule_type in {"profit_target", "qualifying_days", "payout"}
    if outcome == "breach" and (
        qualification
        or (rule.requirement.rule_type == "consistency" and consequence in {None, "none"})
    ):
        outcome, reason = "pending", "qualification_pending"
    if outcome == "pending":
        consequence = None
    check = rule.claim.check
    return Assessment(
        schema_version=1,
        rule_id=rule.requirement.rule_id,
        origin=rule.provenance,
        capability_version=CAPABILITIES.get(check.type, 1) if check else 1,
        outcome=outcome,
        provider_consequence=consequence,
        evidence_digest=sha256(
            (record_digest(rule) + proof + effective_from.isoformat()).encode("ascii")
        ).hexdigest(),
        reason=reason,
    )


def evaluate_at(store: PolicyStore, data: EvaluationInput) -> PolicyEvaluation:
    data = EvaluationInput.model_validate(data)
    policy = store.resolve_at(data.scope, effective=data.observed_at, known=data.known_at)
    return evaluate(policy, data)
