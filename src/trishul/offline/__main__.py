"""Run a provisioned synthetic fixture and optionally supervise its local services."""

import argparse
import asyncio
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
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
from .readiness import ReadinessState, run_preflight
from .research import ResearchWorker
from .runtime import OfflineRuntime
from .settings import OfflineSettings
from .startup import StartupLock, StartupMode, parse_mode


class OperationalClock:
    def now_utc(self) -> datetime:
        return datetime.now(UTC)

    def monotonic_ns(self) -> int:
        return perf_counter_ns()


def _report(code: str) -> None:
    print(f"Offline status: {code}", file=sys.stderr, flush=True)


async def _stop_monitor(task: asyncio.Task[None], *, watch: bool = False) -> bool:
    if not watch:
        task.cancel()
    (result,) = await asyncio.gather(task, return_exceptions=True)
    if isinstance(result, asyncio.CancelledError) and not watch:
        return False
    _report(
        "monitor_failed" if isinstance(result, BaseException) else "monitor_stopped_unexpectedly"
    )
    return True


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


def _run_diagnostic(root: Path, settings: OfflineSettings) -> int:
    """Diagnostic mode: nonmutating readiness report, no runtime, no lock.

    Parses and validates configuration, inspects environment, dependencies,
    import provenance and storage using safe read-only mechanisms. Emits a
    structured JSON readiness report to stdout and exits without constructing
    OfflineRuntime, starting research workers, starting dashboard servers,
    or acquiring a persistent startup lock.
    """
    report = run_preflight(root, settings)
    print(report.model_dump_json(), flush=True)
    if report.preflight_decision == ReadinessState.READY:
        return 0
    if report.preflight_decision == ReadinessState.DEGRADED:
        return 2  # diagnostic degraded: optional dependency missing
    return 1  # diagnostic blocked/unavailable: mandatory failure


async def _run(
    root: Path,
    settings: OfflineSettings,
    market: tuple[MarketStep | FillStep, ...],
    *,
    watch: bool,
    mode: StartupMode = StartupMode.OFFLINE,
) -> int:
    if mode == StartupMode.DIAGNOSTIC:
        return _run_diagnostic(root, settings)

    # Offline mode: preflight -> exclusive lock -> revalidate -> run ->
    # safe shutdown -> release lock.
    #
    # Preflight BLOCKED/UNAVAILABLE conditions fail closed for new admissions:
    # no OfflineRuntime is constructed, no synthetic admissions are permitted.
    # DEGRADED (optional dependency missing, no accounts) permits proceeding
    # because existing authority inside _run_offline gates admissions.
    preflight = run_preflight(root, settings)
    print(preflight.model_dump_json(), flush=True)
    if preflight.preflight_decision in (ReadinessState.BLOCKED, ReadinessState.UNAVAILABLE):
        return 1

    lock = StartupLock(root / "trishul-launcher.lock")
    lock.acquire(root)
    try:
        # Revalidate relevant preflight conditions under exclusive ownership.
        revalidation = run_preflight(root, settings)
        if revalidation.preflight_decision in (ReadinessState.BLOCKED, ReadinessState.UNAVAILABLE):
            return 1

        # Construct existing OfflineRuntime (runs A24/Guardian/SHIVA recovery
        # in its constructor) and perform existing synthetic operation.
        # OfflineRuntime construction failure (missing stores, invalid accounts)
        # is caught here — fail closed, return 1, lock still released by finally.
        try:
            result_code = await _run_offline(root, settings, market, watch=watch)
        except OSError, ValueError:
            return 1

        # Post-recovery operational readiness: if the run completed with
        # execution denials or unresolved outcomes (bit 1), admissions were
        # gated by existing authority. The result code surfaces this.
        return result_code
    finally:
        lock.release()


async def _run_offline(
    root: Path, settings: OfflineSettings, market: tuple[MarketStep | FillStep, ...], *, watch: bool
) -> int:
    clock = FixtureClock(settings.at)
    operational = OperationalClock()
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
        operational_clock=operational,
    )
    research = (
        ResearchWorker(root / "research", operational, target=settings.research_target)
        if settings.research_target is not None
        else None
    )
    server, thread = None, None
    result_code = 0
    try:
        if settings.dashboard_port is not None:
            token = getenv("TRISHUL_DASHBOARD_TOKEN", "")
            principal = Principal("local-reviewer", ALL_SCOPES, frozenset(settings.accounts))
            server = make_server(
                DashboardService(observer),
                CredentialStore({principal.name: (token, principal)}),
                port=settings.dashboard_port,
                clock=operational.now_utc,
            )
    except OSError, ValueError:
        _report("dashboard_start_failed")
        result_code |= 2
    monitor: asyncio.Task[None] | None = None

    async def monitor_fixture() -> None:
        while True:
            await observer.refresh(await research.view() if research is not None else None)
            await asyncio.sleep(0.25)

    try:
        try:
            await observer.start()
        except Exception:
            _report("notification_start_failed")
            result_code |= 2
        if research is not None:
            await research.start()
        if server is not None:
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1})
            thread.start()
            print(f"Read-only Dashboard on 127.0.0.1:{server.server_port}", flush=True)
        monitor = asyncio.create_task(monitor_fixture(), name="offline-monitor")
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
            if watch and monitor.done():
                break
            await asyncio.sleep(0.25)
        if await _stop_monitor(monitor, watch=watch):
            result_code |= 4
        monitor = None
        job = await research.view() if research is not None else None
        if job is not None and job.status == "failed":
            _report("research_failed")
            result_code |= 2
        try:
            await observer.refresh(job)
        except Exception:
            _report("monitor_final_snapshot_failed")
            result_code |= 4
        try:
            await observer.finish_notifications()
            delivery = await observer.notification_health()
            if delivery in {"failed", "pending"}:
                _report("notification_" + delivery)
                result_code |= 2
        except Exception:
            _report("notification_drain_failed")
            result_code |= 2
        snapshot = observer.read_snapshot(operational.now_utc())
        print(snapshot.model_dump_json())
        if set(outcomes) - {"committed"} or snapshot.execution.status == "unavailable":
            _report("execution_unresolved_or_denied")
            result_code |= 1
    finally:
        runtime.stop_intake()
        if monitor is not None and await _stop_monitor(monitor):
            result_code |= 4
        if research is not None:
            try:
                await research.stop()
            except Exception:
                _report("research_shutdown_failed")
                result_code |= 2
        try:
            await observer.stop()
        except Exception:
            _report("notification_shutdown_failed")
            result_code |= 2
        if server is not None:
            if thread is not None and thread.is_alive():
                server.shutdown()
                thread.join(timeout=5)
            server.server_close()
    return result_code


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="TRISHUL offline fixture runtime")
    parser.add_argument(
        "--root", type=Path, required=True, help="Provisioned synthetic fixture root"
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--scenario", type=Path, help="Bounded JSONL market and fixture-fill steps")
    parser.add_argument("--watch", action="store_true", help="Keep the read-only observers running")
    parser.add_argument(
        "--mode",
        default="offline",
        help="Operating mode: diagnostic (read-only readiness report) or offline (synthetic fixture)",
    )
    args = parser.parse_args(argv)
    try:
        settings = OfflineSettings.model_validate_json(_bounded(args.config, 1_000_000))
    except OSError, ValueError:
        _report("configuration_or_execution_failed")
        return 1
    try:
        mode = parse_mode(args.mode)
    except ValueError:
        _report("configuration_or_execution_failed")
        return 1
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
        return asyncio.run(
            _run(
                args.root.resolve(strict=True),
                settings,
                tuple(steps),
                watch=args.watch,
                mode=mode,
            )
        )
    except KeyboardInterrupt:
        _report("interrupted")
        return 130
    except OSError, ValueError:
        _report("configuration_or_execution_failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())
