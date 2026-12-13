"""Verify synthetic exposure, discrete strategy compatibility and integrated admission."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256

from ..contracts.accounts import SessionLease
from ..contracts.execution import OrderIntent
from ..contracts.identity import SessionIdentity
from ..contracts.policy_integration import (
    AdmissionProof,
    Checkpoint,
    CompatibilityResult,
    Enrollment,
    EvidenceFrame,
    ExposureFeed,
    ExposureMember,
    PolicyAdmission,
    StrategyProfile,
)
from ..contracts.risk import BudgetConfig
from ..contracts.rule_evidence import record_digest
from ..contracts.rule_policy import (
    BehaviorFact,
    CycleEvidence,
    GroupedExposure,
    MeasuredValue,
    MeasurementCheck,
    Money,
    NewsCheck,
    NewsEvidence,
    RiskMetric,
)
from ..contracts.rule_policy import ExposureMember as PolicyExposureMember
from ..contracts.types import decode_contract, exact_decimal
from ..rule_evidence.evaluate import evaluate
from .authorization import Authorization, authorize
from .checkpoints import Projection, legacy_result
from .exposure_index import (
    account_exposure,
    internal_members,
    portfolio_exposure,
    reconciliation_pending,
)
from .integration_store import get
from .ledger import CandidateLedger
from .sizing import money_from_units


@dataclass(frozen=True, slots=True)
class PairedExposure:
    digests: tuple[str, str]
    members: tuple[ExposureMember, ...]
    as_of: datetime
    expires_at: datetime
    day_boundary: datetime | None
    day_loss: Decimal | None

    @property
    def external(self) -> Decimal:
        return sum((m.risk for m in self.members if m.kind == "position"), Decimal(0))


def paired_exposure(
    db: sqlite3.Connection,
    key: str,
    enrollment: Enrollment,
    session: SessionIdentity,
    at: datetime,
) -> PairedExposure | None:
    refs = dict(
        (row[0], row[1])
        for row in db.execute(
            "SELECT feed,digest FROM integration_feeds WHERE account=?",
            (key,),
        )
    )
    if set(refs) != {"registry", "reconciliation"}:
        return None
    registry, reconciliation = refs["registry"], refs["reconciliation"]
    a, b = get(db, registry, ExposureFeed), get(db, reconciliation, ExposureFeed)
    if a is None or b is None or a.authority == b.authority or a.feed == b.feed:
        return None
    if any(
        feed.scope != enrollment.scope
        or feed.session != session
        or feed.venue != enrollment.venue
        or feed.units != enrollment.units
        or not feed.complete
        or not feed.received_at <= at < feed.expires_at
        for feed in (a, b)
    ) or (a.sequence, a.as_of, a.day_boundary, a.day_loss_charged) != (
        b.sequence,
        b.as_of,
        b.day_boundary,
        b.day_loss_charged,
    ):
        return None
    members = tuple(sorted(a.members, key=lambda item: item.obligation))
    if members != tuple(sorted(b.members, key=lambda item: item.obligation)):
        return None

    liabilities = {}
    stored_ids = set()
    internal = {item.obligation: item for item in internal_members(db, key)}
    expected_groups = {}
    for row in db.execute(
        """SELECT r.intent,r.reserved,r.committed,i.payload,p.payload FROM reservations r JOIN intents i
           ON i.account=r.account AND i.id=r.intent
           LEFT JOIN policy_admission_proofs p ON p.account=r.account AND p.intent=r.intent
           WHERE r.account=?""",
        (key,),
    ):
        stored_ids.add(row[0])
        cash = exact_decimal(row[1]) + exact_decimal(row[2])
        if cash > 0:
            intent = decode_contract(OrderIntent, row[3])
            if row[0] in internal:
                expected_groups[row[0]] = internal[row[0]].group
            elif row[4] is not None:
                proof = decode_contract(AdmissionProof, row[4])
                profile = get(db, proof.selected_profile, StrategyProfile)
                if profile is None:
                    return None
                expected_groups[row[0]] = profile.group
            liabilities[row[0]] = (
                intent.instrument_id,
                "long" if intent.side == "buy" else "short",
                intent.quantity,
                cash,
            )
    reported = {
        m.obligation: (m.instrument_id, m.side, m.quantity, m.risk)
        for m in members
        if m.kind == "reservation"
    }
    if any(
        item.kind == "reservation"
        and item.obligation in expected_groups
        and item.group != expected_groups[item.obligation]
        for item in members
    ):
        return None
    local_only = tuple(item for intent, item in internal.items() if intent not in reported)
    local = {
        item.obligation: (item.instrument_id, item.side, item.quantity, item.risk)
        for item in local_only
    }
    if reported | local != liabilities or any(
        m.kind == "position" and (m.obligation in stored_ids or m.origin_intent is not None)
        for m in members
    ):
        return None
    return PairedExposure(
        (registry, reconciliation),
        (*members, *local_only),
        a.as_of,
        min(a.expires_at, b.expires_at),
        a.day_boundary,
        a.day_loss_charged,
    )


def _portfolio_external(
    db: sqlite3.Connection,
    portfolio_id: str,
    own: str,
    exposure: PairedExposure,
    currency: str,
    at: datetime,
) -> tuple[Decimal, datetime, tuple[ExposureMember, ...], str] | None:
    external, expiry = exposure.external, exposure.expires_at
    members = list(exposure.members)
    references = [*exposure.digests]
    overlays = [record_digest(item) for item in internal_members(db, own)]
    for (key,) in db.execute(
        "SELECT id FROM accounts WHERE portfolio_id=? AND id<>? ORDER BY id", (portfolio_id, own)
    ):
        row = db.execute(
            "SELECT digest FROM integration_enrollments WHERE account=?", (key,)
        ).fetchone()
        enrolled = get(db, row[0], Enrollment) if row else None
        lease = CandidateLedger._lease(db, key)
        profile = CandidateLedger._profile(db, key)
        if (
            enrolled is None
            or lease is None
            or lease[1]
            or not lease[0].issued_at <= at < lease[0].claim.expires_at
            or profile is None
            or record_digest(profile) != enrolled.registry_profile_digest
            or enrolled.scope.binding.scope.currency != currency
            or not enrolled.effective.covers(at)
        ):
            return None
        paired = paired_exposure(db, key, enrolled, lease[0].session, at)
        if paired is None or paired.as_of != exposure.as_of:
            return None
        external += paired.external
        expiry = min(expiry, paired.expires_at, lease[0].claim.expires_at)
        references.extend(paired.digests)
        overlays.extend(record_digest(item) for item in internal_members(db, key))
        for item in paired.members:
            identity = sha256((key + "|" + item.obligation).encode("ascii")).hexdigest()
            members.append(item.model_copy(update={"obligation": identity}))
    return (
        external,
        expiry,
        tuple(members),
        sha256("".join((*references, *overlays)).encode("ascii")).hexdigest(),
    )


def _grouped(
    template: EvidenceFrame,
    projection: Projection,
    own: PairedExposure,
    peers: tuple[ExposureMember, ...],
    instrument_totals: tuple[int, Decimal],
    verified_day: datetime | None,
    new: ExposureMember,
    at: datetime,
    expires: datetime,
    reference: str,
) -> tuple[tuple[GroupedExposure, ...], tuple[MeasuredValue, ...]]:
    scope = template.facts.scope
    currency = scope.binding.scope.currency
    measurements = [
        m for m in template.facts.measurements if m.topic not in {"lots", "contracts", "positions"}
    ]
    exposure_groups = {}
    candidate_marks = (*own.members, new)
    for rule in (*projection.policy.provider, *projection.policy.internal):
        check = rule.claim.check
        if not isinstance(check, MeasurementCheck):
            continue
        metric: RiskMetric
        members: tuple[ExposureMember, ...]
        if check.topic == "trade_risk":
            if check.target != new.group:
                continue
            metric, members = "trade_risk", (new,)
        elif check.topic == "idea_risk":
            metric, members = (
                "idea_risk",
                tuple(m for m in candidate_marks if m.group == check.target),
            )
        elif check.topic == "portfolio_risk":
            metric, members = "portfolio_risk", (*peers, new)
        elif check.topic == "day_risk":
            metric, members = "day_risk", candidate_marks
            if (
                own.day_loss is None
                or own.day_boundary is None
                or own.day_boundary != verified_day
                or not own.day_boundary <= own.as_of
            ):
                continue
            day = ExposureMember(
                schema_version=1,
                obligation="verified-day-liability",
                kind="position",
                group=check.target,
                instrument_id=new.instrument_id,
                side=new.side,
                quantity=Decimal(1),
                risk=own.day_loss,
            )
            members = (*members, day)
        elif check.topic in {"lots", "contracts", "positions"}:
            if (
                check.target != new.instrument_id
                or (check.topic != "positions" and check.topic != projection.enrollment.units)
                or any(m.topic == check.topic and m.target == check.target for m in measurements)
            ):
                continue
            count, quantity = instrument_totals
            matching = tuple(m for m in own.members if m.instrument_id == check.target)
            if (count, quantity) != (
                len(matching),
                sum((m.quantity for m in matching), Decimal(0)),
            ):
                raise ValueError("Instrument aggregate does not match verified membership")
            amount = Decimal(count + 1) if check.topic == "positions" else quantity + new.quantity
            measurements.append(
                MeasuredValue(
                    schema_version=1,
                    scope=scope,
                    topic=check.topic,
                    target=check.target,
                    unit=check.topic,
                    currency=None,
                    value=amount,
                    events_digest=reference,
                    observed_at=at,
                    received_at=at,
                    fresh_until=expires,
                )
            )
            continue
        else:
            continue
        recognized = tuple(
            PolicyExposureMember(
                schema_version=1,
                obligation=member.obligation,
                group=check.target,
                cash=Money(schema_version=1, unit="cash", currency=currency, amount=member.risk),
                attribution_digest=record_digest(member),
            )
            for member in members
        )
        if len({item.obligation for item in recognized}) != len(recognized):
            raise ValueError("Grouped exposures are not unique")
        exposure_groups[(metric, check.target)] = GroupedExposure(
            schema_version=1,
            scope=scope,
            metric=metric,
            group=check.target,
            currency=currency,
            observed_at=at,
            received_at=at,
            fresh_until=expires,
            complete=True,
            membership_digest=reference,
            members=recognized,
        )
    return tuple(exposure_groups.values()), tuple(measurements)


@dataclass(frozen=True, slots=True)
class IntegratedPlan:
    authorization: Authorization | None
    proof: AdmissionProof | None
    compatibility: CompatibilityResult
    portfolio_external: Decimal | None = None

    @property
    def reason(self) -> str:
        return self.compatibility.reason


def insufficient(
    reason: str,
    *,
    rejected: bool = False,
    headroom: Decimal = Decimal(0),
) -> IntegratedPlan:
    return IntegratedPlan(
        None,
        None,
        CompatibilityResult(
            schema_version=1,
            outcome="reject" if rejected else "unknown",
            reason=reason,
            selected_profile=None,
            quantity=None,
            stressed_drawdown=None,
            current_headroom=headroom,
            per_order_stop_risk=None,
            expires_at=None,
            authorizes_dispatch=False,
        ),
    )


def _profiles(
    db: sqlite3.Connection,
    enrollment: Enrollment,
    admission: PolicyAdmission,
    instrument: str,
    at: datetime,
    headroom: Decimal,
) -> tuple[tuple[str, StrategyProfile], ...] | None:
    request = admission.request
    config = record_digest(request.sizing)
    choices = []
    quantities = set()
    dated = True
    for digest in admission.profiles:
        profile = get(db, digest, StrategyProfile)
        if (
            profile is None
            or profile.scope != enrollment.scope
            or profile.strategy != request.signal.strategy
            or profile.instrument_digest != instrument
            or profile.venue != enrollment.venue
            or profile.units != enrollment.units
            or profile.group != admission.group
            or profile.config_digest != config
        ):
            return None
        if profile.quantity in quantities:
            return None
        quantities.add(profile.quantity)
        if not profile.valid.covers(at):
            dated = False
            continue
        if (
            profile.quantity <= min(admission.desired_quantity, request.sizing.max_quantity)
            and profile.stress_drawdown_cash <= headroom
            and request.snapshot.available_margin is not None
            and profile.margin_required <= request.snapshot.available_margin
            and request.sizing.round_trip_fee_per_lot <= profile.fee_per_unit_bound
            and request.sizing.slippage_buffer <= profile.slippage_bound
        ):
            choices.append((digest, profile))
    if not choices and not dated:
        return None
    return tuple(sorted(choices, key=lambda item: (-item[1].quantity, item[0])))


@dataclass(frozen=True, slots=True)
class ExposureContext:
    own: PairedExposure
    source_obligations: frozenset[str]
    instruments: tuple[tuple[str, int, Decimal], ...]
    portfolio_external: Decimal
    portfolio_expiry: datetime
    portfolio_members: tuple[ExposureMember, ...]
    digest: str
    needs_members: bool


def exposure_context(
    db: sqlite3.Connection,
    key: str,
    enrollment: Enrollment,
    projection: Projection,
    checkpoint: Checkpoint,
    budget: BudgetConfig,
    at: datetime,
) -> tuple[ExposureContext | None, str]:
    indexed = account_exposure(db, key, enrollment, budget.session, at)
    unavailable = (
        "reconciliation_pending"
        if reconciliation_pending(db, budget.portfolio_id, at)
        else "exposure_unreconciled"
    )
    if indexed is None or indexed.source.as_of != checkpoint.latest.observation.event_at:
        return None, unavailable
    local = internal_members(db, key)
    exposure = PairedExposure(
        indexed.refs,
        (*sorted(indexed.source.members, key=lambda item: item.obligation), *local),
        indexed.source.as_of,
        indexed.ends,
        indexed.source.day_boundary,
        indexed.source.day_loss_charged,
    )
    needs_members = any(
        isinstance(rule.claim.check, MeasurementCheck)
        and rule.claim.check.topic == "portfolio_risk"
        for rule in (*projection.policy.provider, *projection.policy.internal)
    )
    portfolio = portfolio_exposure(
        db,
        budget.portfolio_id,
        key,
        at,
        exposure.as_of,
        budget.currency,
        need_members=needs_members,
    )
    if portfolio is None:
        return None, unavailable
    extra_risk, expiry, members, digest = portfolio
    instruments = {
        label: (int(count), exact_decimal(quantity))
        for label, count, quantity in db.execute(
            """SELECT label,count,quantity FROM verified_exposure_groups
               WHERE account=? AND kind='instrument'""",
            (key,),
        )
    }
    for item in local:
        count, quantity = instruments.get(item.instrument_id, (0, Decimal(0)))
        instruments[item.instrument_id] = count + 1, quantity + item.quantity
    return ExposureContext(
        exposure,
        frozenset(item.obligation for item in indexed.source.members),
        tuple((label, count, quantity) for label, (count, quantity) in sorted(instruments.items())),
        extra_risk,
        expiry,
        members,
        digest,
        needs_members,
    ), "verified_exposure"


def authorize_integrated(
    db: sqlite3.Connection,
    key: str,
    admission: PolicyAdmission,
    enrollment: Enrollment,
    projection: Projection,
    checkpoint: Checkpoint,
    budget: BudgetConfig,
    account_used: Decimal,
    portfolio_used: Decimal,
    at: datetime,
    lease: SessionLease,
    deadline: datetime,
    *,
    context: ExposureContext | None = None,
    checkpoint_digest: str | None = None,
) -> IntegratedPlan:
    request = admission.request
    mark = checkpoint.latest.observation
    instrument = record_digest(request.sizing.instrument)
    closing = min(
        deadline,
        lease.claim.expires_at,
        mark.event_at + timedelta(seconds=enrollment.equity_age_seconds),
        mark.event_at + timedelta(seconds=request.rule.max_age_seconds),
        checkpoint.next_boundary_before or deadline,
    )
    if (
        checkpoint.latest.session != request.session
        or checkpoint.known_at > at
        or not mark.event_at <= at < closing
        or request.rule != enrollment.legacy_rule
        or request.binding != enrollment.legacy_binding
        or request.snapshot.observed_at != mark.event_at
        or mark.gross_balance is None
        or mark.fees is None
        or mark.floating_pnl is None
        or request.snapshot.balance != mark.gross_balance - mark.fees
        or request.snapshot.equity != mark.gross_balance - mark.fees + mark.floating_pnl
    ):
        return insufficient("checkpoint_not_current")
    if (
        admission.checkpoint != (checkpoint_digest or record_digest(checkpoint))
        or admission.policy != checkpoint.policy_digest
    ):
        return insufficient("admission_predecessor_changed")
    frame = get(db, admission.frame, EvidenceFrame)
    if (
        frame is None
        or frame.facts.scope != enrollment.scope
        or frame.instrument_digest != instrument
        or frame.session != request.session
        or frame.facts.observed_at != mark.event_at
        or not frame.facts.known_at <= at < frame.expires_at
    ):
        return insufficient("unverified_operational_evidence")
    if context is None:
        indexed = account_exposure(db, key, enrollment, request.session, at)
        unavailable = (
            "reconciliation_pending"
            if reconciliation_pending(db, budget.portfolio_id, at)
            else "exposure_unreconciled"
        )
        if indexed is None or indexed.source.as_of != mark.event_at:
            return insufficient(unavailable)
        local = internal_members(db, key)
        if any(item.obligation == request.intent_id for item in indexed.source.members):
            return insufficient("exposure_membership_conflict")
        exposure = PairedExposure(
            indexed.refs,
            (*sorted(indexed.source.members, key=lambda item: item.obligation), *local),
            indexed.source.as_of,
            indexed.ends,
            indexed.source.day_boundary,
            indexed.source.day_loss_charged,
        )
        if exposure.digests != (admission.registry, admission.reconciliation):
            return insufficient("exposure_predecessor_changed")
        needs_members = any(
            isinstance(rule.claim.check, MeasurementCheck)
            and rule.claim.check.topic == "portfolio_risk"
            for rule in (*projection.policy.provider, *projection.policy.internal)
        )
        portfolio = portfolio_exposure(
            db,
            budget.portfolio_id,
            key,
            at,
            exposure.as_of,
            budget.currency,
            need_members=needs_members,
        )
        if portfolio is None:
            return insufficient(unavailable)
        extra_risk, portfolio_expiry, members, exposure_digest = portfolio
    else:
        exposure = context.own
        if request.intent_id in context.source_obligations:
            return insufficient("exposure_membership_conflict")
        if exposure.digests != (admission.registry, admission.reconciliation):
            return insufficient("exposure_predecessor_changed")
        extra_risk = context.portfolio_external
        portfolio_expiry = context.portfolio_expiry
        members = context.portfolio_members
        exposure_digest = context.digest
        needs_members = context.needs_members
    deadline = min(closing, frame.expires_at, exposure.expires_at, portfolio_expiry)
    facts: tuple[MeasuredValue | BehaviorFact | CycleEvidence | NewsEvidence, ...] = (
        *frame.facts.measurements,
        *frame.facts.behaviors,
        *frame.facts.cycles,
        *frame.facts.news,
    )
    for fact in facts:
        deadline = min(deadline, fact.fresh_until)
        if fact.received_at > at:
            deadline = min(deadline, fact.received_at)
    for rule in (*projection.policy.provider, *projection.policy.internal):
        check = rule.claim.check
        if not isinstance(check, NewsCheck):
            continue
        before = timedelta(seconds=check.window.before_seconds)
        after = timedelta(seconds=check.window.after_seconds)
        for news in frame.facts.news:
            if (news.calendar, news.target, news.event) != (
                check.calendar,
                check.target,
                check.window.event,
            ):
                continue
            boundaries = (
                news.coverage.start + after,
                *((news.coverage.end - before,) if news.coverage.end is not None else ()),
                *(event - before for event in news.event_times),
                *(event + after for event in news.event_times),
            )
            for edge in boundaries:
                if edge >= at:
                    deadline = min(deadline, edge if edge > at else at + timedelta(microseconds=1))
    if deadline <= at:
        return insufficient("unverified_operational_evidence")
    if request.snapshot.available_margin is None:
        return insufficient("margin_unverified")
    account_used += exposure.external
    portfolio_used += extra_risk
    drawdown_limits = []
    states = (*checkpoint.policies, checkpoint.legacy_daily, checkpoint.legacy_overall)
    for state in states:
        if state is not None:
            headroom = state.allowance - state.loss - account_used
            if state.equality_breaches:
                headroom -= money_from_units(1)
            drawdown_limits.append(headroom)
    if not drawdown_limits:
        return insufficient("drawdown_headroom_unverified")
    headroom = max(Decimal(0), min(drawdown_limits))
    order_ceiling = min(
        headroom,
        budget.account_limit - account_used,
        budget.portfolio_limit - portfolio_used,
        request.risk_ceiling,
    )
    if order_ceiling <= 0:
        return insufficient("strictest_policy_headroom", rejected=True, headroom=headroom)
    choices = _profiles(db, enrollment, admission, instrument, at, headroom)
    if choices is None:
        return insufficient("unverified_strategy_profiles", headroom=headroom)
    if not choices:
        return insufficient("no_validated_profile_fits", rejected=True, headroom=headroom)
    daily_marks = {
        state.day_start
        for state in (*checkpoint.policies, checkpoint.legacy_daily)
        if state is not None and state.day_start is not None
    }
    verified_day = next(iter(daily_marks)) if len(daily_marks) == 1 else None
    if context is None:
        counts = db.execute(
            """SELECT count,quantity FROM verified_exposure_groups
               WHERE account=? AND kind='instrument' AND label=?""",
            (key, request.signal.instrument_id),
        ).fetchone()
        count, quantity = (int(counts[0]), exact_decimal(counts[1])) if counts else (0, Decimal(0))
        additions = tuple(
            item for item in local if item.instrument_id == request.signal.instrument_id
        )
        instrument_totals = (
            count + len(additions),
            quantity + sum((item.quantity for item in additions), Decimal(0)),
        )
    else:
        instrument_totals = next(
            (
                (count, quantity)
                for label, count, quantity in context.instruments
                if label == request.signal.instrument_id
            ),
            (0, Decimal(0)),
        )
    for digest, profile in choices:
        bound = min(deadline, profile.valid.end or deadline)
        sized = request.model_copy(
            update={
                "sizing": request.sizing.model_copy(update={"max_quantity": profile.quantity}),
                "risk_ceiling": min(order_ceiling, profile.per_order_loss_bound),
            }
        )
        result = authorize(
            sized,
            budget,
            account_used,
            portfolio_used,
            at,
            authority_until=bound,
            checkpoint_firm=(legacy_result(checkpoint), mark.event_at),
        )
        if result.commit is None:
            if result.reason != "headroom":
                return insufficient(result.reason, headroom=headroom)
            continue
        if result.commit.intent.quantity != profile.quantity:
            continue
        allowance = result.commit.reservation.reserved_amount
        candidate = ExposureMember(
            schema_version=1,
            obligation=request.intent_id,
            kind="reservation",
            group=profile.group,
            instrument_id=request.signal.instrument_id,
            side="long" if request.signal.side == "buy" else "short",
            quantity=profile.quantity,
            risk=allowance,
        )
        try:
            groups, measurements = _grouped(
                frame,
                projection,
                exposure,
                members,
                instrument_totals,
                verified_day,
                candidate,
                at,
                bound,
                exposure_digest,
            )
        except ValueError:
            return insufficient("mandatory_policy_unknown", headroom=headroom)
        evaluation = evaluate(
            projection.policy,
            frame.facts.model_copy(
                update={
                    "observed_at": at,
                    "known_at": at,
                    "opened_at": enrollment.legacy_binding.opened_at,
                    "exposures": groups,
                    "measurements": measurements,
                }
            ),
            checkpoint_outcomes={
                d.rule_key: d.breached_at is not None for d in checkpoint.policies
            },
            opening=checkpoint.opening_balance,
        )
        if any(a.outcome in {"unknown", "unsupported"} for a in evaluation.assessments):
            return insufficient("mandatory_policy_unknown", headroom=headroom)
        if evaluation.blocks_new_risk:
            if any(
                a.outcome == "breach" and a.reason in {"permission_breach", "news_breach"}
                for a in evaluation.assessments
            ):
                return insufficient(
                    "strategy_behavior_prohibited", rejected=True, headroom=headroom
                )
            continue
        proof = AdmissionProof(
            schema_version=1,
            request_digest=record_digest(admission),
            policy=checkpoint.policy_digest,
            policy_approval=checkpoint.policy_approval_digest,
            legacy_approval=record_digest(request.approval),
            checkpoint=admission.checkpoint,
            equity_event=checkpoint.event_digest,
            registry=admission.registry,
            reconciliation=admission.reconciliation,
            frame=admission.frame,
            assessment=sha256(
                (record_digest(evaluation) + exposure_digest).encode("ascii")
            ).hexdigest(),
            selected_profile=digest,
            session=request.session,
            expires_at=result.commit.intent.expires_at,
            authorizes_dispatch=False,
        )
        return IntegratedPlan(
            result,
            proof,
            CompatibilityResult(
                schema_version=1,
                outcome="accept" if profile.quantity == admission.desired_quantity else "resize",
                reason="validated_discrete_profile",
                selected_profile=digest,
                quantity=profile.quantity,
                stressed_drawdown=profile.stress_drawdown_cash,
                current_headroom=headroom,
                per_order_stop_risk=allowance,
                expires_at=proof.expires_at,
                authorizes_dispatch=False,
            ),
            None if needs_members else extra_risk,
        )
    return insufficient("no_discrete_profile_satisfies_policy", rejected=True, headroom=headroom)
