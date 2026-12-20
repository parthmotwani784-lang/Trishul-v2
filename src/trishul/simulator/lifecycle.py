"""Prop Firm Account Lifecycle Management.

Implements a configurable synthetic account lifecycle state machine covering all
prop firm account stages from challenge purchase through funding, payouts,
scaling, and termination.

Uses actual simulated account state for payout eligibility, equity, balance.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from json import dumps
from typing import Any

from trishul.contracts.firm import FirmObservation, FirmRule
from trishul.contracts.types import utc_datetime
from trishul.firm_intelligence import FirmEvaluation, evaluate
from trishul.simulator.accounting import PayoutAccountant
from trishul.simulator.contracts import (
    AccountLifecycleStage,
    CashFlowEvent,
    CashFlowType,
    FirmAccountBinding,
    PayoutEligibility,
    PayoutPolicy,
)


class LifecycleTransition(StrEnum):
    """Valid lifecycle transitions."""

    PURCHASE_CHALLENGE = "purchase_challenge"
    START_EVALUATION = "start_evaluation"
    START_VERIFICATION = "start_verification"
    PASS_CHALLENGE = "pass_challenge"
    FAIL_CHALLENGE = "fail_challenge"
    ACTIVATE_FUNDED = "activate_funded"
    BECOME_PAYOUT_ELIGIBLE = "become_payout_eligible"
    REQUEST_PAYOUT = "request_payout"
    APPROVE_PAYOUT = "approve_payout"
    DENY_PAYOUT = "deny_payout"
    RECEIVE_PAYOUT = "receive_payout"
    SCALE_ACCOUNT = "scale_account"
    RESET_ACCOUNT = "reset_account"
    SUSPEND_ACCOUNT = "suspend_account"
    TERMINATE_ACCOUNT = "terminate_account"
    EXPIRE_ACCOUNT = "expire_account"
    INACTIVITY_TERMINATION = "inactivity_termination"


# Valid transitions: from_state -> set of allowed to_states
VALID_TRANSITIONS: dict[AccountLifecycleStage, set[AccountLifecycleStage]] = {
    AccountLifecycleStage.CHALLENGE_PURCHASED: {
        AccountLifecycleStage.EVALUATION_ACTIVE,
        AccountLifecycleStage.CHALLENGE_FAILED,
        AccountLifecycleStage.ACCOUNT_TERMINATED,
    },
    AccountLifecycleStage.EVALUATION_ACTIVE: {
        AccountLifecycleStage.VERIFICATION_PHASE,
        AccountLifecycleStage.CHALLENGE_FAILED,
        AccountLifecycleStage.ACCOUNT_RESET,
        AccountLifecycleStage.ACCOUNT_SUSPENDED,
        AccountLifecycleStage.ACCOUNT_TERMINATED,
    },
    AccountLifecycleStage.VERIFICATION_PHASE: {
        AccountLifecycleStage.CHALLENGE_PASSED,
        AccountLifecycleStage.CHALLENGE_FAILED,
        AccountLifecycleStage.ACCOUNT_RESET,
        AccountLifecycleStage.ACCOUNT_SUSPENDED,
        AccountLifecycleStage.ACCOUNT_TERMINATED,
    },
    AccountLifecycleStage.CHALLENGE_PASSED: {
        AccountLifecycleStage.FUNDED_ACTIVATED,
        AccountLifecycleStage.ACCOUNT_TERMINATED,
    },
    AccountLifecycleStage.CHALLENGE_FAILED: {
        AccountLifecycleStage.ACCOUNT_RESET,
        AccountLifecycleStage.ACCOUNT_TERMINATED,
    },
    AccountLifecycleStage.FUNDED_ACTIVATED: {
        AccountLifecycleStage.PAYOUT_ELIGIBLE,
        AccountLifecycleStage.ACCOUNT_SUSPENDED,
        AccountLifecycleStage.ACCOUNT_TERMINATED,
        AccountLifecycleStage.ACCOUNT_SCALING,
    },
    AccountLifecycleStage.PAYOUT_ELIGIBLE: {
        AccountLifecycleStage.PAYOUT_REQUESTED,
        AccountLifecycleStage.FUNDED_ACTIVATED,  # Continue trading
        AccountLifecycleStage.ACCOUNT_SUSPENDED,
        AccountLifecycleStage.ACCOUNT_TERMINATED,
    },
    AccountLifecycleStage.PAYOUT_REQUESTED: {
        AccountLifecycleStage.PAYOUT_APPROVED,
        AccountLifecycleStage.PAYOUT_DENIED,
        AccountLifecycleStage.PAYOUT_ELIGIBLE,  # Withdraw request
    },
    AccountLifecycleStage.PAYOUT_APPROVED: {
        AccountLifecycleStage.PAYOUT_RECEIVED,
        AccountLifecycleStage.PAYOUT_DENIED,  # Revoke approval
    },
    AccountLifecycleStage.PAYOUT_DENIED: {
        AccountLifecycleStage.PAYOUT_ELIGIBLE,
        AccountLifecycleStage.FUNDED_ACTIVATED,
    },
    AccountLifecycleStage.PAYOUT_RECEIVED: {
        AccountLifecycleStage.FUNDED_ACTIVATED,
        AccountLifecycleStage.ACCOUNT_SCALING,
        AccountLifecycleStage.ACCOUNT_SUSPENDED,
        AccountLifecycleStage.ACCOUNT_TERMINATED,
    },
    AccountLifecycleStage.ACCOUNT_SCALING: {
        AccountLifecycleStage.FUNDED_ACTIVATED,
        AccountLifecycleStage.ACCOUNT_TERMINATED,
    },
    AccountLifecycleStage.ACCOUNT_RESET: {
        AccountLifecycleStage.CHALLENGE_PURCHASED,
        AccountLifecycleStage.ACCOUNT_TERMINATED,
    },
    AccountLifecycleStage.ACCOUNT_SUSPENDED: {
        AccountLifecycleStage.FUNDED_ACTIVATED,
        AccountLifecycleStage.EVALUATION_ACTIVE,
        AccountLifecycleStage.ACCOUNT_TERMINATED,
    },
    AccountLifecycleStage.ACCOUNT_TERMINATED: set(),  # Terminal
}


@dataclass(frozen=True, slots=True)
class LifecycleEvent:
    """Record of a lifecycle transition."""

    account_alias: str
    from_stage: AccountLifecycleStage
    to_stage: AccountLifecycleStage
    transition: LifecycleTransition
    timestamp: datetime
    reason: str
    metadata: dict[str, Any] = field(default_factory=dict)


class AccountLifecycle:
    """Manages prop firm account lifecycle state machine.

    Features:
    - One-step, two-step, multi-step, instant-funded profiles
    - Deterministic transitions with validation
    - Durable event history
    - Integration with Firm Intelligence for rule evaluation
    - Payout eligibility tracking using actual simulated state
    - Inactivity and expiry handling
    """

    def __init__(
        self,
        binding: FirmAccountBinding,
        payout_policy: PayoutPolicy | None = None,
        on_transition: Callable[[LifecycleEvent], None] | None = None,
        accountant: PayoutAccountant | None = None,
    ) -> None:
        self._binding = binding
        self._payout_policy = payout_policy or PayoutPolicy()
        self._on_transition = on_transition
        self._accountant = accountant
        self._history: list[LifecycleEvent] = []
        self._last_activity: datetime = binding.challenge_purchased_at
        self._payout_requested_at: datetime | None = None
        self._pending_payout_amount: Decimal = Decimal(0)
        self._consecutive_profitable_days: int = 0
        self._consecutive_losing_days: int = 0

    @property
    def binding(self) -> FirmAccountBinding:
        return self._binding

    @property
    def current_stage(self) -> AccountLifecycleStage:
        return self._binding.lifecycle_stage

    @property
    def is_active(self) -> bool:
        return self._binding.is_active

    @property
    def is_funded(self) -> bool:
        return self.current_stage in {
            AccountLifecycleStage.FUNDED_ACTIVATED,
            AccountLifecycleStage.PAYOUT_ELIGIBLE,
            AccountLifecycleStage.PAYOUT_REQUESTED,
            AccountLifecycleStage.PAYOUT_APPROVED,
            AccountLifecycleStage.PAYOUT_RECEIVED,
            AccountLifecycleStage.ACCOUNT_SCALING,
        }

    @property
    def is_in_challenge(self) -> bool:
        return self.current_stage in {
            AccountLifecycleStage.CHALLENGE_PURCHASED,
            AccountLifecycleStage.EVALUATION_ACTIVE,
            AccountLifecycleStage.VERIFICATION_PHASE,
        }

    @property
    def history(self) -> tuple[LifecycleEvent, ...]:
        return tuple(self._history)

    def can_transition(self, to_stage: AccountLifecycleStage) -> bool:
        """Check if transition is valid."""
        return to_stage in VALID_TRANSITIONS.get(self.current_stage, set())

    def transition(
        self,
        to_stage: AccountLifecycleStage,
        transition: LifecycleTransition,
        reason: str,
        timestamp: datetime | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """Execute a lifecycle transition.

        Args:
            to_stage: Target stage
            transition: Transition type
            reason: Human-readable reason
            timestamp: Event timestamp (defaults to now)
            metadata: Additional context

        Returns:
            True if transition succeeded, False if invalid
        """
        if not self.can_transition(to_stage):
            return False

        ts = utc_datetime(timestamp or datetime.now(UTC))
        from_stage = self.current_stage

        # Create event
        event = LifecycleEvent(
            account_alias=self._binding.account.account_id,
            from_stage=from_stage,
            to_stage=to_stage,
            transition=transition,
            timestamp=ts,
            reason=reason,
            metadata=metadata or {},
        )

        # Update binding
        self._binding = FirmAccountBinding(
            **{
                **self._binding.model_dump(),
                "lifecycle_stage": to_stage,
                "is_active": to_stage
                not in {
                    AccountLifecycleStage.ACCOUNT_TERMINATED,
                    AccountLifecycleStage.ACCOUNT_SUSPENDED,
                },
            }
        )

        # Stage-specific updates
        self._apply_stage_effects(from_stage, to_stage, ts, metadata or {})

        # Record history
        self._history.append(event)
        self._last_activity = ts

        # Callback
        if self._on_transition:
            try:
                self._on_transition(event)
            except Exception:
                pass

        return True

    def _apply_stage_effects(
        self,
        from_stage: AccountLifecycleStage,
        stage: AccountLifecycleStage,
        timestamp: datetime,
        metadata: dict[str, Any],
    ) -> None:
        """Apply side effects of entering a stage."""
        config = self._binding.challenge_config
        fee_schedule = config.fee_schedule

        if stage == AccountLifecycleStage.EVALUATION_ACTIVE:
            self._binding = FirmAccountBinding(
                **{
                    **self._binding.model_dump(),
                    "phase_started_at": timestamp,
                }
            )
            # Record challenge fee cash flow
            if (
                from_stage == AccountLifecycleStage.CHALLENGE_PURCHASED
                and fee_schedule.challenge_fee
            ):
                self._record_cash_flow(
                    CashFlowType.CHALLENGE_FEE,
                    -fee_schedule.challenge_fee,
                    f"Challenge purchase: {config.challenge_type.value}",
                    timestamp,
                )

        elif stage == AccountLifecycleStage.VERIFICATION_PHASE:
            self._binding = FirmAccountBinding(
                **{
                    **self._binding.model_dump(),
                    "verification_started_at": timestamp,
                }
            )

        elif stage == AccountLifecycleStage.CHALLENGE_PASSED:
            # Ready for funded activation
            pass

        elif stage == AccountLifecycleStage.CHALLENGE_FAILED:
            self._binding = FirmAccountBinding(
                **{
                    **self._binding.model_dump(),
                    "is_active": False,
                }
            )

        elif stage == AccountLifecycleStage.FUNDED_ACTIVATED:
            self._binding = FirmAccountBinding(
                **{
                    **self._binding.model_dump(),
                    "funded_activated_at": timestamp,
                }
            )
            # Record nominal capital and activation fee
            if self._accountant:
                self._accountant.record_activation(
                    self._binding.account_alias or self._binding.account.account_id,
                    config.account_size,
                    config.currency,
                    timestamp,
                    fee_schedule.activation_fee if fee_schedule.activation_fee > 0 else Decimal(0),
                )
            elif fee_schedule.activation_fee > 0:
                self._record_cash_flow(
                    CashFlowType.ACTIVATION_FEE,
                    -fee_schedule.activation_fee,
                    "Funded account activation fee",
                    timestamp,
                )

        elif stage == AccountLifecycleStage.PAYOUT_RECEIVED:
            amount = Decimal(metadata.get("amount", "0"))
            payout_id = metadata.get("payout_id", "")
            split = metadata.get("profit_split_pct")
            profit_split_pct = Decimal(split) if split is not None else None
            if self._accountant:
                self._accountant.record_payout(
                    self._binding.account_alias or self._binding.account.account_id,
                    amount,
                    config.currency,
                    timestamp,
                    payout_id,
                    profit_split_pct,
                )
            else:
                self._record_cash_flow(
                    CashFlowType.PAYOUT_RECEIVED,
                    amount,
                    f"Payout received: {amount}",
                    timestamp,
                    related_payout_id=payout_id,
                )
            self._binding = FirmAccountBinding(
                **{
                    **self._binding.model_dump(),
                    "last_payout_at": timestamp,
                }
            )

        elif stage == AccountLifecycleStage.ACCOUNT_RESET:
            self._binding = FirmAccountBinding(
                **{
                    **self._binding.model_dump(),
                    "total_resets": self._binding.total_resets + 1,
                    "lifecycle_stage": AccountLifecycleStage.CHALLENGE_PURCHASED,
                    "phase_started_at": None,
                    "verification_started_at": None,
                    "funded_activated_at": None,
                    "is_active": True,
                }
            )
            if fee_schedule.reset_fee > 0:
                self._record_cash_flow(
                    CashFlowType.RESET_FEE,
                    -fee_schedule.reset_fee,
                    "Account reset fee",
                    timestamp,
                )

        elif stage == AccountLifecycleStage.ACCOUNT_SCALING:
            if fee_schedule.scaling_fee > 0:
                self._record_cash_flow(
                    CashFlowType.SCALING_FEE,
                    -fee_schedule.scaling_fee,
                    "Account scaling fee",
                    timestamp,
                )

    def _record_cash_flow(
        self,
        flow_type: CashFlowType,
        amount: Decimal,
        description: str,
        timestamp: datetime,
        related_trade_id: str | None = None,
        related_payout_id: str | None = None,
    ) -> CashFlowEvent:
        """Record a cash flow event (to be collected by simulator)."""
        event = CashFlowEvent(
            event_id=f"{self._binding.account.account_id}-{flow_type.value}-{timestamp.timestamp()}",
            account_alias=self._binding.account_alias or self._binding.account.account_id,
            timestamp=timestamp,
            flow_type=flow_type,
            amount=amount,
            currency=self._binding.challenge_config.currency,
            description=description,
            related_trade_id=related_trade_id,
            related_payout_id=related_payout_id,
        )
        if self._accountant is not None:
            self._accountant.record_event(event)
        return event

    def evaluate_rules(
        self,
        firm_rule: FirmRule,
        observations: list[FirmObservation],
        as_of: datetime,
    ) -> FirmEvaluation:
        """Evaluate firm rules using Firm Intelligence (delegates to existing implementation)."""
        # Convert simulator binding to core FirmBinding for evaluation
        core_binding = self._binding.to_firm_binding()
        return evaluate(firm_rule, core_binding, observations, as_of)

    def check_payout_eligibility(
        self,
        current_equity: Decimal | None = None,
        current_balance: Decimal | None = None,
        days_since_last_payout: int | None = None,
    ) -> PayoutEligibility:
        """Check if account is eligible for payout using actual simulated state.

        Derives equity, balance, and days since last payout from actual
        account state and accounting records rather than hardcoded values.
        """
        config = self._binding.challenge_config
        policy = self._payout_policy

        account_alias = self._binding.account_alias or str(self._binding.account.account_id)

        if not self.is_funded:
            return PayoutEligibility(
                account_alias=account_alias,
                eligible=False,
                reasons=("not_funded",),
                available_profit=Decimal(0),
                equity_buffer=Decimal(0),
                min_profit_met=False,
                min_days_met=False,
                frequency_met=False,
                profit_split_pct=policy.profit_split_tiers[0][1]
                if policy.profit_split_tiers
                else Decimal(80),
                estimated_payout=Decimal(0),
            )

        # Use provided values or derive from accountant
        if current_equity is None or current_balance is None or days_since_last_payout is None:
            if self._accountant is None:
                # Fallback to config values if no accountant
                current_equity = config.account_size
                current_balance = config.account_size
                days_since_last_payout = 30
            else:
                account_flow = self._accountant.get_account_flow(account_alias)
                # Derive from actual accounting state
                current_equity = account_flow.account_equity
                current_balance = current_equity - account_flow.trading_pnl_unrealized
                days_since_last_payout = self._get_days_since_last_payout()

        # Calculate available profit (equity - initial balance - buffer)
        initial_balance = config.account_size
        buffer = initial_balance * (policy.equity_buffer_pct / 100)
        available_profit = max(Decimal(0), current_equity - initial_balance - buffer)

        min_profit_met = available_profit >= (initial_balance * policy.min_profit_pct / 100)
        min_days_met = days_since_last_payout >= policy.min_days_since_last_payout

        # Determine profit split tier
        profit_split = policy.profit_split_tiers[0][1]
        for threshold, split in policy.profit_split_tiers:
            if available_profit >= threshold:
                profit_split = split

        eligible = min_profit_met and min_days_met
        reasons = []
        if not min_profit_met:
            reasons.append("min_profit_not_met")
        if not min_days_met:
            reasons.append("min_days_not_met")

        return PayoutEligibility(
            account_alias=account_alias,
            eligible=eligible,
            reasons=tuple(reasons),
            available_profit=available_profit,
            equity_buffer=buffer,
            min_profit_met=min_profit_met,
            min_days_met=min_days_met,
            frequency_met=True,  # Simplified
            profit_split_pct=profit_split,
            estimated_payout=available_profit * profit_split / 100 if eligible else Decimal(0),
        )

    def _get_days_since_last_payout(self) -> int:
        """Calculate days since last payout from lifecycle history."""
        last_payout = None
        for event in self._history:
            if event.transition == LifecycleTransition.RECEIVE_PAYOUT:
                last_payout = event.timestamp
        if last_payout:
            # Use current virtual time from binding or now
            virtual_time = self._binding.funded_activated_at or datetime.now(UTC)
            return (virtual_time - last_payout).days
        return 30  # Default if no prior payout

    def request_payout(self, amount: Decimal, timestamp: datetime) -> bool:
        """Request a payout."""
        if self.current_stage != AccountLifecycleStage.PAYOUT_ELIGIBLE:
            return False

        self._pending_payout_amount = amount
        self._payout_requested_at = utc_datetime(timestamp)
        return self.transition(
            AccountLifecycleStage.PAYOUT_REQUESTED,
            LifecycleTransition.REQUEST_PAYOUT,
            f"Payout requested: {amount}",
            timestamp,
            {"amount": str(amount)},
        )

    def approve_payout(self, timestamp: datetime) -> bool:
        """Approve pending payout."""
        if self.current_stage != AccountLifecycleStage.PAYOUT_REQUESTED:
            return False

        return self.transition(
            AccountLifecycleStage.PAYOUT_APPROVED,
            LifecycleTransition.APPROVE_PAYOUT,
            f"Payout approved: {self._pending_payout_amount}",
            timestamp,
            {"amount": str(self._pending_payout_amount)},
        )

    def deny_payout(self, reason: str, timestamp: datetime) -> bool:
        """Deny pending payout."""
        if self.current_stage != AccountLifecycleStage.PAYOUT_REQUESTED:
            return False

        self._pending_payout_amount = Decimal(0)
        return self.transition(
            AccountLifecycleStage.PAYOUT_DENIED,
            LifecycleTransition.DENY_PAYOUT,
            f"Payout denied: {reason}",
            timestamp,
            {"denied_amount": str(self._pending_payout_amount), "reason": reason},
        )

    def receive_payout(
        self,
        amount: Decimal,
        payout_id: str,
        timestamp: datetime,
        profit_split_pct: Decimal | None = None,
    ) -> bool:
        """Record payout receipt with profit split."""
        if self.current_stage != AccountLifecycleStage.PAYOUT_APPROVED:
            return False

        success = self.transition(
            AccountLifecycleStage.PAYOUT_RECEIVED,
            LifecycleTransition.RECEIVE_PAYOUT,
            f"Payout received: {amount}",
            timestamp,
            {
                "amount": str(amount),
                "payout_id": payout_id,
                "profit_split_pct": str(profit_split_pct) if profit_split_pct else None,
            },
        )
        self._pending_payout_amount = Decimal(0)
        return success

    def check_inactivity(self, as_of: datetime) -> bool:
        """Check if account should be terminated for inactivity."""
        config = self._binding.challenge_config
        inactive_days = (as_of - self._last_activity).days
        if inactive_days >= config.inactivity_days and self.is_active:
            self.transition(
                AccountLifecycleStage.ACCOUNT_TERMINATED,
                LifecycleTransition.INACTIVITY_TERMINATION,
                f"Inactive for {inactive_days} days",
                as_of,
                {"inactive_days": inactive_days},
            )
            return True
        return False

    def check_expiry(self, as_of: datetime) -> bool:
        """Check if account has expired."""
        expiry_date = self._binding.challenge_purchased_at + timedelta(
            days=self._binding.challenge_config.account_expiry_days
        )
        if as_of >= expiry_date and self.is_active:
            self.transition(
                AccountLifecycleStage.ACCOUNT_TERMINATED,
                LifecycleTransition.EXPIRE_ACCOUNT,
                "Account expired",
                as_of,
                {"expiry_date": expiry_date.isoformat()},
            )
            return True
        return False

    def record_trading_day(
        self,
        is_profitable: bool,
        timestamp: datetime,
    ) -> None:
        """Record a trading day for consistency/min-day tracking."""
        self._last_activity = utc_datetime(timestamp)
        if is_profitable:
            self._consecutive_profitable_days += 1
            self._consecutive_losing_days = 0
        else:
            self._consecutive_losing_days += 1
            self._consecutive_profitable_days = 0

    def get_state_dict(self) -> dict[str, Any]:
        """Get serializable state for checkpointing."""
        return {
            "binding": self._binding.model_dump(mode="json"),
            "payout_policy": self._payout_policy.model_dump(mode="json"),
            "history": [self._event_to_dict(e) for e in self._history],
            "last_activity": self._last_activity.isoformat(),
            "payout_requested_at": self._payout_requested_at.isoformat()
            if self._payout_requested_at
            else None,
            "pending_payout_amount": str(self._pending_payout_amount),
            "consecutive_profitable_days": self._consecutive_profitable_days,
            "consecutive_losing_days": self._consecutive_losing_days,
        }

    @classmethod
    def from_state_dict(
        cls, state: dict[str, Any], accountant: PayoutAccountant | None = None
    ) -> AccountLifecycle:
        """Restore from checkpoint state."""
        binding = FirmAccountBinding.model_validate_json(dumps(state["binding"]))
        payout_policy = PayoutPolicy.model_validate_json(dumps(state["payout_policy"]))
        lifecycle = cls(binding, payout_policy, accountant=accountant)
        lifecycle._history = [cls._dict_to_event(e) for e in state["history"]]
        lifecycle._last_activity = datetime.fromisoformat(state["last_activity"])
        lifecycle._payout_requested_at = (
            datetime.fromisoformat(state["payout_requested_at"])
            if state["payout_requested_at"]
            else None
        )
        lifecycle._pending_payout_amount = Decimal(state["pending_payout_amount"])
        lifecycle._consecutive_profitable_days = state["consecutive_profitable_days"]
        lifecycle._consecutive_losing_days = state["consecutive_losing_days"]
        return lifecycle

    @staticmethod
    def _event_to_dict(event: LifecycleEvent) -> dict[str, Any]:
        return {
            "account_alias": event.account_alias,
            "from_stage": event.from_stage.value,
            "to_stage": event.to_stage.value,
            "transition": event.transition.value,
            "timestamp": event.timestamp.isoformat(),
            "reason": event.reason,
            "metadata": event.metadata,
        }

    @staticmethod
    def _dict_to_event(data: dict[str, Any]) -> LifecycleEvent:
        return LifecycleEvent(
            account_alias=data["account_alias"],
            from_stage=AccountLifecycleStage(data["from_stage"]),
            to_stage=AccountLifecycleStage(data["to_stage"]),
            transition=LifecycleTransition(data["transition"]),
            timestamp=datetime.fromisoformat(data["timestamp"]),
            reason=data["reason"],
            metadata=data["metadata"],
        )
