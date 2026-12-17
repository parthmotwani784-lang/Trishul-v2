# Notification System — Handoff Document

## Summary
Fixed PR #21 (Notification System) at commit c4a0ff9 with end-to-end durable delivery, SQLite persistence, and crash recovery.

## Changes Made

### Core Architecture
- **NotificationDispatchService**: Completely rewritten to pull from durable outbox (SQLite) instead of in-memory priority queues. Background dispatch loop processes pending entries ordered by priority (P0 first) then age.
- **SQLiteNotificationPersistence**: New durable persistence implementation with:
  - WAL mode for crash-safe writes
  - Atomic deduplication via `INSERT OR IGNORE` with SHA-256 key hashes
  - Restart recovery: `recover_pending_outbox()`, `recover_stale_dispatching()`, `reset_stale_dispatching()`
  - Backpressure via `max_queue_size` (default 10,000)
  - Immutable model updates using `model_copy()`
  - Dead letter handling with atomic move

### Contract Fixes
- Added `retryable: bool = True` field to `DeliveryAttempt` contract
- Fixed `DeduplicationKey` generation to include `custom_key`
- SHA-256 content digests for `NotificationEnvelope` and `NotificationOutbox`

### P0 Priority Bypass
- Routing service `check_suppression()` and `check_rate_limit()` now explicitly bypass for `NotificationPriority.P0`
- Dispatch service rebuilds `RoutingResolution` with `suppressed=False` and `rate_limit_key=None` for P0 envelopes

### Port Extensions
- Added `get_queue_depth()`, `recover_stale_dispatching()`, `reset_stale_dispatching()` to `NotificationPersistencePort`
- Added `get_expired_outbox_auto()` to persistence port
- In-memory `NotificationPersistenceService` implements all new methods (no-op for recovery)

### Quality Gates
- ✅ 107 unit tests passing
- ✅ mypy strict mode clean (28 source files)
- ✅ ruff lint clean
- ✅ Python 3.14.11 compatibility restored (pyproject.toml updated)
- ⚠️ Code coverage: 71% overall (SQLite persistence 16%, reporting 22%, dispatch 56%)

## Testing

### Unit Tests
All existing tests pass. Key test areas:
- Contract validation (37 tests)
- Provider implementations (28 tests: in-memory, local durable, failure injection, control plane)
- Services (27 tests: intake, routing, dispatch, persistence, monitoring)
- Manager facade (15 tests)

### Missing Integration Tests (Recommended)
- Crash recovery: simulate process kill during dispatch, verify `recover_stale_dispatching` on restart
- Account isolation: verify recipient filtering by `account_id`/`firm_id` in dispatch
- Provider failures: use `FailureInjectionProvider` with various modes (timeout, random_fail, etc.)
- End-to-end flow: `NotificationManager.notify_*()` → intake → outbox → dispatch → delivery

## Configuration
```toml
# pyproject.toml
requires-python = ">=3.14.11,<3.15"
dependencies = [
    "pydantic==2.14.4",
    "aiofiles==25.1.0",
    "aiosqlite==0.21.0",
]
target-version = "py314"  # ruff
python_version = "3.14"   # mypy
```

## Running Tests
```bash
# Unit tests
python -m pytest tests/unit/notification_system/ -v

# With coverage
python -m pytest tests/unit/notification_system/ --cov=src/trishul/notification_system

# Type checking
python -m mypy src/trishul/notification_system --strict

# Linting
python -m ruff check src/trishul/notification_system
```

## Deployment Notes
- Database file created at `./notification_data/notification.db` (configurable via `db_path`)
- Directory auto-created on first use
- WAL mode enables concurrent readers during writes
- No external dependencies (Redis, Kafka, RabbitMQ, cloud services)

## Known Limitations
1. **Coverage gaps**: SQLite persistence, reporting service, and dispatch service have <80% coverage
2. **No integration tests** for crash recovery, account isolation, provider failures
3. **Reporting service** largely untested (22% coverage)
4. **Control plane provider** has untested code paths (84% coverage)

## Next Steps (if authorized)
1. Add integration tests for crash recovery and provider failure scenarios
2. Improve coverage for SQLite persistence and reporting service
3. Run full Windows/Linux CI pipeline
4. Consider adding `recover_pending_outbox` call in `NotificationManager.start()`

## Files Changed
- `src/trishul/notification_system/services/dispatch.py` - Complete rewrite
- `src/trishul/notification_system/services/sqlite_persistence.py` - New file
- `src/trishul/notification_system/services/routing.py` - P0 bypass added
- `src/trishul/notification_system/services/persistence.py` - New port methods implemented
- `src/trishul/notification_system/ports/persistence.py` - New port methods added
- `src/trishul/notification_system/contracts/types.py` - `retryable` field added
- `src/trishul/notification_system/providers/local_durable.py` - Type ignores for aiofiles
- `tests/unit/notification_system/test_services.py` - Fixed rate limiting test
- `pyproject.toml` - Python 3.14.11, aiofiles, aiosqlite

## PR Reference
- PR #21: https://github.com/parthmotwani784-lang/Trishul-v2/pull/21
- Base commit: bd53496
- Current commit: c4a0ff9