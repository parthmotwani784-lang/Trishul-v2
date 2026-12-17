"""Owner-thread lifecycle for an already provisioned offline fixture."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from shared_features import FeatureSpec
from strategy_v6 import ComposedStrategy

from ..a24.brahma import BarEvent
from ..a24.decision import Candidate, DecisionEngine, DecisionOutcome
from ..a24.features import FeatureCoordinator
from ..a24.registry import StrategyRegistry
from ..a24.runtime import Emission
from ..contracts.identity import AccountIdentity
from ..contracts.policy_integration import IntegrationTrust, PolicyAdmission
from ..ports.clock import Clock
from ..risk_authority.guardian import GuardianLedger
from ..shiva.execution import Shiva
from ..shiva.simulator import SimulatedBroker


class OfflineRuntime:
    """Compose existing authorities against a single reviewed fixture store."""

    def __init__(
        self,
        root: Path,
        trust: IntegrationTrust,
        clock: Clock,
        accounts: dict[str, AccountIdentity],
        bindings: tuple[tuple[ComposedStrategy, str], ...],
        subscriptions: tuple[tuple[str, str, FeatureSpec], ...],
        reviewers: frozenset[str],
        *,
        lose_ack: bool = False,
    ) -> None:
        self.root = root.resolve(strict=True)
        self.accounts = dict(accounts)
        if not accounts or any(account.environment != "offline" for account in accounts.values()):
            raise ValueError("explicit offline accounts required")
        paths = [self.root / name for name in ("risk.sqlite", "registry.sqlite", "features.sqlite")]
        if any(path.resolve().parent != self.root for path in paths):
            raise ValueError("fixture store must stay inside the configured root")
        if not paths[0].is_file() or not paths[1].is_file():
            raise ValueError("provisioned Guardian and strategy registry stores required")
        self.clock = clock
        self.ledger = GuardianLedger(paths[0], clock, trust)
        registry = StrategyRegistry(paths[1], reviewers)
        shiva = Shiva(self.ledger, SimulatedBroker(lose_ack=lose_ack))
        self.engine = DecisionEngine.recover(
            registry,
            self.accounts,
            self.ledger,
            shiva,
            FeatureCoordinator(paths[2], subscriptions),
            bindings,
        )
        self._intake_open = True

    def ingest(
        self,
        event: BarEvent,
        *,
        at: datetime,
        admission: Callable[[Emission], PolicyAdmission | None],
    ) -> tuple[tuple[Emission, ...], tuple[DecisionOutcome, ...]]:
        """Publish each completed bar once and route only explicit admissions."""
        if not self._intake_open:
            raise RuntimeError("offline intake is stopped")
        emissions = self.engine.runtime.ingest(event, at=at)
        candidates = []
        for emission in emissions:
            if emission.signal is None:
                continue
            evidence = admission(emission)
            if evidence is not None:
                candidates.append(
                    Candidate(emission.account_alias, emission.strategy, emission.signal, evidence)
                )
        return emissions, self.engine.route(tuple(candidates), at=at) if candidates else ()

    def stop_intake(self) -> None:
        """Stop new bars and entries while preserving the separately authorized exit path."""
        self._intake_open = False
        self.engine.stop_entries()
