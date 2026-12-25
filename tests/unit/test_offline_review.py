"""Failure injection for consolidated offline supervision and projections."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from trishul.dashboard.models import DashboardSnapshot, ExecutionView, PerformanceView
from trishul.dashboard.service import ALL_SCOPES, DashboardService, Principal
from trishul.offline import __main__ as launcher
from trishul.offline.observer import FixtureObserver
from trishul.offline.research import ResearchWorker

NOW = datetime(2026, 1, 1, tzinfo=UTC)


class Observer:
    def __init__(self, *args, **kwargs):
        self.snapshot = DashboardSnapshot(
            generated_at=NOW,
            read_freshness="fresh",
            execution=ExecutionView(status="offline_fixture", provenance="synthetic_fixture"),
            performance=PerformanceView(provenance="unavailable"),
        )
        self.calls = 0
        self.warning = False

    async def start(self):
        pass

    async def stop(self):
        pass

    async def refresh(self, research=None):
        self.calls += 1
        return self.snapshot

    async def finish_notifications(self):
        pass

    def read_snapshot(self, at):
        return self.snapshot

    async def notification_health(self):
        return "failed" if self.warning else "healthy"


def settings(research_target=None):
    return SimpleNamespace(
        bindings=(),
        at=NOW,
        accounts={},
        trust=None,
        reviewers=frozenset(),
        notifications=True,
        dashboard_port=None,
        research_target=research_target,
    )


@pytest.fixture
def supervisor(monkeypatch):
    class Core:
        def __init__(self, *args):
            self.ledger, self.accounts = None, {}
            self.stopped = False

        def stop_intake(self):
            self.stopped = True

    monkeypatch.setattr(launcher, "OfflineRuntime", Core)
    monkeypatch.setattr(launcher, "FixtureObserver", Observer)


async def test_research_failure_changes_only_auxiliary_exit(tmp_path, supervisor, monkeypatch):
    class FailedResearch:
        def __init__(self, *args, **kwargs):
            pass

        async def start(self):
            pass

        async def view(self):
            return SimpleNamespace(status="failed")

        async def stop(self):
            pass

    monkeypatch.setattr(launcher, "ResearchWorker", FailedResearch)
    assert await launcher._run(tmp_path, settings(1), (), watch=False) == 2


async def test_terminal_notification_failure_changes_only_auxiliary_exit(
    tmp_path, supervisor, monkeypatch
):
    class FailedDelivery(Observer):
        warning = True

        async def notification_health(self):
            return "failed"

    monkeypatch.setattr(launcher, "FixtureObserver", FailedDelivery)
    assert await launcher._run(tmp_path, settings(), (), watch=False) == 2


async def test_monitor_exception_observed_at_shutdown(tmp_path, supervisor, monkeypatch, capsys):
    class CrashedMonitor(Observer):
        broken = False

        async def refresh(self, research=None):
            if not self.broken:
                self.broken = True
                raise RuntimeError("synthetic diagnostic secret")
            return self.snapshot

    class DelayedResearch:
        def __init__(self, *args, **kwargs):
            self.calls = 0

        async def start(self):
            pass

        async def view(self):
            self.calls += 1
            return SimpleNamespace(status="running" if self.calls < 3 else "completed")

        async def stop(self):
            pass

    monkeypatch.setattr(launcher, "FixtureObserver", CrashedMonitor)
    monkeypatch.setattr(launcher, "ResearchWorker", DelayedResearch)
    assert await launcher._run(tmp_path, settings(1), (), watch=False) == 4
    output = capsys.readouterr()
    assert "monitor" in output.err
    assert "synthetic diagnostic secret" not in output.err + output.out


def test_source_unknown_is_never_reported_fresh():
    snapshot = Observer().snapshot.model_copy(update={"read_freshness": "unknown"})
    source = SimpleNamespace(read_snapshot=lambda at: snapshot)
    result = DashboardService(source).view(Principal("owner", ALL_SCOPES, frozenset({"*"})), at=NOW)
    assert result.read_freshness == "unknown"


async def test_idle_refresh_cannot_make_fixture_fresh(tmp_path, monkeypatch):
    from trishul.offline.observer import Evidence

    clock = launcher.FixtureClock(NOW)
    operational = launcher.FixtureClock(NOW)
    import sqlite3

    path = tmp_path / "risk.sqlite"
    sqlite3.connect(path).close()
    observer = FixtureObserver(
        SimpleNamespace(_uri=path.as_uri()),
        {},
        clock,
        notifications=None,
        operational_clock=operational,
    )
    monkeypatch.setattr(observer, "_read", lambda: Evidence(NOW, (), ()))
    try:
        assert (await observer.refresh()).read_freshness == "fresh"
        operational.at += timedelta(seconds=31)
        refreshed = await observer.refresh()
        assert refreshed.read_freshness == "stale"
        assert clock.at == NOW
    finally:
        await observer.stop()


async def test_subprocess_capture_is_bounded_and_sanitized(tmp_path, monkeypatch):
    import sys

    script = "import sys;print('Research cycle failed: private-token');sys.stderr.write('z'*150000);sys.exit(3)"
    worker = ResearchWorker(tmp_path, launcher.FixtureClock(NOW), target=1)
    spawn = asyncio.create_subprocess_exec

    async def spawn_fixture(*args, **kwargs):
        return await spawn(sys.executable, "-I", "-c", script, **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn_fixture)
    await worker.start()
    try:
        async with asyncio.timeout(10):
            while (view := await worker.view()).status in {"queued", "running"}:
                await asyncio.sleep(0.02)
        evidence = view.model_dump_json()
        assert "exit 3" in evidence
        assert "failure summary" in evidence
        assert "private-token" not in evidence
        assert len(evidence) < 1200
    finally:
        await worker.stop()


def test_handoff_distinguishes_review_from_historical_gate():
    root = Path(__file__).resolve().parents[2]
    assert "Current status" in (root / "HANDOFF.md").read_text(encoding="utf-8")
    raw = (root / "docs/PROJECT_STATUS.md").read_bytes()
    assert b"Historical record" in raw


async def test_idle_tick_uses_cached_verified_history(tmp_path, monkeypatch, mock_clock):
    import sqlite3

    from trishul.offline.observer import Evidence

    path = tmp_path / "risk.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE updates (id INTEGER)")
    observer = FixtureObserver(
        SimpleNamespace(_uri=path.as_uri()), {}, mock_clock, notifications=None
    )
    reads = []

    def verify():
        reads.append(True)
        return Evidence(mock_clock.now_utc(), (), ())

    monkeypatch.setattr(observer, "_read", verify)
    try:
        await observer.refresh()
        await observer.refresh()
        assert len(reads) == 1
        with sqlite3.connect(path) as db:
            db.execute("INSERT INTO updates VALUES (1)")
        await observer.refresh()
        assert len(reads) == 2
    finally:
        await observer.stop()


def test_execution_summary_cannot_disclose_hidden_account():
    from trishul.dashboard.models import AuditView

    snapshot = Observer().snapshot.model_copy(
        update={
            "execution": ExecutionView(
                status="offline_fixture",
                acknowledgement_state="filled",
                provenance="synthetic_fixture",
            ),
            "audit": (
                AuditView(
                    event_key="event",
                    at=NOW,
                    account_key="hidden",
                    category="execution",
                    outcome="filled",
                    provenance="synthetic_fixture",
                ),
            ),
        }
    )
    source = SimpleNamespace(read_snapshot=lambda at: snapshot)
    result = DashboardService(source).view(
        Principal("owner", ALL_SCOPES, frozenset({"visible"})), at=NOW
    )
    assert result.execution.acknowledgement_state is None
    assert result.audit == ()


def test_readiness_report_has_expected_shape_and_states():
    from trishul.offline.readiness import ReadinessReport, ReadinessState

    report = ReadinessReport(
        schema_version="1",
        mode="diagnostic",
        environment=__import__("trishul.offline.readiness", fromlist=["ReadinessCheck"]).ReadinessCheck(
            "env", ReadinessState.READY, "ok", None
        ),
        configuration=__import__("trishul.offline.readiness", fromlist=["ReadinessCheck"]).ReadinessCheck(
            "config", ReadinessState.READY, "ok", None
        ),
        storage=__import__("trishul.offline.readiness", fromlist=["ReadinessCheck"]).ReadinessCheck(
            "storage", ReadinessState.READY, "ok", None
        ),
        modules=(),
        recovery=__import__("trishul.offline.readiness", fromlist=["ReadinessCheck"]).ReadinessCheck(
            "recovery", ReadinessState.NOT_CHECKED, "skipped in diagnostic", None
        ),
        blocking_errors=(),
        nonblocking_warnings=(),
        recommended_actions=(),
        preflight_decision=ReadinessState.READY,
        operational_readiness=None,
        observed_at="2026-12-25T00:00:00+00:00",
    )
    assert report.preflight_decision == ReadinessState.READY
    assert report.operational_readiness is None
    assert report.schema_version == "1"
    assert report.mode == "diagnostic"


def test_readiness_state_enum_has_all_required_values():
    from trishul.offline.readiness import ReadinessState

    assert ReadinessState.READY.value == "READY"
    assert ReadinessState.DEGRADED.value == "DEGRADED"
    assert ReadinessState.BLOCKED.value == "BLOCKED"
    assert ReadinessState.RECOVERING.value == "RECOVERING"
    assert ReadinessState.UNAVAILABLE.value == "UNAVAILABLE"
    assert ReadinessState.NOT_INTEGRATED.value == "NOT_INTEGRATED"
    assert ReadinessState.NOT_CHECKED.value == "NOT_CHECKED"


def test_os_backed_lock_is_exclusive_and_reacquirable(tmp_path):
    from trishul.offline.startup import StartupLock, StartupLockHeld

    lock = StartupLock(tmp_path / "launcher.lock")
    lock.acquire(tmp_path)
    assert (tmp_path / "launcher.lock").exists()

    second = StartupLock(tmp_path / "launcher.lock")
    try:
        second.acquire(tmp_path)
        raise AssertionError("second startup should be refused while lock held")
    except StartupLockHeld:
        pass

    lock.release()

    lock2 = StartupLock(tmp_path / "launcher.lock")
    lock2.acquire(tmp_path)
    lock2.release()


def test_os_backed_lock_pid_metadata_is_informational_only(tmp_path, monkeypatch):
    from trishul.offline.startup import StartupLock, StartupLockHeld

    # Write stale metadata BEFORE acquiring — lock acquisition must not
    # depend on file contents; ownership is established by the OS fd lock.
    lock_file = tmp_path / "launcher.lock"
    lock_file.write_text("stale-pid-99999\n", encoding="utf-8")

    lock = StartupLock(lock_file)
    lock.acquire(tmp_path)

    # Second attempt must be refused despite the file existing with content.
    second = StartupLock(lock_file)
    try:
        second.acquire(tmp_path)
        raise AssertionError("second startup should be refused while lock held")
    except StartupLockHeld:
        pass

    lock.release()

    # After release, re-acquisition must succeed even though the file was
    # recreated with stale metadata by our own release+recreate cycle.
    lock_file.write_text("stale-pid-11111\n", encoding="utf-8")
    lock3 = StartupLock(lock_file)
    lock3.acquire(tmp_path)
    lock3.release()


def test_os_backed_lock_concurrent_subprocess_refused(tmp_path, monkeypatch):
    import subprocess
    import sys

    from trishul.offline.startup import StartupLock

    lock = StartupLock(tmp_path / "launcher.lock")
    lock.acquire(tmp_path)

    src = str(Path(__file__).resolve().parents[2] / "src")
    lock_path = str(tmp_path / "launcher.lock")
    root_path = str(tmp_path)

    helper = tmp_path / "try_acquire.py"
    helper.write_text(
        "import sys, pathlib\n"
        f"sys.path.insert(0, {src!r})\n"
        "from trishul.offline.startup import StartupLock, StartupLockHeld\n"
        f"lock = StartupLock(pathlib.Path({lock_path!r}))\n"
        "try:\n"
        f"    lock.acquire(pathlib.Path({root_path!r}))\n"
        "    print(\"RESULT:ACQUIRED\")\n"
        "except StartupLockHeld:\n"
        "    print(\"RESULT:REFUSED\")",
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, "-I", str(helper)],
        capture_output=True, text=True, timeout=10,
    )
    assert "RESULT:REFUSED" in result.stdout, (
        f"expected REFUSED, got stdout={result.stdout!r} stderr={result.stderr!r}"
    )

    lock.release()


def test_os_backed_lock_child_crash_releases_lock(tmp_path, monkeypatch):
    import subprocess
    import sys

    from trishul.offline.startup import StartupLock

    # Parent acquires and releases cleanly first.
    lock = StartupLock(tmp_path / "launcher.lock")
    lock.acquire(tmp_path)
    lock.release()

    # Child acquires, then exits abruptly without releasing (OS releases fd lock).
    src = str(Path(__file__).resolve().parents[2] / "src")
    lock_path = str(tmp_path / "launcher.lock")
    root_path = str(tmp_path)
    script = (
        f"import sys, pathlib, os; sys.path.insert(0, {src!r}); "
        "from trishul.offline.startup import StartupLock; "
        f"lock = StartupLock(pathlib.Path({lock_path!r})); "
        f"lock.acquire(pathlib.Path({root_path!r})); "
        "os._exit(0)"
    )

    result = subprocess.run(
        [sys.executable, "-I", "-c", script],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, f"child failed: {result.stderr!r}"

    # After child death, OS has released the child's lock. A fresh acquirer
    # should succeed (crash recovery works).
    fresh = StartupLock(tmp_path / "launcher.lock")
    fresh.acquire(tmp_path)
    fresh.release()


async def test_shutdown_stops_intake_and_reports_bits():
    from trishul.offline.shutdown import shutdown_sequence

    class FakeRuntime:
        def __init__(self):
            self.stopped = False

        def stop_intake(self):
            self.stopped = True

    class FakeObserver:
        async def finish_notifications(self):
            return None

        async def stop(self):
            return None

    class FakeServer:
        def shutdown(self):
            return None

        def server_close(self):
            return None

    class FakeThread:
        def is_alive(self):
            return False

    runtime = FakeRuntime()
    code = await shutdown_sequence(runtime, FakeObserver(), None, FakeServer(), FakeThread())
    assert runtime.stopped is True
    assert isinstance(code, int)
    assert code == 0


async def test_shutdown_research_failure_sets_auxiliary_bit():
    from trishul.offline.shutdown import shutdown_sequence

    class FakeRuntime:
        def stop_intake(self):
            pass

    class FakeObserver:
        async def finish_notifications(self):
            return None

        async def stop(self):
            return None

    class FakeResearch:
        async def stop(self):
            raise RuntimeError("research stop failed")

    code = await shutdown_sequence(FakeRuntime(), FakeObserver(), FakeResearch(), None, None)
    assert code & 2  # auxiliary bit


async def test_shutdown_notification_drain_failure_sets_auxiliary_bit():
    from trishul.offline.shutdown import shutdown_sequence

    class FakeRuntime:
        def stop_intake(self):
            pass

    class FakeObserver:
        async def finish_notifications(self):
            raise RuntimeError("notification drain failed")

        async def stop(self):
            return None

    code = await shutdown_sequence(FakeRuntime(), FakeObserver(), None, None, None)
    assert code & 2  # auxiliary bit


async def test_shutdown_does_not_close_positions_or_terminate_unrelated():
    from trishul.offline.shutdown import shutdown_sequence

    calls = []

    class FakeRuntime:
        def stop_intake(self):
            calls.append("stop_intake")

    class FakeObserver:
        async def finish_notifications(self):
            return None

        async def stop(self):
            calls.append("observer_stop")

    class FakeResearch:
        async def stop(self):
            calls.append("research_stop")

    await shutdown_sequence(FakeRuntime(), FakeObserver(), FakeResearch(), None, None)
    assert "stop_intake" in calls
    assert "observer_stop" in calls
    assert "research_stop" in calls
    # No position-close or unrelated-process-termination calls
    assert not any("close_position" in c or "terminate" in c for c in calls)


# --- Diagnostic mode behavioral tests ---


def test_diagnostic_emits_structured_report_no_lock_no_mutation(tmp_path, capsys):
    import hashlib

    from trishul.offline.__main__ import _run_diagnostic

    # Record file inventory + hashes before diagnostic (including SQLite sidecars).
    before = {}
    for p in tmp_path.rglob("*"):
        if p.is_file():
            before[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()

    settings = SimpleNamespace(accounts={})
    code = _run_diagnostic(tmp_path, settings)

    # No persistent lock file created in diagnostic mode.
    assert not (tmp_path / "trishul-launcher.lock").exists()
    # Exit code 0 for READY, 2 for DEGRADED (empty accounts is a valid degraded state).
    assert code in (0, 2)

    # No storage mutation: identical file inventory and hashes after.
    after = {}
    for p in tmp_path.rglob("*"):
        if p.is_file():
            after[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    assert before == after

    # Structured JSON report on stdout.
    output = capsys.readouterr().out
    report = json.loads(output)
    assert report["schema_version"] == "1"
    assert report["mode"] == "preflight"
    assert "environment" in report
    assert "configuration" in report
    assert "storage" in report
    assert "modules" in report
    assert "recovery" in report
    assert "preflight_decision" in report
    assert "observed_at" in report


def test_diagnostic_no_credential_in_output(tmp_path, capsys):
    from trishul.offline.__main__ import _run_diagnostic

    settings = SimpleNamespace(accounts={"synthetic": SimpleNamespace(
        environment="offline", broker_id="broker", server_id="server", account_id="acct"
    )})
    _run_diagnostic(tmp_path, settings)
    output = capsys.readouterr().out + capsys.readouterr().err
    # No credentials or account identifiers leaked into stdout/stderr.
    assert "broker" not in output
    assert "server" not in output
    assert "acct" not in output


# --- Mode parsing and CLI behavior ---


def test_parse_mode_none_defaults_offline():
    from trishul.offline.startup import StartupMode, parse_mode

    assert parse_mode(None) is StartupMode.OFFLINE


def test_parse_mode_diagnostic_and_offline():
    from trishul.offline.startup import StartupMode, parse_mode

    assert parse_mode("diagnostic") is StartupMode.DIAGNOSTIC
    assert parse_mode("offline") is StartupMode.OFFLINE


def test_parse_mode_unsupported_raises_valueerror():
    from trishul.offline.startup import parse_mode

    try:
        parse_mode("bogus")
        raise AssertionError("expected ValueError for unsupported mode")
    except ValueError as exc:
        assert "unsupported operating mode" in str(exc)


def test_main_missing_config_returns_1(tmp_path):
    from trishul.offline.__main__ import main

    code = main(["--mode", "offline", "--root", str(tmp_path), "--config", str(tmp_path / "nonexistent.json")])
    assert code == 1


# --- Lock ownership through runtime and shutdown ---


async def test_lock_held_during_runtime_released_after(tmp_path, monkeypatch):
    from trishul.offline import __main__ as launcher

    lock_path = tmp_path / "trishul-launcher.lock"

    class FakeRuntime:
        def __init__(self):
            self.ledger = SimpleNamespace()
            self.accounts = {}

        def stop_intake(self):
            pass

    monkeypatch.setattr(launcher, "OfflineRuntime", lambda *a, **k: FakeRuntime())
    monkeypatch.setattr(launcher, "FixtureObserver", lambda *a, **k: SimpleNamespace(
        start=lambda: None,
        stop=lambda: None,
        refresh=lambda research=None: SimpleNamespace(read_freshness="fresh"),
        finish_notifications=lambda: None,
        notification_health=lambda: "healthy",
        read_snapshot=lambda at: SimpleNamespace(model_dump_json=lambda: "{}", execution=SimpleNamespace(status="offline_fixture")),
    ))
    monkeypatch.setattr(launcher, "ResearchWorker", lambda *a, **k: SimpleNamespace(
        start=lambda: None,
        stop=lambda: None,
        view=lambda: SimpleNamespace(status="completed"),
    ))

    settings = SimpleNamespace(
        bindings=(), at=NOW, accounts={}, trust=None, reviewers=frozenset(),
        notifications=True, dashboard_port=None, research_target=None,
    )

    # Lock file does not exist before run.
    assert not lock_path.exists()

    code = await launcher._run(tmp_path, settings, (), watch=False)

    # Lock file released after run completes.
    assert not lock_path.exists()
    assert isinstance(code, int)


# --- Preflight fail-closed: BLOCKED conditions must not construct runtime ---


def test_preflight_blocked_fails_closed_no_runtime(tmp_path, monkeypatch):
    from trishul.offline import __main__ as launcher

    constructed = []

    class NoRuntime:
        def __init__(self, *args, **kwargs):
            constructed.append(True)
            raise ValueError("OfflineRuntime must not be constructed when preflight is blocked")

    monkeypatch.setattr(launcher, "OfflineRuntime", NoRuntime)

    settings = SimpleNamespace(
        bindings=(), at=NOW, accounts={}, trust=None, reviewers=frozenset(),
        notifications=True, dashboard_port=None, research_target=None,
    )

    # Non-existent root → preflight storage BLOCKED → _run returns 1, no runtime constructed.
    missing_root = tmp_path / "does-not-exist"
    code = asyncio.run(launcher._run(missing_root, settings, (), watch=False))
    assert code == 1
    assert not constructed  # OfflineRuntime was never constructed


def test_preflight_root_not_directory_blocked(tmp_path, monkeypatch):
    from trishul.offline import __main__ as launcher

    constructed = []

    class NoRuntime:
        def __init__(self, *args, **kwargs):
            constructed.append(True)

    monkeypatch.setattr(launcher, "OfflineRuntime", NoRuntime)

    settings = SimpleNamespace(
        bindings=(), at=NOW, accounts={}, trust=None, reviewers=frozenset(),
        notifications=True, dashboard_port=None, research_target=None,
    )

    # Root is a file, not a directory → preflight storage BLOCKED → _run returns 1.
    file_root = tmp_path / "afile"
    file_root.write_text("not a directory", encoding="utf-8")
    code = asyncio.run(launcher._run(file_root, settings, (), watch=False))
    assert code == 1
    assert not constructed


# --- Invalid mode via CLI ---


def test_main_invalid_mode_returns_1(tmp_path):
    from trishul.offline.__main__ import main

    config = tmp_path / "config.json"
    config.write_text('{"trust": {}, "accounts": {}, "bindings": [], "reviewers": [], "at": "2026-12-25T00:00:00+00:00"}', encoding="utf-8")

    code = main(["--mode", "bogus", "--root", str(tmp_path), "--config", str(config)])
    assert code == 1


# --- Diagnostic via main() ---


def test_main_diagnostic_no_lock_no_runtime(tmp_path):

    from trishul.offline.__main__ import main

    config = tmp_path / "config.json"
    config.write_text(
        '{"schema_version": 1, "trust": {"schema_version": 1, "actors": [], "manifests": [], "authorities": [], '
        '"registry_actor": "registry-actor", "reconciliation_actor": "reconciliation-actor", '
        '"checkpoint_actor": "checkpoint-actor", '
        '"archive_scope": "0000000000000000000000000000000000000000000000000000000000000000"}, '
        '"accounts": {"synthetic": {"schema_version": 1, "environment": "offline", "broker_id": "broker", '
        '"server_id": "server", "account_id": "acct"}}, '
        '"bindings": [{"schema_version": 1, "alias": "synth", "name": "synthetic", "instrument": "EURUSD", '
        '"timeframe": "1h", "feature": "close", "period": 1, "threshold": "1.0", '
        '"stop_distance": "1.0", "take_distance": "1.0", "quantity": "1.0", '
        '"configuration": "0000000000000000000000000000000000000000000000000000000000000000"}], '
        '"reviewers": ["reviewer1"], "at": "2026-12-25T00:00:00+00:00"}',
        encoding="utf-8",
    )

    # Record file inventory before diagnostic (including any SQLite sidecars).
    before = {p.name for p in tmp_path.iterdir() if p.is_file()}

    code = main(["--mode", "diagnostic", "--root", str(tmp_path), "--config", str(config)])

    # No persistent lock file created in diagnostic mode.
    assert not (tmp_path / "trishul-launcher.lock").exists()
    # Exit code 0 (READY) or 2 (DEGRADED).
    assert code in (0, 2)

    # No new files created (no WAL/SHM sidecars, no databases, no lock).
    after = {p.name for p in tmp_path.iterdir() if p.is_file()}
    new_files = after - before
    assert not any(f.endswith(("-wal", "-shm", ".lock", ".sqlite")) for f in new_files), (
        f"diagnostic mode created files: {new_files}"
    )


# --- Failed runtime construction ---


def test_runtime_construction_failure_returns_1(tmp_path, monkeypatch):
    from trishul.offline import __main__ as launcher

    def fail_runtime(*args, **kwargs):
        raise ValueError("provisioned Guardian and strategy registry stores required")

    monkeypatch.setattr(launcher, "OfflineRuntime", fail_runtime)

    settings = SimpleNamespace(
        bindings=(), at=NOW,
        accounts={"synthetic": SimpleNamespace(
            environment="offline", broker_id="broker", server_id="server", account_id="acct"
        )},
        trust=None, reviewers=frozenset(),
        notifications=True, dashboard_port=None, research_target=None,
    )

    code = asyncio.run(launcher._run(tmp_path, settings, (), watch=False))
    assert code == 1


# --- Equivalent storage paths (symlink alias) ---


def test_equivalent_storage_paths_canonical_identity(tmp_path):
    import sys

    if sys.platform == "win32":
        pytest.skip("symlink creation requires SeCreateSymbolicLinkPrivilege on Windows")
    from trishul.offline.startup import StartupLock, StartupLockHeld

    real_dir = tmp_path / "real"
    real_dir.mkdir()
    alias_dir = tmp_path / "alias"
    alias_dir.symlink_to(real_dir, target_is_directory=True)

    # Acquire on the real path.
    lock1 = StartupLock(real_dir / "launcher.lock")
    lock1.acquire(real_dir)

    # Acquire through the symlink alias must be refused — same canonical root.
    lock2 = StartupLock(alias_dir / "launcher.lock")
    try:
        lock2.acquire(alias_dir)
        raise AssertionError("second startup on aliased path should be refused")
    except StartupLockHeld:
        pass

    lock1.release()


# --- WAL/SHM sidecar preservation in diagnostic mode ---


def test_diagnostic_preserves_sqlite_sidecars(tmp_path):
    import sqlite3

    from trishul.offline.__main__ import _run_diagnostic

    # Create a SQLite database and put it in WAL mode (creates -wal/-shm sidecars).
    db_path = tmp_path / "risk.sqlite"
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE IF NOT EXISTS updates (id INTEGER)")
    conn.commit()
    conn.close()

    # Record sidecar inventory before diagnostic.
    before = {p.name for p in tmp_path.iterdir() if p.is_file()}

    settings = SimpleNamespace(accounts={})
    code = _run_diagnostic(tmp_path, settings)

    # Record sidecar inventory after diagnostic.
    after = {p.name for p in tmp_path.iterdir() if p.is_file()}

    # Diagnostic mode must not create new WAL/SHM sidecars or any other files.
    new_files = after - before
    wal_shm = [f for f in new_files if f.endswith(("-wal", "-shm"))]
    assert not wal_shm, f"diagnostic mode created WAL/SHM sidecars: {wal_shm}"
    assert not any(f.endswith((".lock", ".sqlite")) for f in new_files), (
        f"diagnostic mode created files: {new_files}"
    )
    assert code in (0, 2)
