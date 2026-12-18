"""Payout and Cash Flow Accounting for Prop Firm Simulator.

Implements simulator-specific economic accounting tracking challenge fees, reset fees,
activation fees, subscription costs, trading P&L, profit-sharing, payouts, and
net cash flow calculation.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from trishul.contracts.types import Currency
from trishul.simulator.contracts import (
    BusinessPerformance,
    CashFlowEvent,
    CashFlowType,
    PayoutEligibility,
    PayoutPolicy,
)


@dataclass(frozen=True, slots=True)
class AccountCashFlow:
    """Aggregated cash flow for a single account."""

    account_alias: str
    currency: Currency
    events: tuple[CashFlowEvent, ...] = ()

    @property
    def total_fees_paid(self) -> Decimal:
        fee_types = {
            CashFlowType.CHALLENGE_FEE,
            CashFlowType.RESET_FEE,
            CashFlowType.ACTIVATION_FEE,
            CashFlowType.SUBSCRIPTION_COST,
            CashFlowType.WITHDRAWAL,
            CashFlowType.SCALING_FEE,
        }
        return sum(
            abs(e.amount) for e in self.events if e.flow_type in fee_types and e.amount < 0
        )

    @property
    def total_commissions(self) -> Decimal:
        return sum(abs(e.amount) for e in self.events if e.flow_type == CashFlowType.COMMISSION and e.amount < 0)

    @property
    def total_swaps(self) -> Decimal:
        return sum(abs(e.amount) for e in self.events if e.flow_type == CashFlowType.SWAP and e.amount < 0)

    @property
    def trading_pnl(self) -> Decimal:
        return sum(e.amount for e in self.events if e.flow_type == CashFlowType.TRADING_PNL)

    @property
    def profit_shares(self) -> Decimal:
        return sum(e.amount for e in self.events if e.flow_type == CashFlowType.PROFIT_SHARE)

    @property
    def payouts_received(self) -> Decimal:
        return sum(e.amount for e in self.events if e.flow_type == CashFlowType.PAYOUT_RECEIVED)

    @property
    def withdrawals(self) -> Decimal:
        return sum(abs(e.amount) for e in self.events if e.flow_type == CashFlowType.WITHDRAWAL and e.amount < 0)

    @property
    def net_cash_flow(self) -> Decimal:
        """Net cash flow = inflows - outflows (from account perspective)."""
        inflows = sum(e.amount for e in self.events if e.amount > 0)
        outflows = sum(abs(e.amount) for e in self.events if e.amount < 0)
        return inflows - outflows


class PayoutAccountant:
    """Central cash flow accountant for the simulator.

    Tracks all cash flow events across accounts, calculates business performance
    metrics, and generates payout eligibility assessments.
    """

    def __init__(self, base_currency: Currency = "USD") -> None:
        self._base_currency = base_currency
        self._account_flows: dict[str, list[CashFlowEvent]] = defaultdict(list)
        self._global_events: list[CashFlowEvent] = []
        _event_counter = 0

    def record_event(self, event: CashFlowEvent) -> None:
        """Record a cash flow event."""
        self._account_flows[event.account_alias].append(event)
        self._global_events.append(event)

    def record_trading_pnl(
        self,
        account_alias: str,
        pnl: Decimal,
        currency: Currency,
        timestamp: datetime,
        trade_id: str | None = None,
    ) -> CashFlowEvent:
        """Record trading P&L event."""
        event = CashFlowEvent(
            event_id=f"{account_alias}-pnl-{timestamp.timestamp()}",
            account_alias=account_alias,
            timestamp=timestamp,
            flow_type=CashFlowType.TRADING_PNL,
            amount=pnl,
            currency=currency,
            description=f"Trading P&L: {pnl}",
            related_trade_id=trade_id,
        )
        self.record_event(event)
        return event

    def record_commission(
        self,
        account_alias: str,
        commission: Decimal,
        currency: Currency,
        timestamp: datetime,
        trade_id: str | None = None,
    ) -> CashFlowEvent:
        """Record commission cost (negative amount)."""
        event = CashFlowEvent(
            event_id=f"{account_alias}-commission-{timestamp.timestamp()}",
            account_alias=account_alias,
            timestamp=timestamp,
            flow_type=CashFlowType.COMMISSION,
            amount=-abs(commission),
            currency=currency,
            description=f"Commission: {commission}",
            related_trade_id=trade_id,
        )
        self.record_event(event)
        return event

    def record_swap(
        self,
        account_alias: str,
        swap: Decimal,
        currency: Currency,
        timestamp: datetime,
        trade_id: str | None = None,
    ) -> CashFlowEvent:
        """Record swap cost (negative amount)."""
        event = CashFlowEvent(
            event_id=f"{account_alias}-swap-{timestamp.timestamp()}",
            account_alias=account_alias,
            timestamp=timestamp,
            flow_type=CashFlowType.SWAP,
            amount=-abs(swap),
            currency=currency,
            description=f"Swap: {swap}",
            related_trade_id=trade_id,
        )
        self.record_event(event)
        return event

    def record_fee(
        self,
        account_alias: str,
        fee_type: CashFlowType,
        amount: Decimal,
        currency: Currency,
        timestamp: datetime,
        description: str,
    ) -> CashFlowEvent:
        """Record a fee payment (challenge, reset, activation, subscription, scaling)."""
        if fee_type not in {
            CashFlowType.CHALLENGE_FEE,
            CashFlowType.RESET_FEE,
            CashFlowType.ACTIVATION_FEE,
            CashFlowType.SUBSCRIPTION_COST,
            CashFlowType.SCALING_FEE,
        }:
            raise ValueError(f"Invalid fee type: {fee_type}")

        event = CashFlowEvent(
            event_id=f"{account_alias}-{fee_type.value}-{timestamp.timestamp()}",
            account_alias=account_alias,
            timestamp=timestamp,
            flow_type=fee_type,
            amount=-abs(amount),
            currency=currency,
            description=description,
        )
        self.record_event(event)
        return event

    def record_payout(
        self,
        account_alias: str,
        amount: Decimal,
        currency: Currency,
        timestamp: datetime,
        payout_id: str,
        profit_share_pct: Decimal | None = None,
    ) -> tuple[CashFlowEvent, CashFlowEvent | None]:
        """Record payout receipt and optional profit share."""
        payout_event = CashFlowEvent(
            event_id=f"{account_alias}-payout-{payout_id}",
            account_alias=account_alias,
            timestamp=timestamp,
            flow_type=CashFlowType.PAYOUT_RECEIVED,
            amount=abs(amount),
            currency=currency,
            description=f"Payout received: {amount}",
            related_payout_id=payout_id,
        )
        self.record_event(payout_event)

        profit_share_event = None
        if profit_share_pct is not None and profit_share_pct > 0:
            profit_amount = amount * (100 - profit_share_pct) / 100
            profit_share_event = CashFlowEvent(
                event_id=f"{account_alias}-profit-share-{payout_id}",
                account_alias=account_alias,
                timestamp=timestamp,
                flow_type=CashFlowType.PROFIT_SHARE,
                amount=-profit_amount,  # Firm's share (negative from trader perspective)
                currency=currency,
                description=f"Profit share ({profit_share_pct}%): {profit_amount}",
                related_payout_id=payout_id,
            )
            self.record_event(profit_share_event)

        return payout_event, profit_share_event

    def record_withdrawal(
        self,
        account_alias: str,
        amount: Decimal,
        currency: Currency,
        timestamp: datetime,
        description: str = "Withdrawal",
    ) -> CashFlowEvent:
        """Record withdrawal (negative from account perspective)."""
        event = CashFlowEvent(
            event_id=f"{account_alias}-withdrawal-{timestamp.timestamp()}",
            account_alias=account_alias,
            timestamp=timestamp,
            flow_type=CashFlowType.WITHDRAWAL,
            amount=-abs(amount),
            currency=currency,
            description=description,
        )
        self.record_event(event)
        return event

    def get_account_flow(self, account_alias: str) -> AccountCashFlow:
        """Get aggregated cash flow for an account."""
        events = self._account_flows.get(account_alias, [])
        if not events:
            return AccountCashFlow(account_alias=account_alias, currency=self._base_currency)

        currency = events[0].currency
        return AccountCashFlow(
            account_alias=account_alias,
            currency=currency,
            events=tuple(events),
        )

    def get_all_account_flows(self) -> dict[str, AccountCashFlow]:
        """Get cash flows for all accounts."""
        return {alias: self.get_account_flow(alias) for alias in self._account_flows}

    def calculate_business_performance(self) -> BusinessPerformance:
        """Calculate aggregate business performance metrics."""
        total_fees = Decimal(0)
        total_payouts = Decimal(0)
        challenge_fees = Decimal(0)
        reset_fees = Decimal(0)
        activation_fees = Decimal(0)
        subscription_costs = Decimal(0)
        commissions = Decimal(0)
        swaps = Decimal(0)
        nominal_capital = Decimal(0)
        realized_profits = Decimal(0)

        for flow in self.get_all_account_flows().values():
            total_fees += flow.total_fees_paid
            total_payouts += flow.payouts_received
            commissions += flow.total_commissions
            swaps += flow.total_swaps
            realized_profits += flow.trading_pnl

            # Break down fees by type
            for event in flow.events:
                if event.flow_type == CashFlowType.CHALLENGE_FEE:
                    challenge_fees += abs(event.amount)
                elif event.flow_type == CashFlowType.RESET_FEE:
                    reset_fees += abs(event.amount)
                elif event.flow_type == CashFlowType.ACTIVATION_FEE:
                    activation_fees += abs(event.amount)
                elif event.flow_type == CashFlowType.SUBSCRIPTION_COST:
                    subscription_costs += abs(event.amount)

        net_cash_flow = total_payouts - total_fees - commissions - swaps
        return_on_fees = (net_cash_flow / total_fees * 100) if total_fees > 0 else None

        return BusinessPerformance(
            total_fees_spent=total_fees,
            total_payouts_received=total_payouts,
            net_cash_flow=net_cash_flow,
            return_on_fees=return_on_fees,
            cost_recovery_period_days=None,  # Would need time-series analysis
            challenge_fees=challenge_fees,
            reset_fees=reset_fees,
            activation_fees=activation_fees,
            subscription_costs=subscription_costs,
            commissions_paid=commissions,
            swaps_paid=swaps,
            nominal_funded_capital=nominal_capital,
            realized_trading_profits=realized_profits,
            actual_cash_received=total_payouts,
        )

    def assess_payout_eligibility(
        self,
        account_alias: str,
        current_equity: Decimal,
        current_balance: Decimal,
        days_since_last_payout: int,
        payout_policy: PayoutPolicy,
        account_size: Decimal,
    ) -> PayoutEligibility:
        """Assess payout eligibility for an account."""
        self.get_account_flow(account_alias)
        available_profit = max(Decimal(0), current_equity - account_size)
        buffer = account_size * (payout_policy.equity_buffer_pct / 100)
        available_profit = max(Decimal(0), available_profit - buffer)

        min_profit_met = available_profit >= (account_size * payout_policy.min_profit_pct / 100)
        min_days_met = days_since_last_payout >= payout_policy.min_days_since_last_payout

        # Determine profit split tier
        profit_split = payout_policy.profit_split_tiers[0][1] if payout_policy.profit_split_tiers else Decimal(80)
        for threshold, split in payout_policy.profit_split_tiers:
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
            frequency_met=True,
            profit_split_pct=profit_split,
            estimated_payout=available_profit * profit_split / 100 if eligible else Decimal(0),
        )

    def get_cash_flow_summary(self) -> dict[str, Any]:
        """Get human-readable cash flow summary."""
        performance = self.calculate_business_performance()
        account_flows = self.get_all_account_flows()

        return {
            "summary": {
                "total_fees_spent": str(performance.total_fees_spent),
                "total_payouts_received": str(performance.total_payouts_received),
                "net_cash_flow": str(performance.net_cash_flow),
                "return_on_fees_pct": str(performance.return_on_fees) if performance.return_on_fees else "N/A",
                "accounts_tracked": len(account_flows),
            },
            "fee_breakdown": {
                "challenge_fees": str(performance.challenge_fees),
                "reset_fees": str(performance.reset_fees),
                "activation_fees": str(performance.activation_fees),
                "subscription_costs": str(performance.subscription_costs),
                "commissions": str(performance.commissions_paid),
                "swaps": str(performance.swaps_paid),
            },
            "per_account": {
                alias: {
                    "net_cash_flow": str(flow.net_cash_flow),
                    "trading_pnl": str(flow.trading_pnl),
                    "fees_paid": str(flow.total_fees_paid),
                    "payouts_received": str(flow.payouts_received),
                }
                for alias, flow in account_flows.items()
            },
        }

    def export_events(self, account_alias: str | None = None) -> list[CashFlowEvent]:
        """Export cash flow events for external reporting."""
        if account_alias:
            return list(self._account_flows.get(account_alias, []))
        return list(self._global_events)

    def clear(self) -> None:
        """Clear all recorded events (for testing)."""
        self._account_flows.clear()
        self._global_events.clear()