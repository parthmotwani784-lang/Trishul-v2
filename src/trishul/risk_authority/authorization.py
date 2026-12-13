"""Build Phase 2 reservation records only from complete synthetic evidence."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Context, Decimal, localcontext
from hashlib import sha256
from typing import Literal

from ..contracts.decision import RiskDecision
from ..contracts.events import EventEnvelope, ReservationCommit
from ..contracts.execution import OrderIntent, RiskReservation
from ..contracts.policy_integration import AdmissionProof, PolicyAdmission
from ..contracts.risk import BudgetConfig, RiskRequest
from ..contracts.types import canonical_bytes, classify_window
from ..firm_intelligence import FirmEvaluation, evaluate
from .eligibility import matches_firm_finances
from .sizing import size_position

Reason = Literal[
    "clear",
    "invalid_evidence",
    "inconsistent_firm_finances",
    "scope_mismatch",
    "stale_evidence",
    "firm_unavailable",
    "firm_breach",
    "missing_metadata",
    "missing_conversion",
    "invalid_stop",
    "headroom",
]


@dataclass(frozen=True, slots=True)
class Authorization:
    commit: ReservationCommit | None
    reason: Reason


@dataclass(frozen=True, slots=True)
class PreparedRecords:
    admission: PolicyAdmission
    request_bytes: bytes
    request_digest: str
    decision: bytes
    reservation: bytes
    intent: bytes
    outbox: bytes
    proof: bytes

    @classmethod
    def encode(
        cls, admission: PolicyAdmission, commit: ReservationCommit, proof: AdmissionProof
    ) -> PreparedRecords:
        request_bytes = canonical_bytes(admission.request)
        return cls(
            admission,
            request_bytes,
            sha256(request_bytes).hexdigest(),
            canonical_bytes(commit.decision),
            canonical_bytes(commit.reservation),
            canonical_bytes(commit.intent),
            canonical_bytes(commit.outbox),
            canonical_bytes(proof),
        )


@dataclass(frozen=True, slots=True)
class PreparedAdmission:
    versions: tuple[int, int, int]
    watcher_sources: tuple[tuple[str, str], ...]
    at: datetime
    authorization: Authorization
    proof: AdmissionProof
    account_used: Decimal
    portfolio_used: Decimal
    portfolio_external: Decimal | None
    guardian_state: str | None
    records: PreparedRecords | None = field(default=None, compare=False)


def authorize(
    request: RiskRequest,
    budget: BudgetConfig,
    account_used: Decimal,
    portfolio_used: Decimal,
    at: datetime,
    *,
    authority_until: datetime | None = None,
    checkpoint_firm: tuple[FirmEvaluation, datetime] | None = None,
) -> Authorization:
    session = request.session
    signal = request.signal
    account = session.account
    snapshot = request.snapshot
    approval = request.approval
    instrument = request.sizing.instrument
    if (
        account.environment != "offline"
        or budget.session != session
        or budget.rule_digest != request.binding.rule_digest
        or snapshot.session != session
        or snapshot.account != account
        or instrument.valuation_account != account
        or instrument.instrument_id != signal.instrument_id
        or signal.environment != account.environment
        or request.binding.account != account
        or snapshot.currency != budget.currency
        or request.binding.currency != budget.currency
        or approval.session != session
        or approval.strategy != signal.strategy
        or approval.rule_digest != request.binding.rule_digest
        or approval.instrument_digest != sha256(canonical_bytes(instrument)).hexdigest()
    ):
        return Authorization(None, "scope_mismatch")
    windows = (
        (request.requested_at, request.expires_at),
        (approval.effective_from, approval.expires_at),
    )
    if any(classify_window(start, end, at) != "fresh" for start, end in windows) or any(
        item.freshness_at(at) != "fresh" for item in (signal, snapshot)
    ):
        return Authorization(None, "stale_evidence")
    if snapshot.available_margin is None or snapshot.available_margin <= 0:
        return Authorization(None, "headroom")
    if checkpoint_firm is None:
        firm = evaluate(request.rule, request.binding, request.observations, at)
        if firm.status != "clear":
            return Authorization(
                None, "firm_breach" if firm.status == "breach" else "firm_unavailable"
            )
        latest = max(item.event_at for item in request.observations if item.received_at <= at)
    else:
        firm, latest = checkpoint_firm
        if firm.status != "clear":
            return Authorization(
                None, "firm_breach" if firm.status == "breach" else "firm_unavailable"
            )
    if snapshot.observed_at != latest:
        return Authorization(None, "stale_evidence")
    if (
        checkpoint_firm is None
        and authority_until is not None
        and not matches_firm_finances(request, at)
    ):
        return Authorization(None, "inconsistent_firm_finances")

    with localcontext(Context(prec=512)):
        cap = min(
            request.risk_ceiling,
            budget.account_limit - account_used,
            budget.portfolio_limit - portfolio_used,
        )
        exclusive = False
        for limit, assessment in (
            (request.rule.daily, firm.daily),
            (request.rule.overall, firm.overall),
        ):
            if limit is None or assessment is None:
                continue
            available = assessment.limit - assessment.loss - account_used
            if available <= cap:
                exclusive = (available == cap and exclusive) or limit.equality == "breach_on_equal"
                cap = available
    if cap <= 0:
        return Authorization(None, "headroom")
    try:
        result = size_position(
            request.sizing, signal.side, budget.currency, cap, at, exclusive=exclusive
        )
    except ValueError:
        return Authorization(None, "invalid_evidence")
    if result.size is None:
        return Authorization(None, result.reason)

    expiry = min(
        request.expires_at,
        approval.expires_at,
        signal.expires_at,
        snapshot.expires_at,
        instrument.expires_at,
        request.sizing.expires_at,
    )
    if authority_until is not None:
        expiry = min(expiry, authority_until)
    conversion = request.sizing.conversion
    if conversion is not None:
        expiry = min(expiry, conversion.expires_at)
    if request.rule.effective_until is not None:
        expiry = min(expiry, request.rule.effective_until)
    # Bound the record lifetime by the Phase 4 replay freshness horizon.
    age_limit = request.rule.max_age_seconds
    if age_limit <= (expiry - latest).days * 86400 + (expiry - latest).seconds:
        expiry = min(expiry, latest + timedelta(seconds=age_limit))

    # Phase 2 approval stores the valuation in account currency. Preserve the
    # original quote-currency evidence and rate in the immutable request.
    valued_instrument = instrument
    if conversion is not None and instrument.tick_value is not None:
        with localcontext(Context(prec=512)):
            tick_value = instrument.tick_value * conversion.account_per_source
        try:
            valued_instrument = type(instrument).model_validate(
                instrument.model_copy(
                    update={"tick_value": tick_value, "tick_value_currency": budget.currency}
                )
            )
        except ValueError:
            return Authorization(None, "invalid_evidence")

    key = sha256(canonical_bytes(account) + request.intent_id.encode("ascii")).hexdigest()
    decision = RiskDecision(
        schema_version=1,
        kind="risk_decision",
        decision_id=f"d-{key}",
        account=account,
        session=session,
        signal=signal,
        snapshot=snapshot,
        instrument=valued_instrument,
        rule_digest=request.binding.rule_digest,
        decided_at=at,
        expires_at=expiry,
        outcome="approved",
        reason=None,
        approved_quantity=result.size.quantity,
    )
    reservation = RiskReservation(
        schema_version=1,
        kind="risk_reservation",
        reservation_id=f"r-{key}",
        decision_id=decision.decision_id,
        session=session,
        portfolio_id=budget.portfolio_id,
        portfolio_revision=budget.portfolio_revision,
        account_revision=budget.account_revision,
        currency=budget.currency,
        reserved_amount=result.size.reserved_amount,
        created_at=at,
        expires_at=expiry,
    )
    intent = OrderIntent(
        schema_version=1,
        kind="order_intent",
        intent_id=request.intent_id,
        session=session,
        strategy=signal.strategy,
        rule_digest=request.binding.rule_digest,
        signal_id=signal.signal_id,
        instrument_id=signal.instrument_id,
        side=signal.side,
        quantity=result.size.quantity,
        order_type="market",
        limit_price=None,
        purpose="new_risk",
        risk_decision_id=decision.decision_id,
        reservation_id=reservation.reservation_id,
        protective_authorization_id=None,
        created_at=at,
        expires_at=expiry,
    )
    outbox = EventEnvelope(
        schema_version=1,
        environment="offline",
        producer_id="risk-authority",
        event_id=f"o-{key}",
        correlation_id=f"d-{key}",
        causation_id=None,
        event_at=at,
        received_at=at,
        processing_duration_ns=None,
        payload=intent,
    )
    return Authorization(
        ReservationCommit(
            schema_version=1,
            decision=decision,
            reservation=reservation,
            intent=intent,
            outbox=outbox,
        ),
        "clear",
    )
