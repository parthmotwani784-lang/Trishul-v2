"""Publish replay-derived evidence to the existing offline authorities."""

import json
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256

from trishul.contracts.decision import TradeSignal
from trishul.contracts.guardian import GuardianObservation, GuardianPolicy, GuardianQuote
from trishul.contracts.policy_integration import (
    Checkpoint,
    Enrollment,
    EquityEvent,
    EvidenceFrame,
    ExposureFeed,
    ExposureMember,
    PolicyAdmission,
    StrategyProfile,
)
from trishul.contracts.risk import SizingInputs
from trishul.contracts.rule_evidence import ReviewApproval, record_digest
from trishul.contracts.rule_policy import EquityPoint
from trishul.contracts.types import Contract, Identifier
from trishul.data_factory.ticks import Tick
from trishul.offline.settings import OfflineSettings
from trishul.risk_authority.checkpoints import boundary_token
from trishul.risk_authority.eligibility import allocation_intent_id
from trishul.risk_authority.guardian import GuardianLedger
from trishul.risk_authority.ledger import LedgerResult
from trishul.risk_authority.sizing import size_position


class AccountEvidence(Contract):
    """Reviewed synthetic session, instrument and policy inputs for one account."""

    enrollment: Enrollment
    policy: GuardianPolicy
    admission: PolicyAdmission
    frame: EvidenceFrame
    margin_per_lot: Decimal
    additional_admissions: tuple[PolicyAdmission, ...] = ()


class ReplayAuthoritySettings(Contract):
    runtime: OfflineSettings
    evidence: dict[str, AccountEvidence]
    proposer: Identifier
    reviewer: Identifier

    def checkpoint_digest(self) -> str:
        """Preserve the original checkpoint identity for unchanged settings."""
        if any(item.additional_admissions for item in self.evidence.values()):
            return record_digest(self)
        document = self.model_dump(mode="json")
        for evidence in document["evidence"].values():
            del evidence["additional_admissions"]
        return sha256(
            json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(
                "ascii"
            )
        ).hexdigest()


def require_commit(result: LedgerResult) -> None:
    if result.status not in {"committed", "replayed"}:
        raise ValueError(f"offline authority refused evidence: {result.reason}")


def provision_reviewed_quote(
    ledger: GuardianLedger,
    template: PolicyAdmission,
    sizing: SizingInputs,
    profile: StrategyProfile,
    review: ReviewApproval,
    proposer: str,
    tick: Tick,
    at: datetime,
) -> PolicyAdmission:
    """Register explicitly reviewed synthetic quote evidence for a provisioned account."""
    sizing = SizingInputs.model_validate(sizing)
    profile = StrategyProfile.model_validate(profile)
    request = template.request
    account = request.session.account
    price = tick.ask if request.signal.side == "buy" else tick.bid
    currency = request.snapshot.currency
    if (
        account.environment != "offline"
        or currency is None
        or tick.instrument != request.signal.instrument_id
        or tick.available_at != at
        or sizing.observed_at != at
        or sizing.entry != price
        or sizing.instrument.valuation_account != account
        or sizing.instrument.instrument_id != tick.instrument
        or profile.scope.binding.account != account
        or profile.strategy != request.signal.strategy
        or profile.group != template.group
        or profile.instrument_digest != record_digest(sizing.instrument)
        or profile.config_digest != record_digest(sizing)
        or request.approval.instrument_digest != record_digest(sizing.instrument)
        or review.request_digest != record_digest(profile)
        or review.scope_digest != record_digest(profile.scope)
        or not review.issued_at <= at < review.expires_at
    ):
        raise ValueError("reviewed sizing does not match account and quote")
    outcome = size_position(sizing, request.signal.side, currency, request.risk_ceiling, at)
    if outcome.size is None or profile.quantity > outcome.size.quantity:
        raise ValueError(f"reviewed sizing is not admissible: {outcome.reason}")
    require_commit(ledger.register_strategy(profile, review, proposer))
    return template.model_copy(
        update={
            "request": request.model_copy(update={"sizing": sizing}),
            "profiles": (record_digest(profile),),
        }
    )


class ReplayAuthority:
    def __init__(
        self, ledger: GuardianLedger, settings: ReplayAuthoritySettings, alias: str
    ) -> None:
        self.ledger = ledger
        self.settings = settings
        self.source = settings.evidence[alias]
        self.guardian_observation: GuardianObservation | None = None
        self.exposure_sequence = 0
        self.alias = alias
        source = self.source
        request = source.admission.request
        if (
            source.margin_per_lot <= 0
            or request.session.account != settings.runtime.accounts[alias]
            or request.sizing.provenance != "synthetic"
            or request.sizing.conversion is not None
            or request.snapshot.currency is None
            or request.sizing.instrument.tick_size is None
            or request.sizing.instrument.tick_value is None
            or request.sizing.instrument.tick_value_currency != request.snapshot.currency
            or source.enrollment.legacy_binding != request.binding
            or source.enrollment.legacy_rule != request.rule
            or source.admission.enrollment != record_digest(source.enrollment)
            or source.policy.enrollment != source.admission.enrollment
            or source.policy.scope != source.enrollment.scope
            or source.frame.session != request.session
            or source.frame.facts.scope != source.enrollment.scope
            or source.admission.frame != record_digest(source.frame)
            or source.frame.instrument_digest != record_digest(request.sizing.instrument)
        ):
            raise ValueError("incoherent synthetic replay authority inputs")
        if len(source.additional_admissions) > 256:
            raise ValueError("additional admission capacity exceeded")
        for candidate in source.additional_admissions:
            alternate = candidate.request
            if (
                alternate.session != request.session
                or alternate.binding != request.binding
                or alternate.rule != request.rule
                or alternate.approval != request.approval
                or alternate.sizing.instrument != request.sizing.instrument
                or alternate.sizing.conversion != request.sizing.conversion
                or alternate.sizing.provenance != "synthetic"
                or alternate.sizing.round_trip_fee_per_lot != request.sizing.round_trip_fee_per_lot
                or alternate.sizing.fixed_fee != request.sizing.fixed_fee
                or candidate.enrollment != source.admission.enrollment
                or candidate.group != source.admission.group
            ):
                raise ValueError("additional admission differs from provisioned account scope")

    def select_admission(
        self, tick: Tick, at: datetime, entry: Decimal, stop: Decimal, side: str
    ) -> PolicyAdmission | None:
        """Select exact pre-provisioned evidence; the ledger verifies reviewed profiles."""
        quote = tick.ask if side == "buy" else tick.bid
        matches = [
            candidate
            for candidate in (self.source.admission, *self.source.additional_admissions)
            if candidate.request.sizing.observed_at == at
            and at < candidate.request.sizing.expires_at
            and candidate.request.sizing.entry == entry == quote
            and candidate.request.sizing.stop == stop
        ]
        if len(matches) > 1:
            raise ValueError("ambiguous sizing evidence for replay quote")
        return matches[0] if matches else None

    def review(self, item: Contract, label: str, at: datetime) -> ReviewApproval:
        return ReviewApproval(
            schema_version=1,
            kind="review_approval",
            approval_id=f"sim-{label}-{record_digest(item)[:32]}",
            reviewer=self.settings.reviewer,
            request_digest=record_digest(item),
            scope_digest=record_digest(self.source.enrollment.scope),
            issued_at=at,
            expires_at=at + timedelta(minutes=1),
            provenance="synthetic_fixture",
        )

    def mark(
        self,
        at: datetime,
        balance: Decimal,
        floating: Decimal,
        fees: Decimal,
        *,
        boundary: datetime | None,
    ) -> Checkpoint:
        source = self.source
        request = source.admission.request
        scope = source.enrollment.scope
        current = self.ledger.checkpoint(scope)
        if current is None:
            raise ValueError("provisioned opening equity checkpoint required")
        previous = current.latest
        seq = previous.observation.sequence + 1
        currency = request.snapshot.currency
        assert currency is not None
        equity = EquityEvent(
            schema_version=1,
            feed=self.ledger.trust.checkpoint_actor,
            session=request.session,
            event_id=f"sim-equity-{seq}",
            observation=EquityPoint(
                schema_version=1,
                sequence=seq,
                scope=scope,
                currency=currency,
                event_at=at,
                received_at=at,
                gross_balance=balance + fees,
                floating_pnl=floating,
                fees=fees,
                cash_flow=Decimal(0),
            ),
            predecessor=record_digest(previous),
            boundary_at=boundary,
            boundary_id="0" * 64 if boundary is not None else None,
        )
        if boundary is not None:
            equity = equity.model_copy(update={"boundary_id": boundary_token(equity)})
        result = self.ledger.append_equity(equity)
        if result.reason != "checkpoint_updated":
            raise ValueError(f"offline equity checkpoint refused: {result.reason}")
        updated = self.ledger.checkpoint(scope)
        if updated is None or updated.latest != equity:
            raise ValueError("offline equity checkpoint was not retained")
        return updated

    def publish(
        self,
        tick: Tick,
        at: datetime,
        checkpoint: Checkpoint,
        margin: Decimal,
        members: tuple[ExposureMember, ...],
        *,
        observe: bool = True,
    ) -> tuple[str, str]:
        self.exposure_sequence += 1
        source = self.source
        req = source.admission.request
        common = dict(
            schema_version=1,
            scope=source.enrollment.scope,
            session=req.session,
            venue=source.enrollment.venue,
            currency=req.snapshot.currency,
            units=source.enrollment.units,
            sequence=self.exposure_sequence,
            as_of=checkpoint.latest.observation.event_at if observe else at,
            received_at=at,
            expires_at=at + timedelta(minutes=1),
            members=members,
            complete=True,
        )
        registry = ExposureFeed.model_validate(
            common | {"feed": "registry", "authority": self.ledger.trust.registry_actor}
        )
        recon = ExposureFeed.model_validate(
            common | {"feed": "reconciliation", "authority": self.ledger.trust.reconciliation_actor}
        )
        require_commit(self.ledger.observe_exposure(registry))
        require_commit(self.ledger.observe_exposure(recon))
        refs = record_digest(registry), record_digest(recon)
        if observe:
            prev = self.guardian_observation
            item = GuardianObservation(
                schema_version=1,
                session=req.session,
                feed=self.ledger.trust.checkpoint_actor,
                sequence=prev.sequence + 1 if prev else 1,
                predecessor=record_digest(prev) if prev else None,
                event_at=at,
                received_at=at,
                expires_at=at + timedelta(minutes=1),
                checkpoint=record_digest(checkpoint),
                registry=refs[0],
                reconciliation=refs[1],
                connected=True,
                available_margin=margin,
                quotes=(
                    GuardianQuote(
                        schema_version=1,
                        instrument=tick.instrument,
                        observed_at=at,
                        expires_at=at + timedelta(minutes=1),
                        bid=tick.bid,
                        ask=tick.ask,
                    ),
                ),
            )
            require_commit(self.ledger.observe_guardian(item))
            self.guardian_observation = item
        return refs

    def admission(
        self,
        template: PolicyAdmission,
        signal: TradeSignal,
        checkpoint: Checkpoint,
        refs: tuple[str, str],
        balance: Decimal,
        equity: Decimal,
        margin: Decimal,
        at: datetime,
    ) -> PolicyAdmission:
        source = self.source
        req = template.request
        until = min(
            at + timedelta(minutes=1), req.approval.expires_at, req.sizing.instrument.expires_at
        )
        frame = source.frame.model_copy(
            update={
                "expires_at": until,
                "facts": source.frame.facts.model_copy(update={"observed_at": at, "known_at": at}),
            }
        )
        require_commit(
            self.ledger.register_frame(
                frame, self.review(frame, "frame", at), self.settings.proposer
            )
        )
        return template.model_copy(
            update={
                "policy": checkpoint.policy_digest,
                "checkpoint": record_digest(checkpoint),
                "registry": refs[0],
                "reconciliation": refs[1],
                "frame": record_digest(frame),
                "request": req.model_copy(
                    update={
                        "signal": signal,
                        "intent_id": allocation_intent_id(signal, req.session.account),
                        "requested_at": at,
                        "expires_at": until,
                        "snapshot": req.snapshot.model_copy(
                            update={
                                "snapshot_id": signal.signal_id,
                                "observed_at": at,
                                "expires_at": until,
                                "balance": balance,
                                "equity": equity,
                                "available_margin": margin,
                            }
                        ),
                    }
                ),
            }
        )
