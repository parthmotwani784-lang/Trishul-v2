"""Tests for PayoutAccountant."""

from __future__ import annotations

from decimal import Decimal
from datetime import UTC, datetime

import pytest

from trishul.simulator.accounting import PayoutAccountant
from trishul.simulator.contracts import (
    CashFlowEvent,
    CashFlowType,
    FeeSchedule,
    PayoutPolicy,
)


class TestPayoutAccountant:
    def setup_method(self):
        self.accountant = PayoutAccountant("USD")

    def test_record_trading_pnl(self):
        event = self.accountant.record_trading_pnl(
            "account_001",
            Decimal(500),
            "USD",
            datetime.now(UTC),
            "trade_001",
        )
        assert event.flow_type == CashFlowType.TRADING_PNL
        assert event.amount == Decimal(500)

        flow = self.accountant.get_account_flow("account_001")
        assert flow.trading_pnl_realized == Decimal(500)
        assert flow.trading_pnl_total == Decimal(500)

    def test_record_commission(self):
        event = self.accountant.record_commission(
            "account_001",
            Decimal(10),
            "USD",
            datetime.now(UTC),
            "trade_001",
        )
        assert event.flow_type == CashFlowType.COMMISSION
        assert event.amount == Decimal(-10)

        flow = self.accountant.get_account_flow("account_001")
        assert flow.total_commissions == Decimal(10)

    def test_record_swap(self):
        event = self.accountant.record_swap(
            "account_001",
            Decimal(-5),
            "USD",
            datetime.now(UTC),
            "trade_001",
        )
        assert event.flow_type == CashFlowType.SWAP
        assert event.amount == Decimal(-5)

        flow = self.accountant.get_account_flow("account_001")
        assert flow.total_swaps == Decimal(5)

    def test_record_fees(self):
        self.accountant.record_fee(
            "account_001",
            CashFlowType.CHALLENGE_FEE,
            Decimal(100),
            "USD",
            datetime.now(UTC),
            "Challenge purchase",
        )
        self.accountant.record_fee(
            "account_001",
            CashFlowType.RESET_FEE,
            Decimal(50),
            "USD",
            datetime.now(UTC),
            "Reset fee",
        )

        flow = self.accountant.get_account_flow("account_001")
        assert flow.total_fees_paid == Decimal(150)

        perf = self.accountant.calculate_business_performance()
        assert perf.challenge_fees == Decimal(100)
        assert perf.reset_fees == Decimal(50)

    def test_record_payout(self):
        payout_event, profit_share_event = self.accountant.record_payout(
            "account_001",
            Decimal(2000),
            "USD",
            datetime.now(UTC),
            "payout_001",
            profit_split_pct=Decimal(20),
        )
        assert payout_event.flow_type == CashFlowType.PAYOUT_RECEIVED
        assert payout_event.amount == Decimal(2000)

        flow = self.accountant.get_account_flow("account_001")
        assert flow.payouts_received == Decimal(2000)
        assert flow.profit_shares_paid == Decimal(400)  # 20% of 2000

        perf = self.accountant.calculate_business_performance()
        assert perf.total_payouts_received == Decimal(2000)

    def test_net_cash_flow(self):
        self.accountant.record_fee(
            "account_001",
            CashFlowType.CHALLENGE_FEE,
            Decimal(100),
            "USD",
            datetime.now(UTC),
            "Challenge fee",
        )
        self.accountant.record_trading_pnl(
            "account_001",
            Decimal(500),
            "USD",
            datetime.now(UTC),
        )
        self.accountant.record_commission(
            "account_001",
            Decimal(20),
            "USD",
            datetime.now(UTC),
        )
        self.accountant.record_payout(
            "account_001",
            Decimal(1000),
            "USD",
            datetime.now(UTC),
            "payout_001",
        )

        flow = self.accountant.get_account_flow("account_001")
        # Net = 1000 (payout) + 500 (pnl) - 100 (fee) - 20 (commission) = 1380
        assert flow.net_cash_flow == Decimal(1380)

    def test_business_performance(self):
        # Multiple accounts
        self.accountant.record_fee(
            "account_001",
            CashFlowType.CHALLENGE_FEE,
            Decimal(100),
            "USD",
            datetime.now(UTC),
            "Challenge fee",
        )
        self.accountant.record_fee(
            "account_002",
            CashFlowType.CHALLENGE_FEE,
            Decimal(200),
            "USD",
            datetime.now(UTC),
            "Challenge fee",
        )
        self.accountant.record_payout(
            "account_001",
            Decimal(500),
            "USD",
            datetime.now(UTC),
            "payout_001",
        )

        perf = self.accountant.calculate_business_performance()
        assert perf.total_fees_spent == Decimal(300)
        assert perf.total_payouts_received == Decimal(500)
        assert perf.net_cash_flow == Decimal(200)
        assert perf.return_on_fees == Decimal(200) / Decimal(300) * 100

    def test_payout_eligibility(self):
        self.accountant.record_trading_pnl(
            "account_001",
            Decimal(2000),
            "USD",
            datetime.now(UTC),
        )

        policy = PayoutPolicy(
            min_profit_pct=Decimal(5),
            min_days_since_last_payout=14,
            profit_split_tiers=((Decimal(0), Decimal(80)),),
        )

        eligibility = self.accountant.assess_payout_eligibility(
            "account_001",
            current_equity=Decimal(12000),
            current_balance=Decimal(11500),
            days_since_last_payout=30,
            payout_policy=policy,
            account_size=Decimal(10000),
        )

        assert eligibility.eligible
        assert eligibility.available_profit > 0
        assert eligibility.profit_split_pct == Decimal(80)

    def test_multiple_accounts_isolation(self):
        self.accountant.record_trading_pnl("account_001", Decimal(100), "USD", datetime.now(UTC))
        self.accountant.record_trading_pnl("account_002", Decimal(200), "USD", datetime.now(UTC))

        flow1 = self.accountant.get_account_flow("account_001")
        flow2 = self.accountant.get_account_flow("account_002")

        assert flow1.trading_pnl_realized == Decimal(100)
        assert flow2.trading_pnl_realized == Decimal(200)
        assert flow1.account_alias == "account_001"
        assert flow2.account_alias == "account_002"

    def test_export_events(self):
        self.accountant.record_trading_pnl("account_001", Decimal(100), "USD", datetime.now(UTC))
        self.accountant.record_trading_pnl("account_002", Decimal(200), "USD", datetime.now(UTC))

        all_events = self.accountant.export_events()
        assert len(all_events) == 2

        account_events = self.accountant.export_events("account_001")
        assert len(account_events) == 1
        assert account_events[0].account_alias == "account_001"