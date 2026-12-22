"""Opt-in synthetic PostgreSQL Guardian adapter correctness checks.

The optional driver and server are supplied outside the project's dependency
environment. Nothing in this module connects to an existing database.
"""

import importlib
import json
import os
import runpy
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from decimal import Decimal
from pathlib import Path
from threading import Barrier, Event
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_trigger_translation_qualifies_only_admission_upsert():
    adapter = runpy.run_path(str(ROOT / "scripts/trial_guardian_postgres.py"))
    translate = adapter["translated_trigger_body"]
    assert translate("UPDATE risk_generation SET value=value+1 WHERE id=1;") == (
        "UPDATE risk_generation SET value=value+1 WHERE id=1;"
    )
    assert translate("ON CONFLICT(scope,key) DO UPDATE SET value=value+1;") == (
        "ON CONFLICT(scope,key) DO UPDATE SET value=admission_versions.value+1;"
    )


@pytest.fixture(scope="module")
def postgres_trial(tmp_path_factory):
    binary = os.environ.get("TRISHUL_P77_PG_BIN")
    driver = os.environ.get("TRISHUL_P77_PG_DRIVER")
    if not binary or not driver:
        pytest.skip("disposable PostgreSQL trial environment not supplied")
    sys.path.insert(0, str(Path(driver).resolve(strict=True)))
    psycopg = importlib.import_module("psycopg")
    assert psycopg.__version__ == "3.3.10" and psycopg.pq.__impl__ == "binary"
    adapter = runpy.run_path(str(ROOT / "scripts/trial_guardian_postgres.py"))
    controller = runpy.run_path(str(ROOT / "scripts/trial_postgres_reservations.py"))
    trial = controller["PostgresTrial"](
        Path(binary).resolve(strict=True), tmp_path_factory.mktemp("p77-pg") / "cluster"
    )
    try:
        trial.initialize()
        yield trial, psycopg, adapter
    finally:
        trial.stop()
        sys.path.remove(str(Path(driver).resolve()))


@pytest.fixture
def trial_fixture(postgres_trial, tmp_path):
    trial, driver, adapter = postgres_trial
    bench = runpy.run_path(str(ROOT / "scripts/benchmark_integrated_guardian.py"))
    trace = runpy.run_path(str(ROOT / "scripts/benchmark_risk_storage.py"))
    pools = []
    sequence = 0

    def create(count=1, shared=False):
        nonlocal sequence
        sequence += 1
        path = tmp_path / f"synthetic-{sequence}.sqlite"
        parent, ready, books, heads, env = bench["seed"](path, count, 0, shared, "manual", False)
        schema = f"trial_{uuid4().hex}"
        with adapter["catalog"](trial, driver) as admin:
            adapter["migrate"](path, admin, schema)
        pool = adapter["Pool"](driver, trial, schema, "SERIALIZABLE", 4)
        pools.append(pool)
        ledger = adapter["bind_ledger"](pool, path, parent)
        candidates = [
            env["FIXTURE"]["admission"](item, head[1])
            for item, head in zip(ready, heads, strict=True)
        ]
        return parent, ledger, pool, candidates, trace

    yield create
    for pool in pools:
        pool.close()


@pytest.mark.parametrize("count,shared", [(1, False), (2, False), (2, True)])
def test_canonical_admission_and_replay_match_sqlite(trial_fixture, count, shared):
    sqlite, postgres, _, candidates, trace = trial_fixture(count, shared)
    for candidate in candidates:
        expected = sqlite.reserve_policy(candidate)
        actual = postgres.reserve_policy(candidate)
        assert (actual.status, actual.reason) == (expected.status, expected.reason)
        assert actual.status == "committed"
        expected_replay = sqlite.reserve_policy(candidate)
        actual_replay = postgres.reserve_policy(candidate)
        assert (actual_replay.status, actual_replay.reason) == (
            expected_replay.status,
            expected_replay.reason,
        )
        assert actual_replay.status == "replayed"
    trace["check_liabilities"](sqlite)
    trace["check_liabilities"](postgres)
    snapshots = []
    for ledger in (sqlite, postgres):
        with ledger._connect() as db:
            snapshots.append(
                [
                    (name, [(row[0], Decimal(row[1]), Decimal(row[2])) for row in db.execute(sql)])
                    for name, sql in (
                        ("accounts", "SELECT id,reserved,committed FROM accounts ORDER BY id"),
                        ("portfolios", "SELECT id,reserved,committed FROM portfolios ORDER BY id"),
                    )
                ]
            )
    assert snapshots[0] == snapshots[1]
    proof_sets = []
    for ledger in (sqlite, postgres):
        with ledger._connect() as db:
            proof_sets.append(
                (
                    [
                        tuple(row)
                        for row in db.execute(
                            "SELECT account,intent,state,expires "
                            "FROM guardian_admission_proofs ORDER BY account,intent"
                        )
                    ],
                    [
                        tuple(row)
                        for row in db.execute(
                            "SELECT account,intent,admission_digest,payload "
                            "FROM policy_admission_proofs ORDER BY account,intent"
                        )
                    ],
                )
            )
    assert proof_sets[0] == proof_sets[1]


def test_lost_commit_acknowledgement_reconciles_original(trial_fixture):
    _, ledger, pool, (candidate,), trace = trial_fixture()
    pool.discard_commit_ack = True
    result = ledger.reserve_policy(candidate)
    assert result.status == "unknown" and not pool.discard_commit_ack
    recovered = ledger.reconcile(candidate.request)
    assert recovered.status == "replayed" and recovered.intent is None
    duplicate = ledger.reserve_policy(candidate)
    assert duplicate.status == "replayed" and duplicate.intent is None
    trace["check_liabilities"](ledger)


@pytest.mark.parametrize("after_commit", [False, True])
def test_client_process_crash_at_guardian_commit(postgres_trial, trial_fixture, after_commit):
    trial, _, _ = postgres_trial
    _, ledger, pool, (candidate,), trace = trial_fixture()
    payload = {
        "trust": ledger.trust.model_dump(mode="json"),
        "offer": candidate.model_dump(mode="json"),
        "at": ledger._clock.now_utc().isoformat(),
        "port": trial.port,
        "password": trial.app_password,
        "schema": pool.schema,
        "driver": os.environ["TRISHUL_P77_PG_DRIVER"],
        "after": after_commit,
    }
    child = r"""
import importlib, json, os, runpy, sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from trishul.contracts.policy_integration import IntegrationTrust, PolicyAdmission
from trishul.risk_authority import ledger as storage
data = json.load(sys.stdin)
sys.path.insert(0, data['driver'])
driver = importlib.import_module('psycopg')
root = Path.cwd()
adapter = runpy.run_path(str(root / 'scripts/trial_guardian_postgres.py'))
clock_type = runpy.run_path(str(root / 'scripts/benchmark_p77_arms.py'))['ReplayClock']
parent = SimpleNamespace(_clock=clock_type(datetime.fromisoformat(data['at'])),
                         trust=IntegrationTrust.model_validate_json(json.dumps(data['trust'])))
trial = SimpleNamespace(port=data['port'], app_password=data['password'])
pool = adapter['Pool'](driver, trial, data['schema'], 'SERIALIZABLE', 1)
ledger = adapter['bind_ledger'](pool, Path('synthetic.sqlite'), parent)
offer = PolicyAdmission.model_validate_json(json.dumps(data['offer']))
commit = storage._commit
def crash(connection):
    if data['after']:
        commit(connection)
    os._exit(71)
storage._commit = crash
ledger.reserve_policy(offer)
raise RuntimeError('Guardian commit hook was not reached')
"""
    environment = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    result = subprocess.run(
        [sys.executable, "-B", "-c", child],
        cwd=ROOT,
        env=environment,
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 71, (result.returncode, result.stderr)
    recovered = ledger.reconcile(candidate.request)
    assert recovered.status == ("replayed" if after_commit else "absent")
    trace["check_liabilities"](ledger)
    if after_commit:
        duplicate = ledger.reserve_policy(candidate)
        assert duplicate.status == "replayed" and duplicate.intent is None
        trace["check_liabilities"](ledger)


def test_shared_reservations_under_concurrent_submission(trial_fixture):
    _, ledger, _, candidates, trace = trial_fixture(2, True)
    gate = Barrier(len(candidates), timeout=10)

    def submit(candidate):
        gate.wait()
        return ledger.reserve_policy(candidate)

    with ThreadPoolExecutor(max_workers=len(candidates)) as workers:
        results = list(workers.map(submit, candidates))
    for candidate, result in zip(candidates, results, strict=True):
        recovered = ledger.reconcile(candidate.request)
        if result.status == "committed":
            assert recovered.status == "replayed"
        elif result.status == "unknown":
            assert recovered.status in {"replayed", "absent"}
        else:
            assert recovered.status == "absent", (result.status, result.reason)
    trace["check_liabilities"](ledger)


@pytest.mark.parametrize("after_commit", [False, True])
def test_server_process_crash_recovers_original_identity(
    postgres_trial, trial_fixture, after_commit
):
    trial, driver, _ = postgres_trial
    _, ledger, pool, (candidate,), trace = trial_fixture()
    if after_commit:
        assert ledger.reserve_policy(candidate).status == "committed"
        trial.stop()
    else:
        connection = pool.idle.get(timeout=2)
        try:
            connection.execute("BEGIN")
            connection.execute("UPDATE accounts SET reserved=reserved+1")
            trial.stop()
        finally:
            connection.close()
    trial.start()
    # Existing leases were severed by the crash; fresh connections must reopen
    # the same schema without issuing the original request again.
    replacement = type(pool)(driver, trial, pool.schema, "SERIALIZABLE", 2)
    try:
        recovered = ledger
        recovered._connect = replacement.checkout
        recovered.policies._connect = replacement.checkout
        recovered.watcher._connect = replacement.checkout
        result = recovered.reconcile(candidate.request)
        assert result.status == ("replayed" if after_commit else "absent")
        trace["check_liabilities"](recovered)
    finally:
        replacement.close()


@pytest.mark.parametrize("shared", [False, True])
def test_current_matched_wave_preserves_inputs(postgres_trial, tmp_path, shared):
    trial, driver, adapter = postgres_trial
    bench = runpy.run_path(str(ROOT / "scripts/benchmark_integrated_guardian.py"))
    trace = runpy.run_path(str(ROOT / "scripts/benchmark_risk_storage.py"))
    fixture = os.environ.get("TRISHUL_P77_FIXTURE_ROOT")
    if fixture:
        bench["seed"].__globals__["ROOT"] = Path(fixture).resolve(strict=True)
    path = tmp_path / "matched.sqlite"
    parent, ready, books, heads, env = bench["seed"](
        path, 2, 0, shared, "manual", False, auxiliary=True
    )
    schema = f"trial_{uuid4().hex}"
    with adapter["catalog"](trial, driver) as admin:
        adapter["migrate"](path, admin, schema)
    pool = adapter["Pool"](driver, trial, schema, "SERIALIZABLE", 4)
    postgres = adapter["bind_ledger"](pool, path, parent)
    original_time = parent._clock.at
    observed = []
    summaries = []
    try:
        for ledger in (parent, postgres):
            parent._clock.at = original_time
            case_env = dict(env)
            case_env["coherent_fixture"] = True
            case_env["matched_offset_ns"] = 1_000_000
            case_env["recorded_offers"] = []
            case_env["portfolio_publication"] = None
            case_env["benchmark_auxiliary"] = tuple(
                (copy(item), book, state) for item, book, state in env["benchmark_auxiliary"]
            )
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
            trace["check_liabilities"](ledger)
            wave = waves[0]
            observed.append(wave["matched_inputs"])
            for request, row in case_env["recorded_offers"]:
                recovered = ledger.reconcile(request)
                if row["status"] == "committed":
                    assert recovered.status == "replayed"
                elif row["status"] in {"denied", "expired"}:
                    assert recovered.status == "absent"
            summaries.append(
                {
                    "backend": "sqlite" if ledger is parent else "postgresql",
                    "offers": [(row["status"], row["reason"]) for row in wave["calls"]],
                    "protections": [(row["status"], row["reason"]) for row in wave["protections"]],
                    "reconciliations": [
                        row["status"] for row in wave["protection_reconciliations"]
                    ],
                    "maintenance": wave["maintenance"],
                }
            )
        assert observed[0] == observed[1]
        evidence = os.environ.get("TRISHUL_P77_EVIDENCE")
        if evidence:
            with Path(evidence).open("a", encoding="utf-8") as output:
                output.write(
                    json.dumps({"shared": shared, "inputs": observed[0], "results": summaries})
                    + "\n"
                )
    finally:
        pool.close()


def test_protection_precedes_waiting_regular_work(postgres_trial, tmp_path):
    from trishul.risk_authority.ledger import LedgerResult
    from trishul.risk_authority.priority_writer import PriorityGuardianWriter

    trial, driver, adapter = postgres_trial
    bench = runpy.run_path(str(ROOT / "scripts/benchmark_integrated_guardian.py"))
    path = tmp_path / "protection.sqlite"
    parent, ready, books, heads, env = bench["seed"](path, 1, 1, False, "manual", False)
    schema = f"trial_{uuid4().hex}"
    with adapter["catalog"](trial, driver) as admin:
        adapter["migrate"](path, admin, schema)
    pool = adapter["Pool"](driver, trial, schema, "SERIALIZABLE", 4)
    ledger = adapter["bind_ledger"](pool, path, parent)
    action, protective_adapter = bench["protect_once"](ledger, ready[0], heads[0], books[0][0], env)
    writer = PriorityGuardianWriter(ledger, regular=2, protective=2)
    entered, release = Event(), Event()
    order = []

    def held():
        entered.set()
        assert release.wait(4)
        return LedgerResult("committed", "synthetic")

    def regular():
        order.append("regular")
        return LedgerResult("committed", "synthetic")

    def protect():
        result = ledger.step_protection(action.session, action.request_id, protective_adapter)
        order.append("protect")
        return result

    try:
        with ThreadPoolExecutor(max_workers=3) as workers:
            first = workers.submit(writer._submit, held, protective=False, timeout=5)
            assert entered.wait(5)
            waiting = workers.submit(writer._submit, regular, protective=False, timeout=5)
            protection = workers.submit(writer._submit, protect, protective=True, timeout=5)
            with writer._monitor:
                assert writer._monitor.wait_for(
                    lambda: len(writer._work[0]) == len(writer._work[1]) == 1, timeout=5
                )
            release.set()
            assert first.result(timeout=15).result.status == "committed"
            protected = protection.result(timeout=15).result
            assert protected.status == "committed", (protected.status, protected.reason)
            assert waiting.result(timeout=15).result.status == "committed"
            assert order == ["protect", "regular"]
    finally:
        release.set()
        assert writer.close(timeout=5)
        pool.close()
