"""Disposable v2 migration and real process interruption around durable intent."""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from trishul.configuration import store as module
from trishul.configuration.store import ConfigurationStore
from trishul.contracts.config_management import AccountConfigPayload


def v2_database(path, state="approved"):
    conn = sqlite3.connect(path)
    for _, statements in module._MIGRATIONS[:2]:
        for statement in statements:
            conn.execute(statement)
    conn.execute("INSERT INTO schema_meta VALUES ('schema_version', '2')")
    payload = AccountConfigPayload(
        alias="fixture",
        account_number="synthetic",
        broker="fixture",
        platform="fixture",
        server="fixture",
        environment="demo",
        account_type="personal",
        currency="USD",
    )
    conn.execute(
        """INSERT INTO config_records
        (config_id, account_key, module, desired_version, applied_version, state, operation_id,
        expected_version, created_at, updated_at) VALUES ('cfg', 'account', 'shiva', 1, 0, ?,
        'legacy-event', 1, '2026-12-26T00:00:00Z', '2026-12-26T00:00:00Z')""",
        (state,),
    )
    conn.execute(
        "INSERT INTO config_versions VALUES ('cfg', 1, ?, '2026-12-26T00:00:00Z')",
        (payload.model_dump_json(),),
    )
    conn.commit()
    conn.close()


@pytest.mark.parametrize("state", ["applying", "application_outcome_unknown", "application_failed"])
def test_legacy_unproved_application_never_acquires_retry_authority(tmp_path, state):
    path = str(tmp_path / "legacy.sqlite")
    v2_database(path, state)
    store = ConfigurationStore(database_path=path)
    before = store.get("cfg")
    assert before.application_intent is None
    with pytest.raises(ValueError):
        store.apply_configuration(
            config_id="cfg", operation_id="retry", delegate="shiva", applied_version=1
        )
    assert store.get("cfg") == before


def test_v3_config_migration_failure_rolls_back_context_and_version(tmp_path, monkeypatch):
    path = str(tmp_path / "migration.sqlite")
    v2_database(path)
    migrations = [*module._MIGRATIONS[:2], (3, [module._MIGRATIONS[2][1][0], "INVALID SQL"])]
    with monkeypatch.context() as scoped:
        scoped.setattr(module, "_MIGRATIONS", migrations)
        with pytest.raises(sqlite3.OperationalError):
            ConfigurationStore(database_path=path)
    conn = sqlite3.connect(path)
    assert (
        conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()[0]
        == "2"
    )
    assert "safety_context" not in {
        row[1] for row in conn.execute("PRAGMA table_info(config_records)")
    }
    conn.close()
    store = ConfigurationStore(database_path=path)
    assert store.migrate() == 3
    assert store.get("cfg").desired_version == 1


def test_real_process_exit_leaves_durable_intent_blocking_retry(tmp_path):
    path = str(tmp_path / "interrupted.sqlite")
    v2_database(path)
    code = """
import os, sys
from trishul.configuration.store import ConfigurationStore
store = ConfigurationStore(database_path=sys.argv[1])
store.record_application_intent(config_id='cfg', operation_id='original', delegate='shiva')
os._exit(37)
"""
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[3] / "src")
    result = subprocess.run(
        [sys.executable, "-c", code, path], env=environment, check=False, capture_output=True
    )
    assert result.returncode == 37, result.stderr.decode(errors="replace")
    reopened = ConfigurationStore(database_path=path)
    assert reopened.get("cfg").application_intent.operation_id == "original"
    assert reopened.get("cfg").state == "applying"
    with pytest.raises(ValueError):
        reopened.apply_configuration(
            config_id="cfg", operation_id="retry", delegate="shiva", applied_version=1
        )


def test_live_application_exception_retains_original_intent(tmp_path, monkeypatch):
    path = str(tmp_path / "exception.sqlite")
    v2_database(path)
    store = ConfigurationStore(database_path=path)

    def fail(**kwargs):
        raise OSError("synthetic lost result")

    monkeypatch.setattr(store._application_delegate, "apply", fail)
    with pytest.raises(OSError):
        store.apply_configuration(
            config_id="cfg", operation_id="original", delegate="shiva", applied_version=1
        )
    assert store.get("cfg").application_intent.operation_id == "original"
    with pytest.raises(ValueError):
        store.transition(
            "cfg", to_state="restart_required", operation_id="shortcut", reason="fixture"
        )
