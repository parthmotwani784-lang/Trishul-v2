"""Guardian read source. Authoritative for protection state and protective obligations."""

from __future__ import annotations

from datetime import datetime

from trishul.contracts.decision import GuardianState as DecisionGuardianState
from trishul.contracts.guardian import GuardianProtection, GuardianReceipt

from ..models import (
    AccountView,
    DashboardSnapshot,
    ExecutionView,
    Health,
    ModuleView,
    PerformanceView,
)

MAX_GUARDIAN_STATES = 100
MAX_PROTECTIONS = 200
MAX_RECEIPTS = 200


class GuardianSource:
    """Guardian read source.

    Authoritative for account protection status, protective obligations,
    pending and completed protective actions, breach information, unresolved
    protective outcomes and account restrictions. Never performs protective
    actions.
    """

    def __init__(
        self,
        *,
        guardian_states: tuple[DecisionGuardianState, ...] = (),
        protections: tuple[GuardianProtection, ...] = (),
        receipts: tuple[GuardianReceipt, ...] = (),
    ) -> None:
        self._guardian_states = guardian_states[:MAX_GUARDIAN_STATES]
        self._protections = protections[:MAX_PROTECTIONS]
        self._receipts = receipts[:MAX_RECEIPTS]

    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        from trishul.contracts.types import utc_datetime

        at = utc_datetime(at)

        if not self._guardian_states and not self._protections:
            return DashboardSnapshot(
                generated_at=at,
                modules=(
                    ModuleView(
                        name="Guardian",
                        health="unavailable",
                        as_of=None,
                        detail="No Guardian evidence connected",
                        provenance="unavailable",
                    ),
                ),
                execution=ExecutionView(status="unavailable", provenance="unavailable"),
                performance=PerformanceView(as_of=at, provenance="unavailable"),
            )

        # Build account-level guardian state
        guardian_by_account: dict[str, DecisionGuardianState] = {}
        latest_observed: datetime | None = None
        any_blocked = False
        any_unknown = False
        for gs in self._guardian_states:
            account_key = gs.account.account_id
            if account_key not in guardian_by_account or gs.observed_at > guardian_by_account[account_key].observed_at:
                guardian_by_account[account_key] = gs
            if latest_observed is None or gs.observed_at > latest_observed:
                latest_observed = gs.observed_at
            if gs.state == "blocked":
                any_blocked = True
            elif gs.state == "unknown":
                any_unknown = True

        # Build protective obligations and actions
        pending_actions = 0
        completed_actions = 0
        unresolved_outcomes = 0
        for _protection in self._protections:
            pending_actions += 1  # obligation not yet resolved by a receipt
        for receipt in self._receipts:
            if receipt.outcome == "unknown":
                unresolved_outcomes += 1
            else:
                completed_actions += 1

        # Build account views with guardian-owned fields
        accounts: list[AccountView] = []
        for account_key, gs in guardian_by_account.items():
            accounts.append(
                AccountView(
                    key=account_key,
                    balance=None,
                    equity=None,
                    currency=None,
                    floating_delta=None,
                    realized_pnl=None,
                    net_pnl=None,
                    available_margin=None,
                    exposure_risk=None,
                    drawdowns=(),
                    guardian_mode=gs.state,
                    risk_state=None,
                    trading_restricted=gs.state == "blocked" or gs.kill_latched is True,
                    occupancy_available=None,
                    freshness="unknown",
                    as_of=gs.observed_at,
                    provenance="accepted_contract",
                )
            )

        health: Health = (
            "blocked"
            if any_blocked
            else "unavailable"
            if any_unknown
            else "healthy"
        )

        detail_parts = [
            f"{len(guardian_by_account)} account(s)",
            f"{pending_actions} pending",
            f"{completed_actions} completed",
        ]
        if unresolved_outcomes:
            detail_parts.append(f"{unresolved_outcomes} unresolved")

        return DashboardSnapshot(
            generated_at=at,
            modules=(
                ModuleView(
                    name="Guardian",
                    health=health,
                    as_of=latest_observed,
                    detail=", ".join(detail_parts),
                    provenance="accepted_contract",
                ),
            ),
            accounts=tuple(accounts),
            execution=ExecutionView(status="planned", provenance="unavailable"),
            performance=PerformanceView(as_of=at, provenance="unavailable"),
        )
