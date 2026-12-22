"""Run the complete offline Guardian on a disposable pooled PostgreSQL adapter."""

import re
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from pathlib import Path
from queue import Empty, LifoQueue
from typing import Any

from trishul.risk_authority.guardian import GuardianLedger

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_VIEW = """(SELECT tablename AS name,'table' AS type
                  FROM pg_catalog.pg_tables WHERE schemaname=current_schema())"""
MONEY = {
    "portfolios": ("ceiling", "reserved", "committed"),
    "accounts": ("reserved", "committed"),
    "reservations": ("reserved", "committed", "filled"),
    "verified_exposure": ("external",),
    "verified_portfolio": ("external",),
    "verified_exposure_groups": ("quantity", "liability"),
}


class Row:
    def __init__(self, values: tuple[Any, ...], names: tuple[str, ...]) -> None:
        self.values, self.names = values, names

    def __getitem__(self, key: int | slice | str) -> Any:
        return self.values[self.names.index(key) if isinstance(key, str) else key]

    def __iter__(self) -> Iterator[Any]:
        return iter(self.values)


class Cursor:
    def __init__(self, cursor: Any) -> None:
        self.cursor = cursor
        self.names = tuple(d.name for d in cursor.description or ())
        self.rowcount: int = cursor.rowcount

    def fetchone(self) -> Row | None:
        row = self.cursor.fetchone()
        return None if row is None else Row(row, self.names)

    def fetchall(self) -> list[Row]:
        return [Row(row, self.names) for row in self.cursor.fetchall()]

    def __iter__(self) -> Iterator[Row]:
        return (Row(row, self.names) for row in self.cursor)


def query_sql(query: str, parameters: bool, isolation: str) -> str:
    if query == "BEGIN IMMEDIATE":
        return "BEGIN ISOLATION LEVEL " + isolation
    if query == "BEGIN":
        return "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY"
    query = {
        "PRAGMA application_id": "SELECT application FROM trial_metadata",
        "PRAGMA user_version": "SELECT version FROM trial_metadata",
    }.get(query, query)
    query = query.replace("sqlite_schema", SCHEMA_VIEW)
    if query.startswith("INSERT OR IGNORE "):
        query = query.replace("INSERT OR IGNORE ", "INSERT ", 1) + " ON CONFLICT DO NOTHING"
    return query.replace("%", "%%").replace("?", "%s") if parameters else query


def map_error(error: Any) -> sqlite3.OperationalError:
    # These SQLSTATEs prove that the statement did not succeed. The original
    # ledger still classifies any exception at COMMIT as an unknown outcome.
    code = getattr(error, "sqlstate", None)
    mapped = sqlite3.OperationalError("Isolated trial PostgreSQL SQLSTATE " + str(code))
    if code in {"40001", "40P01", "55P03"}:
        mapped.sqlite_errorcode = sqlite3.SQLITE_BUSY
    return mapped


class Connection:
    def __init__(self, connection: Any, error_type: Any, isolation: str, pool: Any) -> None:
        self.conn, self.error_type, self.isolation = connection, error_type, isolation
        self.pool = pool

    def execute(self, query: str, parameters: Sequence[Any] = ()) -> Cursor:
        try:
            sql = query_sql(query, bool(parameters), self.isolation)
            cursor = Cursor(self.conn.execute(sql, parameters if parameters else None))
            if query == "COMMIT" and self.pool.discard_commit_ack:
                self.pool.discard_commit_ack = False
                raise sqlite3.OperationalError(
                    "Synthetic discarded PostgreSQL commit acknowledgement"
                )
            return cursor
        except self.error_type as error:
            raise map_error(error) from error

    def executemany(self, query: str, parameters: Any) -> None:
        try:
            with self.conn.cursor() as cursor:
                cursor.executemany(query_sql(query, True, self.isolation), list(parameters))
        except self.error_type as error:
            raise map_error(error) from error


class Pool:
    def __init__(self, driver: Any, trial: Any, schema: str, isolation: str, capacity: int) -> None:
        self.driver, self.trial, self.schema, self.isolation = driver, trial, schema, isolation
        self.idle: LifoQueue[Any] = LifoQueue(capacity)
        self.discard_commit_ack = False
        try:
            for _ in range(capacity):
                self.idle.put_nowait(self.open())
        except BaseException:
            self.close()
            raise

    def open(self) -> Any:
        return self.driver.connect(
            hostaddr="127.0.0.1",
            port=self.trial.port,
            dbname="postgres",
            user="trial_app",
            password=self.trial.app_password,
            autocommit=True,
            connect_timeout=4,
            sslmode="disable",
            gssencmode="disable",
            options=f"-c search_path={self.schema},pg_catalog",
        )

    @contextmanager
    def checkout(self, *args: Any, **kwargs: Any) -> Iterator[Connection]:
        try:
            conn = self.idle.get(timeout=2)
        except Empty as error:
            mapped = sqlite3.OperationalError("Trial pool checkout deadline")
            mapped.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise mapped from error
        try:
            yield Connection(conn, self.driver.Error, self.isolation, self)
        finally:
            try:
                if conn.info.transaction_status:
                    conn.execute("ROLLBACK")
                if conn.closed or conn.broken:
                    raise self.driver.OperationalError("Broken trial lease")
            except self.driver.Error:
                conn.close()
                # Leave the pool smaller upon failed recovery, and do not retry the operation.
                try:
                    conn = self.open()
                except self.driver.Error:
                    conn = None
            if conn is not None:
                self.idle.put_nowait(conn)

    def close(self) -> None:
        while not self.idle.empty():
            self.idle.get_nowait().close()


def translated_table(name: str, ddl: str) -> tuple[str, list[str]]:
    serial = re.findall(r"\b([a-z_]+) INTEGER PRIMARY KEY\b", ddl)
    ddl = re.sub(
        r"\b([a-z_]+) INTEGER PRIMARY KEY\b",
        r"\1 BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY",
        ddl,
    )
    ddl = re.sub(r"\bINTEGER\b", "BIGINT", ddl)
    ddl = re.sub(r"\bBLOB\b", "BYTEA", ddl)
    ddl = re.sub(r"\s+STRICT\s*$", "", ddl)
    for column in MONEY.get(name, ()):
        ddl = re.sub(rf"\b{column} TEXT\b", f"{column} NUMERIC", ddl)
    return ddl, serial


def translated_trigger_body(body: str) -> str:
    return body.replace(
        "DO UPDATE SET value=value+1", "DO UPDATE SET value=admission_versions.value+1"
    )


def migrate(sqlite: Path, conn: Any, schema: str) -> int:
    # Only trusted fixture DDL. The trial never accepts a production database.
    if not re.fullmatch(r"trial_[a-z0-9_]+", schema):
        raise ValueError("Unexpected trial schema name")
    count = 0
    with closing(sqlite3.connect(sqlite)) as source, conn.transaction():
        conn.execute(f"CREATE SCHEMA {schema}")
        conn.execute(f"SET LOCAL search_path={schema},pg_catalog")
        conn.execute(
            "CREATE TABLE trial_metadata(application BIGINT NOT NULL, version BIGINT NOT NULL)"
        )
        app = source.execute("PRAGMA application_id").fetchone()[0]
        version = source.execute("PRAGMA user_version").fetchone()[0]
        if version != 6 or app != 0x54525632:
            raise ValueError("Trial requires an offline v6 fixture")
        conn.execute("INSERT INTO trial_metadata VALUES(%s,%s)", (app, version))
        for name, sql in source.execute(
            "SELECT name,sql FROM sqlite_schema WHERE type='table' AND sql IS NOT NULL ORDER BY rowid"
        ):
            ddl, serial = translated_table(name, sql)
            conn.execute(ddl)
            data = source.execute(f'SELECT * FROM "{name}"').fetchall()
            if data:
                with conn.cursor() as cursor:
                    cursor.executemany(
                        f'INSERT INTO "{name}" VALUES(' + ",".join(["%s"] * len(data[0])) + ")",
                        data,
                    )
            got = conn.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
            if got != len(data):
                raise ValueError("Migrated fixture lost rows")
            count += got
            for column in serial:
                maximum = source.execute(f'SELECT max("{column}") FROM "{name}"').fetchone()[0]
                if maximum is not None:
                    conn.execute(
                        "SELECT setval(pg_get_serial_sequence(%s,%s),%s)",
                        (f"{schema}.{name}", column, maximum),
                    )
        for (sql,) in source.execute(
            "SELECT sql FROM sqlite_schema WHERE type='index' AND sql IS NOT NULL"
        ):
            conn.execute(sql)
        for match in source.execute("SELECT sql FROM sqlite_schema WHERE type='trigger'"):
            pieces = re.fullmatch(
                r"CREATE TRIGGER (?:IF NOT EXISTS )?(\w+)\s+AFTER\s+(INSERT|UPDATE|DELETE)\s+ON\s+(\w+)\s+BEGIN\s+(.*?)\s+END",
                match[0],
                re.S,
            )
            if pieces is None:
                raise ValueError("Unsupported trigger in trial fixture")
            trigger, event, table, body = pieces.groups()
            body = translated_trigger_body(body)
            conn.execute(
                f"CREATE FUNCTION {trigger}() RETURNS trigger LANGUAGE plpgsql "
                f"AS $$ BEGIN {body} RETURN NULL; END $$"
            )
            conn.execute(
                f"CREATE TRIGGER {trigger} AFTER {event} ON {table} FOR EACH ROW EXECUTE FUNCTION {trigger}()"
            )
        conn.execute(f"GRANT USAGE ON SCHEMA {schema} TO trial_app")
        conn.execute(
            f"GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA {schema} TO trial_app"
        )
        conn.execute(f"GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA {schema} TO trial_app")
    return count


def catalog(trial: Any, driver: Any) -> Any:
    return driver.connect(
        hostaddr="127.0.0.1",
        port=trial.port,
        dbname="postgres",
        user="trial_admin",
        password=trial.password,
        autocommit=True,
        sslmode="disable",
        gssencmode="disable",
        connect_timeout=4,
    )


def bind_ledger(pool: Pool, path: Path, parent: Any) -> Any:
    ledger: Any = GuardianLedger(path, parent._clock, parent.trust)
    ledger._connect = pool.checkout
    ledger.policies._connect = pool.checkout
    ledger.watcher._connect = pool.checkout
    return ledger


def phase(name: str, backend: str | None = None) -> None:
    """Emit timing anchors, not a safety or isolation decision."""
    import json
    import time

    before = time.perf_counter_ns()
    wall = time.time_ns()
    after = time.perf_counter_ns()
    print(
        json.dumps(
            {
                "kind": "phase",
                "phase": name,
                "backend": backend,
                "unix_ms": wall // 1_000_000,
                "monotonic_ns": (before + after) // 2,
                "anchor_uncertainty_ns": after - before,
            }
        ),
        flush=True,
    )


def matched_correctness(
    trial: Any,
    driver: Any,
    bench: Any,
    trace: Any,
    fixture: Path,
    accounts: list[int],
    *,
    portfolio: str = "both",
    order: str = "sqlite-first",
) -> None:
    """Run bounded current workload probes; output is diagnostic, never qualification."""
    import hashlib
    import json
    import subprocess
    from contextlib import nullcontext
    from copy import copy
    from decimal import Decimal

    from trishul.contracts.rule_evidence import record_digest

    fixture = fixture.resolve(strict=True)
    revision = subprocess.check_output(["git", "-C", str(fixture), "rev-parse", "HEAD"], text=True)
    status = subprocess.check_output(
        ["git", "-C", str(fixture), "status", "--porcelain"], text=True
    )
    if revision.strip() != "e3514c79cfa668af520a775876745d43460fc594" or status.strip():
        raise ValueError("Matched correctness requires the clean pinned P7.6 fixture")
    bench["seed"].__globals__["ROOT"] = fixture
    retained_fixtures = trial.scratch / "sqlite-fixtures"
    retained_fixtures.mkdir(exist_ok=False)
    with nullcontext(str(retained_fixtures)) as temporary:
        for count in accounts:
            portfolios = (False, True) if count > 1 else (False,)
            if portfolio != "both":
                portfolios = (portfolio == "shared",)
                if count == 1 and portfolio == "shared":
                    raise ValueError("Singleton cohort must be independent")
            for shared in portfolios:
                path = Path(temporary) / f"seed-{count}-{int(shared)}.sqlite"
                phase("fixture_setup_start")
                parent, ready, books, heads, env = bench["seed"](
                    path, count, 0, shared, "manual", False, auxiliary=True
                )
                schema = f"trial_matched_{count}_{int(shared)}"
                with catalog(trial, driver) as admin:
                    imported = migrate(path, admin, schema)
                phase("fixture_setup_end")
                pool = Pool(driver, trial, schema, "SERIALIZABLE", 8)
                postgres = bind_ledger(pool, path, parent)
                original_time = parent._clock.at
                compared = []
                try:
                    backends = (("sqlite", parent), ("postgresql", postgres))
                    if order == "postgresql-first":
                        backends = tuple(reversed(backends))
                    for name, ledger in backends:
                        parent._clock.at = original_time
                        case_env = dict(env)
                        case_env.update(
                            coherent_fixture=True,
                            matched_offset_ns=1_000_000,
                            capture_matched_payloads=True,
                            recorded_offers=[],
                            portfolio_publication=None,
                            benchmark_auxiliary=tuple(
                                (copy(item), book, state)
                                for item, book, state in env["benchmark_auxiliary"]
                            ),
                        )
                        phase("backend_workload_start", name)
                        waves = bench["exercise"](
                            ledger,
                            [copy(item) for item in ready],
                            books,
                            list(heads),
                            case_env,
                            trace,
                            waves=1,
                            path=path,
                            writer="coordinated",
                            traffic="burst",
                            maintenance=True,
                            profile=False,
                        )
                        phase("backend_workload_end", name)
                        phase("backend_audit_start", name)
                        trace["check_liabilities"](ledger)
                        audit = []
                        for index, (request, row) in enumerate(case_env["recorded_offers"]):
                            original = env["FIXTURE"]["admission"](
                                ready[index], heads[index][1]
                            ).model_copy(update={"request": request})
                            if record_digest(original) != row["admission_digest"]:
                                raise AssertionError("Original admission payload changed")
                            outcome = ledger.reconcile(request)
                            row["recovery"] = outcome.status
                            if row["status"] == "committed" and outcome.status != "replayed":
                                raise AssertionError(
                                    "Committed original identity did not reconcile"
                                )
                            if (
                                row["status"] in {"denied", "expired"}
                                and outcome.status != "absent"
                            ):
                                raise AssertionError("Refused original identity appeared durable")
                            key = record_digest(request.session.account)
                            with ledger._connect() as db:
                                proof = db.execute(
                                    "SELECT p.admission_digest,p.payload,g.state,g.expires "
                                    "FROM policy_admission_proofs p JOIN guardian_admission_proofs g "
                                    "ON p.account=g.account AND p.intent=g.intent "
                                    "WHERE p.account=? AND p.intent=?",
                                    (key, request.intent_id),
                                ).fetchone()
                            if row["status"] == "committed" and proof is None:
                                raise AssertionError("Committed original is missing durable proofs")
                            duplicate = None
                            if row["status"] == "committed":
                                replay = ledger.reserve_policy(original)
                                duplicate = {"status": replay.status, "reason": replay.reason}
                                if replay.status != "replayed" or replay.intent is not None:
                                    raise AssertionError(
                                        "Committed original replay is not idempotent"
                                    )
                            audit.append(
                                {
                                    "request_digest": record_digest(request),
                                    "intent_id": request.intent_id,
                                    "requested_at": request.requested_at.isoformat(),
                                    "expires_at": request.expires_at.isoformat(),
                                    "admission": original.model_dump(mode="json"),
                                    "proof": None
                                    if proof is None
                                    else {
                                        "admission_digest": proof[0],
                                        "payload_sha256": hashlib.sha256(
                                            bytes(proof[1])
                                        ).hexdigest(),
                                        "guardian_state": proof[2],
                                        "expiry": proof[3],
                                    },
                                    "duplicate": duplicate,
                                }
                            )
                        trace["check_liabilities"](ledger)
                        with ledger._connect() as db:
                            liabilities = {
                                name: [
                                    [
                                        row[0],
                                        str(Decimal(row[1]).normalize()),
                                        str(Decimal(row[2]).normalize()),
                                    ]
                                    for row in db.execute(sql)
                                ]
                                for name, sql in (
                                    (
                                        "accounts",
                                        "SELECT id,reserved,committed FROM accounts ORDER BY id",
                                    ),
                                    (
                                        "portfolios",
                                        "SELECT id,reserved,committed FROM portfolios ORDER BY id",
                                    ),
                                )
                            }
                        waves[0]["durable_audit"] = audit
                        waves[0]["liabilities"] = liabilities
                        phase("backend_audit_end", name)
                        compared.append((name, waves[0]))
                        print(
                            json.dumps(
                                {
                                    "kind": "backend-attempt",
                                    "accounts": count,
                                    "shared": shared,
                                    "backend": name,
                                    "wave": waves[0],
                                }
                            ),
                            flush=True,
                        )
                    if compared[0][1]["matched_inputs"] != compared[1][1]["matched_inputs"]:
                        raise AssertionError("Matched workload inputs differ")
                    backend_results = dict(compared)
                    first, second = backend_results["sqlite"], backend_results["postgresql"]
                    comparison = []
                    for left, right, left_audit, right_audit in zip(
                        first["calls"],
                        second["calls"],
                        first["durable_audit"],
                        second["durable_audit"],
                        strict=True,
                    ):
                        comparison.append(
                            {
                                "intent_id": left_audit["intent_id"],
                                "sqlite": [left["status"], left["reason"], left["recovery"]],
                                "postgresql": [right["status"], right["reason"], right["recovery"]],
                                "proof_equal": left_audit["proof"] == right_audit["proof"],
                                "duplicate_equal": left_audit["duplicate"]
                                == right_audit["duplicate"],
                            }
                        )
                    print(
                        json.dumps(
                            {
                                "kind": "non-qualifying-matched-correctness",
                                "accounts": count,
                                "shared": shared,
                                "fixture_revision": revision.strip(),
                                "fixture_rows": imported,
                                "backend_order": order,
                                "matched_inputs": compared[0][1]["matched_inputs"],
                                "backends": backend_results,
                                "per_request_comparison": comparison,
                                "liabilities_equal": first["liabilities"] == second["liabilities"],
                            }
                        ),
                        flush=True,
                    )
                finally:
                    pool.close()


def main() -> None:
    import argparse
    import importlib
    import json
    import runpy
    import sys
    import tempfile
    from copy import copy
    from time import perf_counter_ns

    from trishul.contracts.rule_evidence import record_digest

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--driver", type=Path, required=True)
    parser.add_argument(
        "--accounts", type=int, nargs="+", choices=(1, 5, 8, 10, 25), default=[1, 5]
    )
    parser.add_argument("--repetitions", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--matched-correctness", action="store_true")
    parser.add_argument("--fixture-root", type=Path)
    parser.add_argument("--portfolio", choices=("both", "independent", "shared"), default="both")
    parser.add_argument(
        "--backend-order", choices=("sqlite-first", "postgresql-first"), default="sqlite-first"
    )
    args = parser.parse_args()
    if args.matched_correctness and (args.fixture_root is None or args.repetitions != 1):
        parser.error("Matched correctness needs --fixture-root and --repetitions 1")
    sys.path.insert(0, str(args.driver.resolve(strict=True)))
    driver = importlib.import_module("psycopg")
    if driver.__version__ != "3.3.10" or driver.pq.__impl__ != "binary":
        raise ValueError("Expected the hash-pinned binary trial driver")
    bench = runpy.run_path(str(ROOT / "scripts/benchmark_integrated_guardian.py"))
    trace = runpy.run_path(str(ROOT / "scripts/benchmark_risk_storage.py"))
    controller = runpy.run_path(str(ROOT / "scripts/trial_postgres_reservations.py"))[
        "PostgresTrial"
    ]
    trial = controller(args.bin.resolve(strict=True), args.scratch.resolve())
    if trial.scratch.exists():
        raise ValueError("Trial scratch must be a new disposable directory")
    last_seed: tuple[Any, ...] | None = None
    try:
        if args.matched_correctness:
            phase("cluster_setup_start")
        trial.initialize()
        if args.matched_correctness:
            phase("cluster_setup_end")
        print(
            json.dumps(
                {
                    "postgres": trial.query(
                        "SELECT version(),current_setting('listen_addresses'),current_setting('fsync'),"
                        "current_setting('synchronous_commit'),current_setting('full_page_writes')"
                    ),
                    "server_settings": trial.query(
                        "SELECT current_setting('max_connections'),current_setting('shared_buffers'),"
                        "current_setting('max_wal_size'),current_setting('statement_timeout'),"
                        "current_setting('lock_timeout'),current_setting('default_transaction_isolation')"
                    ),
                    "trial_transaction_isolation": "SERIALIZABLE",
                    "sqlite_journal": "DELETE/EXTRA",
                    "driver": driver.__version__,
                    "pool_capacity": 8,
                    "libpq": driver.pq.version(),
                }
            ),
            flush=True,
        )
        if args.matched_correctness:
            matched_correctness(
                trial,
                driver,
                bench,
                trace,
                args.fixture_root,
                args.accounts,
                portfolio=args.portfolio,
                order=args.backend_order,
            )
            return
        with tempfile.TemporaryDirectory(prefix="trishul-pg-guardian-") as temp:
            for n in args.accounts:
                for i in range(args.repetitions):
                    for shared in (False, True):
                        positions = 20 if shared else 0
                        mode = "hybrid" if shared else "automatic"
                        path = Path(temp) / f"seed-{n}-{i}-{shared}.sqlite"
                        parent, ready, books, head, env = bench["seed"](
                            path, n, positions, shared, mode, True
                        )
                        schema = f"trial_{n}_{i}_{int(shared)}"
                        with catalog(trial, driver) as admin:
                            imported = migrate(path, admin, schema)
                            assert migrate(path, admin, schema + "_serial") == imported
                        storage = [
                            ("sqlite", parent, path, None),
                            *[(iso, None, path, iso) for iso in ("SERIALIZABLE", "READ COMMITTED")],
                        ]
                        at = parent._clock.now_utc()
                        for variant, base, fixture_path, isolation in storage:
                            parent._clock.at = at
                            pool = None
                            schema_used = schema
                            if isolation is not None:
                                if variant == "READ COMMITTED":
                                    # The trial compares only the serialized write variant at READ COMMITTED.
                                    # One lease means no competing application transactions.
                                    schema_used = schema + "_serial"
                                    capacity = 1
                                else:
                                    capacity = 8
                                pool = Pool(driver, trial, schema_used, isolation, capacity)
                                base = bind_ledger(pool, fixture_path, parent)
                            before = perf_counter_ns()
                            marker = None
                            try:
                                waves = bench["exercise"](
                                    base,
                                    [copy(item) for item in ready],
                                    books,
                                    list(head),
                                    env,
                                    trace,
                                    waves=1,
                                    path=fixture_path,
                                    writer="direct",
                                    traffic="burst",
                                    maintenance=True,
                                    profile=False,
                                )
                                trace["check_liabilities"](base)
                                with base._connect() as db:
                                    reservations = db.execute(
                                        "SELECT count(*) FROM reservations"
                                    ).fetchone()[0]
                                    assert (
                                        reservations
                                        == db.execute(
                                            "SELECT count(*) FROM guardian_admission_proofs"
                                        ).fetchone()[0]
                                    )
                                    first = db.execute(
                                        "SELECT account,intent FROM reservations ORDER BY account,intent LIMIT 1"
                                    ).fetchone()
                                    marker = tuple(first) if first else None
                            finally:
                                if pool is not None:
                                    pool.close()
                            print(
                                json.dumps(
                                    {
                                        "accounts": n,
                                        "positions": positions,
                                        "shared": shared,
                                        "repetition": i + 1,
                                        "backend": variant,
                                        "mode": mode,
                                        "news": True,
                                        "migrated_fixture_rows": imported,
                                        "waves": waves,
                                        "elapsed_with_audit_ns": perf_counter_ns() - before,
                                    }
                                ),
                                flush=True,
                            )
                            if pool is not None and marker is not None:
                                last_seed = (
                                    schema_used,
                                    tuple(marker),
                                    parent.trust,
                                    ready[0].request.session,
                                )
            path = Path(temp) / "uncertain.sqlite"
            parent, ready, _, head, env = bench["seed"](path, 1, 0, False, "manual", False)
            with catalog(trial, driver) as admin:
                migrate(path, admin, "trial_unknown")
                admin.execute("SET statement_timeout='60s'")
                admin.execute("CHECKPOINT")
            pool = Pool(driver, trial, "trial_unknown", "SERIALIZABLE", 2)
            try:
                ledger = bind_ledger(pool, path, parent)
                candidate = env["FIXTURE"]["admission"](ready[0], head[0][1])
                pool.discard_commit_ack = True
                unknown = ledger.reserve_policy(candidate)
                assert unknown.status == "unknown" and not pool.discard_commit_ack
                lookup = ledger.reconcile(candidate.request)
                assert lookup.status == "replayed" and lookup.intent is None
                replay = ledger.reserve_policy(candidate)
                assert replay.status == "replayed" and replay.intent is None
                trace["check_liabilities"](ledger)
                last_seed = (
                    "trial_unknown",
                    (record_digest(candidate.request.session.account), candidate.request.intent_id),
                    parent.trust,
                    candidate.request.session,
                )
            finally:
                pool.close()
            print(
                json.dumps(
                    {
                        "discarded_ack": "unknown",
                        "durable_lookup": "replayed",
                        "no_replay_dispatch": True,
                    }
                ),
                flush=True,
            )
        if last_seed is None:
            raise RuntimeError("No durable PostgreSQL admission was available for recovery")
        schema, marker, trust, _ = last_seed
        # Restart a populated PostgreSQL cluster and verify exact persisted authority.
        trial.stop()
        recovery_start = perf_counter_ns()
        trial.checked(
            "pg_ctl",
            "-D",
            str(trial.data),
            "-l",
            str(trial.scratch / "server.log"),
            "-w",
            "-t",
            "75",
            "start",
        )
        recovery_ms = (perf_counter_ns() - recovery_start) / 1e6
        pool = Pool(driver, trial, schema, "SERIALIZABLE", 4)
        with pool.checkout() as db:
            row = db.execute(
                "SELECT state,expires FROM guardian_admission_proofs WHERE account=? AND intent=?",
                marker,
            ).fetchone()
            assert row is not None and len(row[0]) == 64
        pool.close()
        with catalog(trial, driver) as admin:
            admin.execute("SET statement_timeout='60s'")
            disk = admin.execute(
                "SELECT pg_database_size(current_database()),coalesce(sum(size),0) FROM pg_ls_waldir()"
            ).fetchone()
        backup = trial.checked(
            "pg_dump", "--no-password", "--no-owner", "--no-acl", "--schema", schema
        )
        with catalog(trial, driver) as admin:
            admin.execute("SET statement_timeout='60s'")
            admin.execute(f"DROP SCHEMA {schema} CASCADE")
        trial.query(backup)
        with catalog(trial, driver) as admin:
            restored = admin.execute(
                f"SELECT 1 FROM {schema}.guardian_admission_proofs WHERE account=%s AND intent=%s",
                marker,
            ).fetchone()
            assert restored is not None
        print(
            json.dumps(
                {
                    "restart": True,
                    "restart_ms": recovery_ms,
                    "pre_crash_checkpoint": True,
                    "restored_guardian_proof": True,
                    "database_wal_bytes": [int(value) for value in disk],
                    "trust_digest": record_digest(trust),
                }
            ),
            flush=True,
        )
    finally:
        trial.stop()


if __name__ == "__main__":
    main()
