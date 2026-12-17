"""Run a provisioned synthetic fixture and optionally supervise its local services."""

import argparse
import asyncio
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from os import getenv
from pathlib import Path
from threading import Thread
from time import perf_counter_ns

from pydantic import Field

from research_factory import Bar

from ..a24.brahma import BarEvent
from ..a24.runtime import Emission
from ..contracts.identity import AccountIdentity
from ..contracts.policy_integration import PolicyAdmission
from ..contracts.types import Contract, Identifier, PositiveDecimal, UtcTime
from ..dashboard.service import ALL_SCOPES, DashboardService, Principal
from ..dashboard.web import CredentialStore, make_server
from .observer import FixtureObserver
from .research import ResearchWorker
from .runtime import OfflineRuntime
from .settings import OfflineSettings


@dataclass
class FixtureClock:
    at: datetime

    def now_utc(self) -> datetime:
        return self.at

    def monotonic_ns(self) -> int:
        return perf_counter_ns()


class MarketStep(Contract):
    instrument: Identifier
    timeframe: str
    sequence: int = Field(ge=1)
    at: UtcTime
    market_bar: Bar
    admissions: tuple[PolicyAdmission, ...] = Field(default=(), max_length=100)


class FillStep(Contract):
    at: UtcTime
    alias: Identifier
    intent_id: Identifier
    cumulative: PositiveDecimal
    price: PositiveDecimal


def _bounded(path: Path, size: int) -> bytes:
    with path.open("rb") as stream:
        payload = stream.read(size + 1)
    if len(payload) > size:
        raise ValueError(f"fixture input exceeds its {size}-byte bound")
    return payload


def _admission_lookup(
    runtime: OfflineRuntime,
    offers: dict[tuple[AccountIdentity, str], PolicyAdmission],
) -> Callable[[Emission], PolicyAdmission | None]:
    def lookup(emission: Emission) -> PolicyAdmission | None:
        return offers.get((runtime.accounts[emission.account_alias], emission.source.id))

    return lookup


async def _run(
    root: Path, settings: OfflineSettings, market: tuple[MarketStep | FillStep, ...], *, watch: bool
) -> int:
    clock = FixtureClock(settings.at)
    configured = tuple((item, *item.build()) for item in settings.bindings)
    subscriptions = tuple(
        dict.fromkeys(
            (strategy.instrument, strategy.timeframe, spec) for _, strategy, spec in configured
        )
    )
    runtime = OfflineRuntime(
        root,
        settings.trust,
        clock,
        settings.accounts,
        tuple((strategy, item.alias) for item, strategy, _ in configured),
        subscriptions,
        settings.reviewers,
    )
    for name in ("notifications.sqlite", "research"):
        if (root / name).resolve().parent != root:
            raise ValueError("offline worker storage must stay inside the configured root")
    observer = FixtureObserver(
        runtime.ledger,
        runtime.accounts,
        clock,
        notifications=root / "notifications.sqlite" if settings.notifications else None,
    )
    research = (
        ResearchWorker(root / "research", clock, target=settings.research_target)
        if settings.research_target is not None
        else None
    )
    server, thread = None, None
    if settings.dashboard_port is not None:
        token = getenv("TRISHUL_DASHBOARD_TOKEN", "")
        principal = Principal("local-reviewer", ALL_SCOPES, frozenset(settings.accounts))
        server = make_server(
            DashboardService(observer),
            CredentialStore({principal.name: (token, principal)}),
            port=settings.dashboard_port,
            clock=clock.now_utc,
        )
    monitor: asyncio.Task[None] | None = None

    async def monitor_fixture() -> None:
        while True:
            await observer.refresh(await research.view() if research is not None else None)
            await asyncio.sleep(0.25)

    try:
        await observer.start()
        if research is not None:
            await research.start()
        if server is not None:
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1})
            thread.start()
            print(f"Read-only Dashboard on 127.0.0.1:{server.server_port}", flush=True)
        monitor = asyncio.create_task(monitor_fixture())
        outcomes: Counter[str] = Counter()
        for step in market:
            if step.at < clock.at:
                raise ValueError("fixture time must be monotonic")
            clock.at = step.at
            if isinstance(step, FillStep):
                result = runtime.engine.advance(
                    step.alias,
                    step.intent_id,
                    "filled",
                    cumulative=step.cumulative,
                    fill_price=step.price,
                )
                outcomes[result.status] += 1
            else:
                offers = {
                    (offer.request.session.account, offer.request.signal.signal_id): offer
                    for offer in step.admissions
                }
                if len(offers) != len(step.admissions):
                    raise ValueError("duplicate fixture admissions")
                _, decisions = runtime.ingest(
                    BarEvent(step.instrument, step.timeframe, step.sequence, step.market_bar),
                    at=step.at,
                    admission=_admission_lookup(runtime, offers),
                )
                outcomes.update(item.status for item in decisions)
                if len(decisions) != len(offers):
                    outcomes["unmatched_admission"] += abs(len(decisions) - len(offers))
            await asyncio.sleep(0)
        while research is not None and (await research.view()).status in {"queued", "running"}:
            await asyncio.sleep(0.25)
        if watch:
            await monitor
        monitor.cancel()
        await asyncio.gather(monitor, return_exceptions=True)
        monitor = None
        await observer.refresh(await research.view() if research is not None else None)
        await observer.drain_notifications()
        print(observer.read_snapshot(clock.at).model_dump_json())
        return int(bool(set(outcomes) - {"committed"}))
    finally:
        runtime.stop_intake()
        if monitor is not None:
            monitor.cancel()
            await asyncio.gather(monitor, return_exceptions=True)
        if research is not None:
            await research.stop()
        await observer.stop()
        if server is not None:
            if thread is not None:
                server.shutdown()
                thread.join(timeout=5)
            server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="TRISHUL offline fixture runtime")
    parser.add_argument(
        "--root", type=Path, required=True, help="Provisioned synthetic fixture root"
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--scenario", type=Path, help="Bounded JSONL market and fixture-fill steps")
    parser.add_argument("--watch", action="store_true", help="Keep the read-only observers running")
    args = parser.parse_args()
    settings = OfflineSettings.model_validate_json(_bounded(args.config, 1_000_000))
    steps: list[MarketStep | FillStep] = []
    if args.scenario is not None:
        lines = _bounded(args.scenario, 8_000_000).splitlines()
        if len(lines) > 4096:
            raise ValueError("too many scenario steps")
        for line in lines:
            try:
                step: MarketStep | FillStep = MarketStep.model_validate_json(line)
            except ValueError:
                step = FillStep.model_validate_json(line)
            steps.append(step)
    try:
        raise SystemExit(
            asyncio.run(
                _run(args.root.resolve(strict=True), settings, tuple(steps), watch=args.watch)
            )
        )
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
