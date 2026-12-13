"""Execute the bounded PostgreSQL transaction prototype on a pinned local binary."""

import argparse
import json
import os
import secrets
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from time import perf_counter_ns

DDL = """
CREATE TABLE portfolio (id integer PRIMARY KEY, ceiling numeric NOT NULL, used numeric NOT NULL);
CREATE TABLE account (
    id integer PRIMARY KEY, portfolio integer NOT NULL REFERENCES portfolio,
    ceiling numeric NOT NULL, used numeric NOT NULL, version bigint NOT NULL
);
CREATE TABLE reservation (
    account integer REFERENCES account, intent integer, amount numeric NOT NULL,
    PRIMARY KEY(account,intent)
);
CREATE TABLE outbox (
    account integer, intent integer, PRIMARY KEY(account,intent),
    FOREIGN KEY(account,intent) REFERENCES reservation
);
CREATE FUNCTION reserve(ac integer, request_id integer, qty numeric, expected bigint) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE p portfolio%ROWTYPE; a account%ROWTYPE; existing numeric;
BEGIN
    SELECT * INTO STRICT p FROM portfolio WHERE id=(SELECT portfolio FROM account WHERE id=ac)
        FOR UPDATE;
    SELECT * INTO STRICT a FROM account WHERE id=ac FOR UPDATE;
    SELECT amount INTO existing FROM reservation WHERE account=ac AND intent=request_id;
    IF FOUND THEN
        IF existing=qty THEN RETURN 'replayed'; ELSE RETURN 'conflict'; END IF;
    END IF;
    IF expected<>a.version THEN RETURN 'scope_changed'; END IF;
    IF qty<=0 OR p.used+qty>p.ceiling OR a.used+qty>a.ceiling THEN RETURN 'headroom'; END IF;
    UPDATE portfolio SET used=used+qty WHERE id=p.id;
    UPDATE account SET used=used+qty WHERE id=a.id;
    INSERT INTO reservation VALUES(ac,request_id,qty);
    INSERT INTO outbox VALUES(ac,request_id);
    RETURN 'committed';
END $$;
GRANT USAGE ON SCHEMA public TO trial_app;
GRANT SELECT, UPDATE ON portfolio, account TO trial_app;
GRANT SELECT, INSERT ON reservation, outbox TO trial_app;
GRANT EXECUTE ON FUNCTION reserve(integer, integer, numeric, bigint) TO trial_app;
"""

CHECK = """
SELECT CASE WHEN
 (SELECT count(*) FROM reservation)=(SELECT count(*) FROM outbox)
 AND NOT EXISTS (
     SELECT 1 FROM account a WHERE a.used<>COALESCE((
         SELECT sum(r.amount) FROM reservation r WHERE r.account=a.id),0))
 AND NOT EXISTS (
     SELECT 1 FROM portfolio p WHERE p.used<>COALESCE((
         SELECT sum(a.used) FROM account a WHERE a.portfolio=p.id),0))
 THEN 'consistent' ELSE 'failure' END;
"""


class PostgresTrial:
    def __init__(self, binary: Path, scratch: Path) -> None:
        self.binary = binary
        self.scratch = scratch
        self.data = scratch / "cluster"
        self.password_file = scratch / "init-password"
        self.password = secrets.token_hex(24)
        self.app_password = secrets.token_hex(24)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]

    def command(
        self, name: str, *args: str, sql: str | None = None, app: bool = False
    ) -> subprocess.CompletedProcess[str]:
        environment = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
        environment.update(
            PGHOST="127.0.0.1",
            PGPORT=str(self.port),
            PGUSER="trial_app" if app else "trial_admin",
            PGDATABASE="postgres",
            PGPASSWORD=self.app_password if app else self.password,
            PGCONNECT_TIMEOUT="4",
            PGSSLMODE="disable",
        )
        return subprocess.run(
            [str(self.binary / (name + ".exe")), *args],
            input=sql,
            text=True,
            stdout=subprocess.DEVNULL if name == "pg_ctl" else subprocess.PIPE,
            stderr=subprocess.DEVNULL if name == "pg_ctl" else subprocess.PIPE,
            env=environment,
            timeout=90,
            check=False,
        )

    def checked(self, name: str, *args: str, sql: str | None = None) -> str:
        result = self.command(name, *args, sql=sql)
        if result.returncode:
            raise RuntimeError(f"{name} failed (exit {result.returncode})")
        return (result.stdout or "").strip()

    def start(self) -> None:
        self.checked(
            "pg_ctl",
            "-D",
            str(self.data),
            "-l",
            str(self.scratch / "server.log"),
            "-w",
            "-t",
            "25",
            "start",
        )

    def stop(self) -> None:
        if (self.data / "postmaster.pid").is_file():
            self.checked(
                "pg_ctl", "-D", str(self.data), "-w", "-t", "25", "-m", "immediate", "stop"
            )

    def initialize(self) -> None:
        self.scratch.mkdir(exist_ok=False)
        self.password_file.write_text(self.password, encoding="ascii")
        try:
            self.checked(
                "initdb",
                "-D",
                str(self.data),
                "-U",
                "trial_admin",
                "--encoding=UTF8",
                "--no-locale",
                "--auth=scram-sha-256",
                f"--pwfile={self.password_file}",
            )
        finally:
            self.password_file.unlink(missing_ok=True)
        (self.data / "pg_hba.conf").write_text(
            "host all all 127.0.0.1/32 scram-sha-256\n", encoding="ascii"
        )
        with (self.data / "postgresql.conf").open("a", encoding="ascii") as handle:
            handle.write(
                f"\nlisten_addresses='127.0.0.1'\nport={self.port}\n"
                "max_connections=32\nshared_buffers='32MB'\nmax_wal_size='128MB'\n"
                "fsync=on\nsynchronous_commit=on\nfull_page_writes=on\n"
                "statement_timeout='3s'\nlock_timeout='1s'\nlog_statement='none'\n"
            )
        self.start()
        self.query("CREATE ROLE trial_app LOGIN PASSWORD '" + self.app_password + "';")
        self.query(DDL)

    def query(self, sql: str) -> str:
        return self.checked("psql", "--no-password", "-XqAt", "-v", "ON_ERROR_STOP=1", sql=sql)

    def reserve(self, account: int, request: int, isolation: str, expected: int = 1) -> str:
        statement = (
            f"BEGIN ISOLATION LEVEL {isolation}; "
            f"SELECT reserve({account},{request},0.10000001,{expected}); COMMIT;"
        )
        for _ in range(2):
            try:
                result = self.command(
                    "psql",
                    "--no-password",
                    "-XqAt",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-v",
                    "VERBOSITY=verbose",
                    sql=statement,
                    app=True,
                )
            except subprocess.TimeoutExpired:
                return "unknown"
            if result.returncode == 0:
                return (result.stdout or "").strip()
            if "40001:" not in result.stderr and "40P01:" not in result.stderr:
                return "busy" if "55P03:" in result.stderr else "unknown"
        return "serialization_exhausted"

    def sample(self, account_count: int, shared: bool, isolation: str, repetition: int) -> None:
        clause = "1" if shared else "i"
        self.query(
            "TRUNCATE outbox,reservation,account,portfolio;"
            f"INSERT INTO portfolio SELECT DISTINCT {clause},10000,0 FROM generate_series(1,{account_count}) i;"
            f"INSERT INTO account SELECT i,{clause},10000,0,1 FROM generate_series(1,{account_count}) i;"
        )
        barrier = Barrier(account_count, timeout=20)

        def submit(account: int) -> tuple[int, int, str]:
            barrier.wait()
            start = perf_counter_ns()
            status = self.reserve(account, repetition, isolation)
            return start, perf_counter_ns(), status

        with ThreadPoolExecutor(max_workers=account_count) as pool:
            results = list(pool.map(submit, range(1, account_count + 1)))
        assert self.query(CHECK) == "consistent"
        size = self.query(
            "SELECT pg_database_size(current_database()),coalesce(sum(size),0) FROM pg_ls_waldir();"
        )
        print(
            json.dumps(
                {
                    "accounts": account_count,
                    "shared": shared,
                    "repetition": repetition,
                    "isolation": isolation,
                    "db_wal_bytes": [int(part) for part in size.split("|")],
                    "outcomes": [status for _, _, status in results],
                    "elapsed_ns": [end - start for start, end, _ in results],
                    "fanout_ns": max(end for _, end, _ in results)
                    - min(start for start, _, _ in results),
                }
            ),
            flush=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    args = parser.parse_args()
    trial = PostgresTrial(args.bin.resolve(strict=True), args.scratch.resolve())
    owned = not trial.scratch.exists()
    if not owned:
        raise ValueError("Use a new scratch directory")
    try:
        trial.initialize()
        print(
            json.dumps(
                {
                    "settings": trial.query(
                        "SELECT current_setting('server_version'),current_setting('listen_addresses'),"
                        "current_setting('fsync'),current_setting('synchronous_commit'),"
                        "current_setting('full_page_writes'),current_setting('max_connections');"
                    )
                }
            ),
            flush=True,
        )
        for isolation in ("READ COMMITTED", "SERIALIZABLE"):
            for count in (1, 10):
                for shared in (False, True):
                    for repetition in (1, 2, 3):
                        trial.sample(count, shared, isolation, repetition)
        barrier = Barrier(2, timeout=15)

        def inverted_lock(first: int) -> str:
            barrier.wait()
            result = trial.command(
                "psql",
                "--no-password",
                "-XqAt",
                "-v",
                "ON_ERROR_STOP=1",
                "-v",
                "VERBOSITY=verbose",
                sql=(
                    "BEGIN; SET LOCAL lock_timeout=0; SET LOCAL deadlock_timeout='100ms'; "
                    f"SELECT id FROM account WHERE id={first} FOR UPDATE; SELECT pg_sleep(0.5); "
                    f"SELECT id FROM account WHERE id={3 - first} FOR UPDATE; COMMIT;"
                ),
            )
            if result.returncode == 0:
                return "committed"
            return "deadlock_rolled_back" if "40P01:" in result.stderr else "unknown"

        with ThreadPoolExecutor(max_workers=2) as pool:
            deadlock = sorted(pool.map(inverted_lock, (1, 2)))
        assert deadlock == ["committed", "deadlock_rolled_back"]
        assert trial.query(CHECK) == "consistent"
        assert trial.reserve(1, 99, "READ COMMITTED") == "committed"
        assert trial.reserve(1, 99, "READ COMMITTED") == "replayed"
        assert trial.reserve(1, 100, "READ COMMITTED", expected=2) == "scope_changed"
        trial.query("BEGIN; SELECT reserve(1,100,0.10000001,1); ROLLBACK;")
        assert trial.query("SELECT count(*) FROM reservation WHERE intent=100;") == "0"
        # Discard the committed result as a synthetic loss of the client acknowledgement.
        trial.query("BEGIN; SELECT reserve(1,101,0.10000001,1); COMMIT;")
        trial.stop()
        trial.start()
        assert trial.query("SELECT count(*) FROM reservation WHERE intent=101;") == "1"
        assert trial.reserve(1, 101, "READ COMMITTED") == "replayed"
        assert trial.query(CHECK) == "consistent"
        dump = trial.checked("pg_dump", "--no-password", "--data-only", "--no-owner")
        trial.query("TRUNCATE outbox,reservation,account,portfolio;")
        trial.query(dump)
        assert trial.query(CHECK) == "consistent"
        assert trial.query("SELECT count(*) FROM reservation WHERE intent=101;") == "1"
        print(
            json.dumps(
                {
                    "rollback": True,
                    "immediate_restart": True,
                    "lost_ack_lookup": True,
                    "replay_no_duplicate": True,
                    "data_only_restore": True,
                    "reverse_lock_injection": deadlock,
                }
            ),
            flush=True,
        )
    finally:
        trial.stop()


if __name__ == "__main__":
    main()
