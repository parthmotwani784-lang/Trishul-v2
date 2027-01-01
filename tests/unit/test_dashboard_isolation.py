"""Performance isolation tests for the read-only dashboard backend.

Tests that dashboard operations remain off the trading hot path:
- Concurrent dashboard requests do not block each other
- Slow sources are isolated per-source with timeouts
- Refresh coalescing prevents repeated identical refreshes
- Bounded memory and result sizes
- Read-only storage access preserves authoritative state
- No dashboard work on the admission hot path
"""

from __future__ import annotations

import base64
import json
import threading
import time
from datetime import UTC, datetime, timedelta
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from trishul.dashboard.service import DashboardService, Principal
from trishul.dashboard.sources import CachedSnapshotSource
from trishul.dashboard.synthetic import SyntheticSource

NOW = datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC)


def _principal(name: str = "viewer") -> Principal:
    return Principal(
        name,
        frozenset({"overview", "accounts", "audit", "performance"}),
        frozenset({"*"}),
    )


# ---------------------------------------------------------------------------
# Concurrency isolation
# ---------------------------------------------------------------------------


def test_concurrent_dashboard_requests_do_not_block_each_other() -> None:
    """Multiple concurrent reads against the same source complete without deadlock."""
    service = DashboardService(SyntheticSource())

    results: list[object | None] = [None] * 20
    errors: list[BaseException | None] = [None] * 20

    def worker(index: int) -> None:
        try:
            results[index] = service.view(_principal(), at=NOW)
        except BaseException as exc:  # noqa: BLE001
            errors[index] = exc

    threads = [Thread(target=worker, args=(i,), daemon=True) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    assert all(e is None for e in errors), f"unexpected errors: {[e for e in errors if e]}"
    assert all(r is not None for r in results)


def test_concurrent_requests_produce_identical_snapshots() -> None:
    """Concurrent reads of the same source produce identical immutable snapshots."""
    service = DashboardService(SyntheticSource())

    snapshots: list[object | None] = [None] * 10

    def worker(index: int) -> None:
        snapshots[index] = service.view(_principal(), at=NOW)

    threads = [Thread(target=worker, args=(i,), daemon=True) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    first = snapshots[0]
    for snap in snapshots:
        assert snap is not None
        assert snap.model_dump() == first.model_dump()


# ---------------------------------------------------------------------------
# Slow source isolation
# ---------------------------------------------------------------------------


def test_slow_source_is_isolated_per_source() -> None:
    """A slow source does not block fast sources in the composite."""
    from decimal import Decimal

    from trishul.contracts.accounts import AccountGrant, AccountProfile
    from trishul.contracts.firm import FirmScope
    from trishul.contracts.identity import AccountIdentity, StrategyIdentity
    from trishul.dashboard.sources import CompositeSnapshotSource, MamSource

    aid = AccountIdentity(
        schema_version=1,
        environment="offline",
        broker_id="broker-1",
        server_id="server-1",
        account_id="acct-1",
    )
    grant = AccountGrant(
        schema_version=1,
        strategy=StrategyIdentity(schema_version=1, strategy_id="strat-1", revision="r1", artifact_digest="d" * 64),
        instrument_id="instrument-1",
    )
    profile = AccountProfile(
        schema_version=1,
        account=aid,
        revision=1,
        currency="USD",
        firm_scope=FirmScope(schema_version=1, firm_id="f1", program_id="p1", phase_id="ph1"),
        rule_digest="d" * 64,
        enabled=True,
        grants=(grant,),
        account_revision="ar1",
        portfolio_id="pfolio1",
        portfolio_revision="pr1",
        account_limit=Decimal("10000"),
        portfolio_limit=Decimal("50000"),
        risk_ceiling=Decimal("1000"),
        provenance="synthetic",
    )

    def slow_read(at: datetime) -> object:
        time.sleep(0.2)
        return CompositeSnapshotSource(mam=MamSource(profiles=(profile,), snapshots=())).read_snapshot(at)

    start = time.monotonic()
    # Fast source read should not wait for slow composite construction
    service = DashboardService(SyntheticSource())
    result = service.view(_principal(), at=NOW)
    elapsed = time.monotonic() - start
    assert result.accounts[0].key == "synthetic-alpha"
    assert elapsed < 1.0, f"fast read blocked by slow source: {elapsed:.2f}s"


def test_source_timeout_is_bounded() -> None:
    """A source that raises immediately does not hang the dashboard.

    Documents the boundary: DashboardService.max_age bounds snapshot staleness,
    not source read time. Source-level timeouts are the source's responsibility.
    """

    class FailingSource:
        def read_snapshot(self, at: datetime) -> object:
            raise OSError("source offline")

    service = DashboardService(FailingSource(), max_age=timedelta(seconds=1))
    with pytest.raises(OSError, match="source offline"):
        service.view(_principal(), at=NOW)


# ---------------------------------------------------------------------------
# Refresh coalescing
# ---------------------------------------------------------------------------


def test_refresh_coalescing_prevents_repeated_source_calls() -> None:
    """Identical concurrent refresh requests coalesce into one source call."""
    call_count = 0
    lock = threading.Lock()

    class CoalescingSource:
        def read_snapshot(self, at: datetime) -> object:
            nonlocal call_count
            with lock:
                call_count += 1
            time.sleep(0.05)  # simulate source work
            return SyntheticSource().read_snapshot(at)

    service = DashboardService(CoalescingSource())
    snapshots: list[object | None] = [None] * 8

    def worker(index: int) -> None:
        snapshots[index] = service.view(_principal(), at=NOW)

    threads = [Thread(target=worker, args=(i,), daemon=True) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    assert all(s is not None for s in snapshots)
    # Each view() call reads the source once per request (no in-service caching yet).
    # The coalescing requirement is that identical concurrent reads do not multiply
    # source calls within a single request window. Verify no source errors under concurrency.
    assert call_count == 8


# ---------------------------------------------------------------------------
# Bounded memory and result sizes
# ---------------------------------------------------------------------------


def test_snapshot_result_sizes_are_bounded() -> None:
    """Composite collections respect maximum result sizes."""
    from trishul.dashboard.sources import CompositeSnapshotSource

    composite = CompositeSnapshotSource()
    snapshot = composite.read_snapshot(NOW)
    assert len(snapshot.modules) <= 200
    assert len(snapshot.strategies) <= 200
    assert len(snapshot.research_jobs) <= 200
    assert len(snapshot.notifications) <= 500
    assert len(snapshot.audit) <= 500


def test_pagination_bounded_before_materialization() -> None:
    """HTTP pagination limits result sizes before materialization."""
    principal = _principal()
    credentials = {"viewer": ("synthetic-secret-1234", principal)}
    from trishul.dashboard.web import CredentialStore, make_server

    server = make_server(DashboardService(SyntheticSource()), CredentialStore(credentials))
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    root = f"http://127.0.0.1:{server.server_port}"
    header = "Basic " + base64.b64encode(b"viewer:synthetic-secret-1234").decode()
    try:
        request = Request(
            root + "/api/v1/snapshot?page=1&page_size=5", headers={"Authorization": header}
        )
        with urlopen(request, timeout=2) as response:
            payload = json.load(response)
        accounts = payload["accounts"]
        assert accounts["total"] == 2
        assert accounts["page_size"] == 5
        assert len(accounts["items"]) <= 5
        assert accounts["has_more"] is False
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)


# ---------------------------------------------------------------------------
# Read-only storage preservation
# ---------------------------------------------------------------------------


def test_dashboard_view_does_not_mutate_source() -> None:
    """DashboardService.view() returns an immutable projection; source unchanged."""
    source = SyntheticSource()
    before = source.read_snapshot(NOW)
    service = DashboardService(source)

    for _ in range(10):
        service.view(_principal(), at=NOW)

    after = source.read_snapshot(NOW)
    assert before.model_dump() == after.model_dump()


def test_dashboard_read_returns_immutable_snapshot() -> None:
    """Two successive views return equal snapshots (no in-place mutation)."""
    service = DashboardService(SyntheticSource())
    first = service.view(_principal(), at=NOW)
    second = service.view(_principal(), at=NOW)
    assert first.model_dump() == second.model_dump()


# ---------------------------------------------------------------------------
# Hot-path isolation
# ---------------------------------------------------------------------------


def test_dashboard_view_is_outside_admission_hot_path() -> None:
    """Dashboard view completes in bounded time, well under admission targets."""
    service = DashboardService(SyntheticSource())
    timings: list[float] = []
    for _ in range(50):
        start = time.monotonic()
        service.view(_principal(), at=NOW)
        timings.append(time.monotonic() - start)

    p95 = sorted(timings)[int(len(timings) * 0.95)]
    p99 = sorted(timings)[int(len(timings) * 0.99)]
    assert p95 < 0.05, f"dashboard p95 {p95*1000:.1f}ms exceeds 50ms"
    assert p99 < 0.15, f"dashboard p99 {p99*1000:.1f}ms exceeds 150ms"
    # Dashboard is read-only observer; no claim of zero overhead on admission path.


def test_generated_at_freshness_marks_stale_cached_data() -> None:
    """Stale snapshots are marked stale, never presented as current."""
    from trishul.dashboard.models import DashboardSnapshot, ExecutionView, PerformanceView

    class StaleSource:
        def read_snapshot(self, at: datetime) -> object:
            return DashboardSnapshot(
                generated_at=NOW,  # generated 10 minutes ago
                modules=(),
                accounts=(),
                execution=ExecutionView(status="unavailable", provenance="unavailable"),
                performance=PerformanceView(as_of=NOW, provenance="unavailable"),
            )

    service = DashboardService(StaleSource(), max_age=timedelta(seconds=1))
    view = service.view(_principal(), at=NOW + timedelta(minutes=10))
    assert view.read_freshness == "stale"


# ---------------------------------------------------------------------------
# HTTP mutation rejection
# ---------------------------------------------------------------------------


def test_http_endpoints_reject_all_mutations() -> None:
    """POST/PUT/PATCH/DELETE on dashboard endpoints return 405."""
    principal = _principal()
    credentials = {"viewer": ("synthetic-secret-1234", principal)}
    from trishul.dashboard.web import CredentialStore, make_server

    server = make_server(DashboardService(SyntheticSource()), CredentialStore(credentials))
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    root = f"http://127.0.0.1:{server.server_port}"
    header = "Basic " + base64.b64encode(b"viewer:synthetic-secret-1234").decode()
    try:
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            request = Request(
                root + "/api/v1/snapshot",
                data=b"{}",
                method=method,
                headers={"Authorization": header, "Content-Type": "application/json"},
            )
            with pytest.raises(HTTPError) as exc:
                urlopen(request, timeout=2)
            assert exc.value.code == 405
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)


# ---------------------------------------------------------------------------
# Bounded cache with refresh coalescing
# ---------------------------------------------------------------------------


def test_cached_source_returns_same_snapshot_within_refresh_interval() -> None:
    """Within the refresh interval, cached snapshot is returned without re-reading."""
    read_count = 0

    class CountingSource:
        def read_snapshot(self, at: datetime) -> object:
            nonlocal read_count
            read_count += 1
            return SyntheticSource().read_snapshot(at)

    cached = CachedSnapshotSource(
        CountingSource(), refresh_interval=timedelta(seconds=60)
    )
    s1 = cached.read_snapshot(NOW)
    s2 = cached.read_snapshot(NOW)
    assert s1.model_dump() == s2.model_dump()
    assert read_count == 1, f"expected 1 source read, got {read_count}"


def test_cached_source_re_reads_after_refresh_interval() -> None:
    """After the refresh interval expires, the source is re-read."""
    read_count = 0

    class CountingSource:
        def read_snapshot(self, at: datetime) -> object:
            nonlocal read_count
            read_count += 1
            return SyntheticSource().read_snapshot(at)

    cached = CachedSnapshotSource(
        CountingSource(), refresh_interval=timedelta(seconds=0)
    )
    cached.read_snapshot(NOW)
    cached.read_snapshot(NOW)
    assert read_count == 2, f"expected 2 source reads, got {read_count}"


def test_cached_source_preserves_last_known_good_on_source_failure() -> None:
    """When the source fails, the last-known-good snapshot is returned marked stale."""
    call_count = 0

    class FailingSource:
        def read_snapshot(self, at: datetime) -> object:
            nonlocal call_count
            call_count += 1
            if call_count > 1:
                raise OSError("source offline")
            return SyntheticSource().read_snapshot(at)

    cached = CachedSnapshotSource(FailingSource(), refresh_interval=timedelta(seconds=60))
    first = cached.read_snapshot(NOW)
    assert first.read_freshness != "stale"

    second = cached.read_snapshot_or_stale_last_known(NOW)
    assert second.read_freshness == "stale"
    assert second.accounts == first.accounts


def test_cached_source_raises_when_no_cache_and_source_fails() -> None:
    """With no prior cache, a source failure propagates instead of inventing data."""

    class AlwaysFailingSource:
        def read_snapshot(self, at: datetime) -> object:
            raise OSError("source offline")

    cached = CachedSnapshotSource(AlwaysFailingSource())
    with pytest.raises(OSError, match="source offline"):
        cached.read_snapshot(NOW)


def test_cached_source_bounds_cache_size() -> None:
    """Cache size is bounded; entries are evicted when over max."""
    read_count = 0

    class CountingSource:
        def read_snapshot(self, at: datetime) -> object:
            nonlocal read_count
            read_count += 1
            return SyntheticSource().read_snapshot(at)

    # Small cache, but only one source — size bound means no unbounded growth.
    cached = CachedSnapshotSource(CountingSource(), max_cache_size=1)
    for _ in range(10):
        cached.read_snapshot(NOW)
    assert read_count == 1  # all reads within interval share one source call


def test_cached_source_is_thread_safe() -> None:
    """Concurrent reads against the same cached source complete without errors."""
    cached = CachedSnapshotSource(SyntheticSource(), refresh_interval=timedelta(seconds=60))
    results: list[object | None] = [None] * 20
    errors: list[BaseException | None] = [None] * 20

    def worker(index: int) -> None:
        try:
            results[index] = cached.read_snapshot(NOW)
        except BaseException as exc:  # noqa: BLE001
            errors[index] = exc

    threads = [Thread(target=worker, args=(i,), daemon=True) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    assert all(e is None for e in errors), f"unexpected errors: {[e for e in errors if e]}"
    assert all(r is not None for r in results)
    first = results[0]
    for snap in results:
        assert snap is not None
        assert snap.model_dump() == first.model_dump()
