"""Multi-Account Manager read source. Authoritative for account identity and observations."""

from __future__ import annotations

from datetime import datetime

from trishul.contracts.accounts import AccountProfile
from trishul.contracts.identity import AccountSnapshot, SessionIdentity
from trishul.contracts.types import utc_datetime

from ..models import (
    AccountView,
    DashboardSnapshot,
    ExecutionView,
    ModuleView,
    PerformanceView,
)

MAX_ACCOUNTS = 200


class MamSource:
    """Multi-Account Manager read source.

    Authoritative for account identity, account registry, and account
    observations (balance, equity, P&L). Rejects cross-account or
    stale-session evidence.
    """

    def __init__(
        self,
        *,
        profiles: tuple[AccountProfile, ...] = (),
        snapshots: tuple[AccountSnapshot, ...] = (),
        sessions: tuple[SessionIdentity, ...] = (),
    ) -> None:
        self._profiles = profiles[:MAX_ACCOUNTS]
        self._snapshots = snapshots[:MAX_ACCOUNTS]
        self._sessions = sessions

    def read_snapshot(self, at: datetime) -> DashboardSnapshot:
        at = utc_datetime(at)

        if not self._profiles and not self._snapshots:
            return DashboardSnapshot(
                generated_at=at,
                modules=(
                    ModuleView(
                        name="Multi-Account Manager",
                        health="unavailable",
                        as_of=None,
                        detail="No account registry connected",
                        provenance="unavailable",
                    ),
                ),
                execution=ExecutionView(status="unavailable", provenance="unavailable"),
                performance=PerformanceView(as_of=at, provenance="unavailable"),
            )

        # Index snapshots by account alias (display key)
        snapshot_by_alias: dict[str, AccountSnapshot] = {}
        for snap in self._snapshots:
            alias = snap.account.account_id
            if alias not in snapshot_by_alias:
                snapshot_by_alias[alias] = snap

        # Index sessions by account
        session_by_account: dict[str, SessionIdentity] = {}
        for session in self._sessions:
            session_by_account[session.account.account_id] = session

        accounts: list[AccountView] = []
        for profile in self._profiles:
            alias = profile.account.account_id
            snapshot = snapshot_by_alias.get(alias)

            if snapshot is None:
                # Profile exists but no live observation
                accounts.append(
                    AccountView(
                        key=alias,
                        currency=profile.currency,
                        balance=None,
                        equity=None,
                        floating_delta=None,
                        realized_pnl=None,
                        net_pnl=None,
                        available_margin=None,
                        exposure_risk=None,
                        trading_restricted=not profile.enabled,
                        occupancy_available=None,
                        freshness="unknown",
                        as_of=None,
                        provenance="accepted_contract",
                    )
                )
                continue

            # Validate session consistency
            matched_session = session_by_account.get(alias)
            if matched_session is not None and matched_session.account != snapshot.account:
                raise ValueError("cross-account or stale-session dashboard evidence")

            freshness = snapshot.freshness_at(at)
            known = freshness == "fresh"

            accounts.append(
                AccountView(
                    key=alias,
                    currency=snapshot.currency if known else None,
                    balance=snapshot.balance if known else None,
                    equity=snapshot.equity if known else None,
                    floating_delta=(
                        (snapshot.equity - snapshot.balance)
                        if known and snapshot.equity is not None and snapshot.balance is not None
                        else None
                    ),
                    realized_pnl=None,
                    net_pnl=None,
                    available_margin=snapshot.available_margin if known else None,
                    exposure_risk=None,  # owned by Risk Authority
                    trading_restricted=not profile.enabled,
                    occupancy_available=known,
                    freshness=freshness,
                    as_of=snapshot.observed_at,
                    provenance="accepted_contract",
                )
            )

        # Detect duplicate aliases
        keys = [a.key for a in accounts]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate account display aliases")

        return DashboardSnapshot(
            generated_at=at,
            modules=(
                ModuleView(
                    name="Multi-Account Manager",
                    health=(
                        "healthy"
                        if all(a.freshness == "fresh" for a in accounts)
                        else "degraded"
                        if accounts
                        else "unavailable"
                    ),
                    as_of=accounts[0].as_of if accounts else None,
                    detail=f"{len(accounts)} registered account(s)",
                    provenance="accepted_contract",
                ),
            ),
            accounts=tuple(accounts),
            execution=ExecutionView(status="planned", provenance="unavailable"),
            performance=PerformanceView(as_of=at, provenance="unavailable"),
        )
