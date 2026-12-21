"""Tests for AccountLifecycle."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from trishul.contracts.types import Identifier
from trishul.simulator.accounting import PayoutAccountant
from trishul.simulator.contracts import (
    AccountLifecycleStage,
)
from trishul.simulator.lifecycle import VALID_TRANSITIONS, AccountLifecycle, LifecycleTransition
from trishul.simulator.multi_account import STANDARD_PROFILES, create_account_binding


class TestLifecycleTransitions:
    def test_valid_transitions(self):
        # Challenge purchased -> evaluation active
        assert (
            AccountLifecycleStage.EVALUATION_ACTIVE
            in VALID_TRANSITIONS[AccountLifecycleStage.CHALLENGE_PURCHASED]
        )

        # Evaluation active -> verification
        assert (
            AccountLifecycleStage.VERIFICATION_PHASE
            in VALID_TRANSITIONS[AccountLifecycleStage.EVALUATION_ACTIVE]
        )

        # Verification -> passed
        assert (
            AccountLifecycleStage.CHALLENGE_PASSED
            in VALID_TRANSITIONS[AccountLifecycleStage.VERIFICATION_PHASE]
        )

        # Passed -> funded
        assert (
            AccountLifecycleStage.FUNDED_ACTIVATED
            in VALID_TRANSITIONS[AccountLifecycleStage.CHALLENGE_PASSED]
        )

        # Funded -> payout eligible
        assert (
            AccountLifecycleStage.PAYOUT_ELIGIBLE
            in VALID_TRANSITIONS[AccountLifecycleStage.FUNDED_ACTIVATED]
        )

        # Terminal state has no transitions
        assert len(VALID_TRANSITIONS[AccountLifecycleStage.ACCOUNT_TERMINATED]) == 0

    def test_invalid_transition(self):
        # Cannot go from challenge purchased directly to funded
        assert (
            AccountLifecycleStage.FUNDED_ACTIVATED
            not in VALID_TRANSITIONS[AccountLifecycleStage.CHALLENGE_PURCHASED]
        )


def test_lifecycle_cash_flows_use_alias_and_survive_restore():
    profile = STANDARD_PROFILES["one_step_10k"]
    binding = create_account_binding("alias", profile, Identifier("account"))
    accountant = PayoutAccountant("USD")
    lifecycle = AccountLifecycle(binding, accountant=accountant)
    at = datetime(2026, 1, 1, tzinfo=UTC)
    assert lifecycle.transition(
        AccountLifecycleStage.EVALUATION_ACTIVE, LifecycleTransition.START_EVALUATION, "start", at
    )
    fee = binding.challenge_config.fee_schedule.challenge_fee
    assert accountant.get_account_flow("alias").total_fees_paid == fee
    assert lifecycle.transition(
        AccountLifecycleStage.ACCOUNT_SUSPENDED,
        LifecycleTransition.SUSPEND_ACCOUNT,
        "pause",
        at + timedelta(seconds=1),
    )
    assert lifecycle.transition(
        AccountLifecycleStage.EVALUATION_ACTIVE,
        LifecycleTransition.START_EVALUATION,
        "resume",
        at + timedelta(seconds=2),
    )
    assert accountant.get_account_flow("alias").total_fees_paid == fee
    assert lifecycle.transition(
        AccountLifecycleStage.VERIFICATION_PHASE,
        LifecycleTransition.START_VERIFICATION,
        "verify",
        at + timedelta(seconds=3),
    )
    assert lifecycle.transition(
        AccountLifecycleStage.CHALLENGE_PASSED,
        LifecycleTransition.PASS_CHALLENGE,
        "pass",
        at + timedelta(seconds=4),
    )
    assert lifecycle.transition(
        AccountLifecycleStage.FUNDED_ACTIVATED,
        LifecycleTransition.ACTIVATE_FUNDED,
        "fund",
        at + timedelta(seconds=5),
    )
    assert (
        accountant.get_account_flow("alias").nominal_funded_capital
        == binding.challenge_config.account_size
    )
    assert lifecycle.transition(
        AccountLifecycleStage.PAYOUT_ELIGIBLE,
        LifecycleTransition.BECOME_PAYOUT_ELIGIBLE,
        "eligible",
        at + timedelta(seconds=6),
    )
    assert lifecycle.request_payout(Decimal(100), at + timedelta(seconds=7))
    assert lifecycle.approve_payout(at + timedelta(seconds=8))
    restored = AccountLifecycle.from_state_dict(lifecycle.get_state_dict(), accountant)
    assert restored.receive_payout(Decimal(100), "payout-1", at + timedelta(seconds=9), Decimal(20))
    flow = accountant.get_account_flow("alias")
    assert flow.payouts_received == Decimal(100)
    assert flow.profit_shares_paid == Decimal(20)
    assert not restored.receive_payout(
        Decimal(100), "payout-1", at + timedelta(seconds=10), Decimal(20)
    )
    assert accountant.get_account_flow("account").events == ()


def test_resume_preserves_phase_start_and_payout_uses_simulated_time():
    profile = STANDARD_PROFILES["one_step_10k"]
    binding = create_account_binding("alias", profile, Identifier("account"))
    lifecycle = AccountLifecycle(binding)
    start = datetime(2026, 1, 1, tzinfo=UTC)
    assert lifecycle.transition(
        AccountLifecycleStage.EVALUATION_ACTIVE,
        LifecycleTransition.START_EVALUATION,
        "start",
        start,
    )
    assert lifecycle.transition(
        AccountLifecycleStage.ACCOUNT_SUSPENDED,
        LifecycleTransition.SUSPEND_ACCOUNT,
        "pause",
        start + timedelta(days=1),
    )
    assert lifecycle.transition(
        AccountLifecycleStage.EVALUATION_ACTIVE,
        LifecycleTransition.START_EVALUATION,
        "resume",
        start + timedelta(days=2),
    )
    assert lifecycle.binding.phase_started_at == start
    assert all(event.account_alias == "alias" for event in lifecycle.history)
    funded = binding.model_copy(
        update={
            "lifecycle_stage": AccountLifecycleStage.FUNDED_ACTIVATED,
            "funded_activated_at": start,
        }
    )
    lifecycle = AccountLifecycle(funded)
    early = lifecycle.check_payout_eligibility(
        Decimal(11000), Decimal(11000), as_of=start + timedelta(days=13)
    )
    due = lifecycle.check_payout_eligibility(
        Decimal(11000), Decimal(11000), as_of=start + timedelta(days=14)
    )
    assert not early.eligible and not early.min_days_met
    assert due.eligible and due.min_days_met
    with pytest.raises(ValueError, match="evaluation time"):
        lifecycle.check_payout_eligibility(Decimal(11000), Decimal(11000))


class TestAccountLifecycle:
    def setup_method(self):
        profile = STANDARD_PROFILES["one_step_10k"]
        self.binding = create_account_binding("test_001", profile, Identifier("acc_test"))
        self.lifecycle = AccountLifecycle(self.binding)

    def test_initial_state(self):
        assert self.lifecycle.current_stage == AccountLifecycleStage.CHALLENGE_PURCHASED
        assert self.lifecycle.is_active
        assert self.lifecycle.is_in_challenge
        assert not self.lifecycle.is_funded

    def test_valid_transition(self):
        result = self.lifecycle.transition(
            AccountLifecycleStage.EVALUATION_ACTIVE,
            LifecycleTransition.START_EVALUATION,
            "Starting evaluation",
            datetime.now(UTC),
        )
        assert result is True
        assert self.lifecycle.current_stage == AccountLifecycleStage.EVALUATION_ACTIVE

    def test_invalid_transition(self):
        # Try to skip to funded
        result = self.lifecycle.transition(
            AccountLifecycleStage.FUNDED_ACTIVATED,
            LifecycleTransition.ACTIVATE_FUNDED,
            "Invalid skip",
            datetime.now(UTC),
        )
        assert result is False
        assert self.lifecycle.current_stage == AccountLifecycleStage.CHALLENGE_PURCHASED

    def test_challenge_failure(self):
        self.lifecycle.transition(
            AccountLifecycleStage.EVALUATION_ACTIVE,
            LifecycleTransition.START_EVALUATION,
            "Start",
            datetime.now(UTC),
        )
        result = self.lifecycle.transition(
            AccountLifecycleStage.CHALLENGE_FAILED,
            LifecycleTransition.FAIL_CHALLENGE,
            "Daily drawdown breach",
            datetime.now(UTC),
        )
        assert result is True
        assert self.lifecycle.current_stage == AccountLifecycleStage.CHALLENGE_FAILED
        assert not self.lifecycle.is_active

    def test_challenge_pass_to_funded(self):
        self.lifecycle.transition(
            AccountLifecycleStage.EVALUATION_ACTIVE,
            LifecycleTransition.START_EVALUATION,
            "Start",
            datetime.now(UTC),
        )
        self.lifecycle.transition(
            AccountLifecycleStage.VERIFICATION_PHASE,
            LifecycleTransition.START_VERIFICATION,
            "Verification",
            datetime.now(UTC),
        )
        self.lifecycle.transition(
            AccountLifecycleStage.CHALLENGE_PASSED,
            LifecycleTransition.PASS_CHALLENGE,
            "Passed",
            datetime.now(UTC),
        )
        result = self.lifecycle.transition(
            AccountLifecycleStage.FUNDED_ACTIVATED,
            LifecycleTransition.ACTIVATE_FUNDED,
            "Activated",
            datetime.now(UTC),
        )
        assert result is True
        assert self.lifecycle.current_stage == AccountLifecycleStage.FUNDED_ACTIVATED
        assert self.lifecycle.is_funded

    def test_payout_flow(self):
        # Set up funded account
        self.lifecycle._binding = self.binding.model_copy(
            update={
                "lifecycle_stage": AccountLifecycleStage.FUNDED_ACTIVATED,
            }
        )
        lifecycle = AccountLifecycle(self.lifecycle._binding)

        # Become payout eligible
        lifecycle.transition(
            AccountLifecycleStage.PAYOUT_ELIGIBLE,
            LifecycleTransition.BECOME_PAYOUT_ELIGIBLE,
            "Profit target reached",
            datetime.now(UTC),
        )

        # Request payout
        lifecycle.request_payout(Decimal(1000), datetime.now(UTC))
        assert lifecycle.current_stage == AccountLifecycleStage.PAYOUT_REQUESTED

        # Approve payout
        lifecycle.approve_payout(datetime.now(UTC))
        assert lifecycle.current_stage == AccountLifecycleStage.PAYOUT_APPROVED

        # Receive payout
        lifecycle.receive_payout(Decimal(1000), "payout_001", datetime.now(UTC))
        assert lifecycle.current_stage == AccountLifecycleStage.PAYOUT_RECEIVED

    def test_payout_denial(self):
        self.lifecycle._binding = self.binding.model_copy(
            update={
                "lifecycle_stage": AccountLifecycleStage.PAYOUT_ELIGIBLE,
            }
        )
        lifecycle = AccountLifecycle(self.lifecycle._binding)

        lifecycle.request_payout(Decimal(1000), datetime.now(UTC))
        lifecycle.deny_payout("Insufficient buffer", datetime.now(UTC))
        assert lifecycle.current_stage == AccountLifecycleStage.PAYOUT_DENIED

    def test_reset_account(self):
        self.lifecycle.transition(
            AccountLifecycleStage.EVALUATION_ACTIVE,
            LifecycleTransition.START_EVALUATION,
            "Start",
            datetime.now(UTC),
        )
        self.lifecycle.transition(
            AccountLifecycleStage.CHALLENGE_FAILED,
            LifecycleTransition.FAIL_CHALLENGE,
            "Failed",
            datetime.now(UTC),
        )
        result = self.lifecycle.transition(
            AccountLifecycleStage.ACCOUNT_RESET,
            LifecycleTransition.RESET_ACCOUNT,
            "Reset requested",
            datetime.now(UTC),
        )
        assert result is True
        assert self.lifecycle.current_stage == AccountLifecycleStage.CHALLENGE_PURCHASED
        assert self.lifecycle.is_active

    def test_suspend_resume(self):
        self.lifecycle.transition(
            AccountLifecycleStage.EVALUATION_ACTIVE,
            LifecycleTransition.START_EVALUATION,
            "Start",
            datetime.now(UTC),
        )
        self.lifecycle.transition(
            AccountLifecycleStage.ACCOUNT_SUSPENDED,
            LifecycleTransition.SUSPEND_ACCOUNT,
            "Suspended",
            datetime.now(UTC),
        )
        assert not self.lifecycle.is_active

        self.lifecycle.transition(
            AccountLifecycleStage.EVALUATION_ACTIVE,
            LifecycleTransition.START_EVALUATION,
            "Resumed",
            datetime.now(UTC),
        )
        assert self.lifecycle.is_active

    def test_terminate(self):
        self.lifecycle.transition(
            AccountLifecycleStage.ACCOUNT_TERMINATED,
            LifecycleTransition.TERMINATE_ACCOUNT,
            "Terminated",
            datetime.now(UTC),
        )
        assert self.lifecycle.current_stage == AccountLifecycleStage.ACCOUNT_TERMINATED
        assert not self.lifecycle.is_active
        # Cannot transition from terminated
        result = self.lifecycle.transition(
            AccountLifecycleStage.EVALUATION_ACTIVE,
            LifecycleTransition.START_EVALUATION,
            "Invalid",
            datetime.now(UTC),
        )
        assert result is False

    def test_check_payout_eligibility(self):
        self.lifecycle._binding = self.binding.model_copy(
            update={
                "lifecycle_stage": AccountLifecycleStage.FUNDED_ACTIVATED,
            }
        )
        lifecycle = AccountLifecycle(self.lifecycle._binding)

        eligibility = lifecycle.check_payout_eligibility(
            current_equity=Decimal(12000),
            current_balance=Decimal(11500),
            days_since_last_payout=30,
        )
        assert eligibility.account_alias == "test_001"
        # With 10% target on 10K = 1000 profit needed
        # Equity 12000 - 10000 initial = 2000 profit
        assert eligibility.eligible

    def test_inactivity_check(self):
        # Account purchased 40 days ago, inactivity limit is 30 days
        old_date = datetime.now(UTC) - timedelta(days=40)
        self.lifecycle._binding = self.binding.model_copy(
            update={
                "challenge_purchased_at": old_date,
            }
        )
        lifecycle = AccountLifecycle(self.lifecycle._binding)
        lifecycle._last_activity = old_date

        result = lifecycle.check_inactivity(datetime.now(UTC))
        assert result is True
        assert lifecycle.current_stage == AccountLifecycleStage.ACCOUNT_TERMINATED

    def test_expiry_check(self):
        # Account purchased 400 days ago, expiry is 365 days
        old_date = datetime.now(UTC) - timedelta(days=400)
        self.lifecycle._binding = self.binding.model_copy(
            update={
                "challenge_purchased_at": old_date,
            }
        )
        lifecycle = AccountLifecycle(self.lifecycle._binding)

        result = lifecycle.check_expiry(datetime.now(UTC))
        assert result is True
        assert lifecycle.current_stage == AccountLifecycleStage.ACCOUNT_TERMINATED

    def test_state_dict_roundtrip(self):
        self.lifecycle.transition(
            AccountLifecycleStage.EVALUATION_ACTIVE,
            LifecycleTransition.START_EVALUATION,
            "Start",
            datetime.now(UTC),
        )
        state = self.lifecycle.get_state_dict()
        restored = AccountLifecycle.from_state_dict(state)
        assert restored.current_stage == self.lifecycle.current_stage
        assert len(restored.history) == len(self.lifecycle.history)
