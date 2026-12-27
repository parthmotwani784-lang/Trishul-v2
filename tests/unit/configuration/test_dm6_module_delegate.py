import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from trishul.configuration.module_store import ModuleConflict, ModuleStore
from trishul.configuration.ruleswatcher_delegate import RulesWatcherModules
from trishul.configuration.store import ConfigurationStore
from trishul.contracts.rule_evidence import ActorScope
from trishul.ruleswatcher.store import WatchStore, review_payload


class Clock:
    now = datetime(2030, 1, 1, tzinfo=UTC)

    def now_utc(self):
        return self.now

    def monotonic_ns(self):
        return 0


def epoch(actor, scope):
    grants = {
        "proposer": {"source:propose", "source:read", "source:review"},
        "reviewer": {"source:review"},
        "applicant": {"source:apply", "source:recover", "source:read"},
        "foreign": {"source:apply", "source:recover", "source:read"},
    }
    return 1 if scope in grants.get(actor, ()) else None


@pytest.fixture
def root(tmp_path):
    store = ConfigurationStore(database_path=str(tmp_path / "configuration.db"))
    store.close()
    return tmp_path


def approved(service):
    item = service.propose("proposer", 0, 600)
    service.approve("reviewer", 1, item.digest, "approve")
    return item


def test_exact_source_and_immutable_versions(root):
    service = RulesWatcherModules(root, epoch, Clock())
    first = service.propose("proposer", 0, 600)
    with pytest.raises(ModuleConflict, match="separation"):
        service.approve("proposer", 1, first.digest, "approve")
    with pytest.raises(ModuleConflict, match="digest"):
        service.approve("reviewer", 1, "0" * 64, "approve")
    service.approve("reviewer", 1, first.digest, "approve")
    applied = service.apply("applicant", 1, first.digest)
    assert applied["status"] == "applied"
    assert service.apply("applicant", 1, first.digest) == applied
    with pytest.raises(ModuleConflict, match="owner"):
        service.apply("foreign", 1, first.digest)
    second = service.propose("proposer", 1, 1200)
    third = service.propose("proposer", 2, 1400)
    assert (third.version, third.payload.source.revision) == (3, 2)
    assert not third.payload.source.enabled
    assert second.digest != third.digest
    with pytest.raises(ModuleConflict, match="precondition"):
        service.approve("reviewer", 2, second.digest, "approve")
    status = service.projection("applicant")
    assert (status["desired"], status["applied"], status["registry"]) == (3, 1, "verified")
    assert service.projection("applicant", 1)["digest"] == first.digest
    service.approve("reviewer", 3, third.digest, "approve")
    assert service.apply("applicant", 3, third.digest)["status"] == "applied"
    assert service.projection("applicant")["source_revision"] == 2
    assert service.recover("applicant", 1, first.digest, applied["operation"]) == applied
    with sqlite3.connect(root / "dm6-ruleswatcher.db") as db:
        assert db.execute("SELECT COUNT(*) FROM watch_jobs").fetchone() == (0,)


def test_review_expiry_epoch_and_rejection(root):
    clock = Clock()
    epochs = {"proposer": 1, "reviewer": 1, "applicant": 1}

    def authority(actor, scope):
        return epochs.get(actor) if epoch(actor, scope) is not None else None

    service = RulesWatcherModules(root, authority, clock)
    item = approved(service)
    epochs["reviewer"] = 2
    with pytest.raises(ModuleConflict, match="approval"):
        service.apply("applicant", 1, item.digest)
    epochs["reviewer"] = 1
    clock.now += timedelta(minutes=15)
    with pytest.raises(ModuleConflict, match="approval"):
        service.apply("applicant", 1, item.digest)
    new = service.propose("proposer", 1, 610)
    service.approve("reviewer", 2, new.digest, "reject")
    assert service.projection("applicant")["review"] == "reject"
    with pytest.raises(ModuleConflict, match="already reviewed"):
        service.approve("reviewer", 2, new.digest, "approve")
    with pytest.raises(ModuleConflict, match="approval"):
        service.apply("applicant", 2, new.digest)
    assert service.projection("applicant")["registry"] == "empty"


def test_migration_rolls_back_and_refuses_unknown_schema(root):
    path = root / "configuration.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE module_approvals (preexisting TEXT)")
    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        ModuleStore(path)
    with sqlite3.connect(path) as db:
        assert (
            db.execute("SELECT name FROM sqlite_schema WHERE name='module_versions'").fetchall()
            == []
        )
        assert (
            db.execute("SELECT value FROM schema_meta WHERE key='module_schema_version'").fetchall()
            == []
        )
        db.execute("DROP TABLE module_approvals")
    ModuleStore(path)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE schema_meta SET value='99' WHERE key='module_schema_version'")
    with pytest.raises(ValueError, match="Unsupported module"):
        ModuleStore(path)


def test_competing_writers_claim_only_one_effect(root, monkeypatch):
    service = RulesWatcherModules(root, epoch, Clock())
    other = RulesWatcherModules(root, epoch, Clock())
    original = WatchStore.register
    registered = []

    def track(store, source, review):
        registered.append(review.operation)
        return original(store, source, review)

    monkeypatch.setattr(WatchStore, "register", track)
    item = approved(service)
    with ThreadPoolExecutor(2) as pool:
        a, b = [pool.submit(s.apply, "applicant", 1, item.digest) for s in (service, other)]
        a_result, b_result = a.result(), b.result()
    assert {a_result["operation"], b_result["operation"]} == set(registered)
    assert len(registered) == 1
    assert service.projection("applicant")["applied"] == 1


def test_same_source_under_another_operation_does_not_confirm_original(root, monkeypatch):
    service = RulesWatcherModules(root, epoch, Clock())
    item = approved(service)

    def other_operation(record, intent):
        review = intent.review.model_copy(update={"operation": "unrelated-registration"})
        review = review.model_copy(update={"request_digest": review_payload(review)})
        actors = (
            ActorScope(
                schema_version=1,
                actor="proposer",
                role="proposer",
                scopes=(review.scope,),
                synthetic_only=True,
            ),
            ActorScope(
                schema_version=1,
                actor="reviewer",
                role="reviewer",
                scopes=(review.scope,),
                synthetic_only=True,
            ),
        )
        WatchStore(root / "dm6-ruleswatcher.db", Clock(), actors).register(
            record.payload.source, review
        )

    monkeypatch.setattr(service, "_dispatch", other_operation)
    unknown = service.apply("applicant", 1, item.digest)
    assert unknown["status"] == "outcome_unknown"
    assert service.recover("applicant", 1, item.digest, unknown["operation"]) == unknown
    view = service.projection("applicant")
    assert (view["applied"], view["held"], view["registry"]) == (0, True, "unavailable")


def crash(root_path, stage, digest):
    service = RulesWatcherModules(Path(root_path), epoch, Clock())
    if stage == "before_claim_commit":
        insert = ModuleStore.insert_intent

        def stopped(db, intent):
            insert(db, intent)
            os._exit(41)

        ModuleStore.insert_intent = staticmethod(stopped)
    elif stage == "after_claim_commit":
        service._dispatch = lambda *_: os._exit(41)
    elif stage == "watcher_before_commit":
        decision = WatchStore._decision

        def stopped(store, *args):
            decision(store, *args)
            os._exit(41)

        WatchStore._decision = stopped
    elif stage == "watcher_after_commit":
        service._complete = lambda *_: os._exit(41)
    elif stage == "after_applied_commit":
        complete = service._complete

        def stopped(*args):
            complete(*args)
            os._exit(41)

        service._complete = stopped
    else:
        raise AssertionError(stage)
    service.apply("applicant", 1, digest)


@pytest.mark.parametrize(
    "stage",
    [
        "before_claim_commit",
        "after_claim_commit",
        "watcher_before_commit",
        "watcher_after_commit",
        "after_applied_commit",
    ],
)
def test_process_exit_recovery_never_dispatches(root, stage, monkeypatch):
    service = RulesWatcherModules(root, epoch, Clock())
    item = approved(service)
    script = "import runpy, sys; runpy.run_path(sys.argv[1])['crash'](*sys.argv[2:])"
    child = subprocess.run(
        [sys.executable, "-I", "-B", "-c", script, __file__, str(root), stage, item.digest],
        timeout=20,
        capture_output=True,
    )
    assert child.returncode == 41, child.stderr.decode(errors="replace")
    reopened = RulesWatcherModules(root, epoch, Clock())
    original = reopened.projection("applicant")

    def forbidden(*args):
        pytest.fail("Recovery or repeated application dispatched a mutation")

    monkeypatch.setattr(WatchStore, "register", forbidden)
    if stage == "before_claim_commit":
        assert original["receipt"] is None and not original["held"]
        return
    receipt = original["receipt"]
    with pytest.raises(ModuleConflict, match="mismatch"):
        reopened.recover("foreign", 1, item.digest, receipt["operation"])
    with pytest.raises(ModuleConflict, match="mismatch"):
        reopened.recover("applicant", 1, item.digest, "0" * 32)
    assert reopened.apply("applicant", 1, item.digest) == receipt
    recovered = reopened.recover("applicant", 1, item.digest, receipt["operation"])
    after = reopened.projection("applicant")
    if stage in {"after_claim_commit", "watcher_before_commit"}:
        assert (recovered["status"], after["applied"], after["held"]) == (
            "outcome_unknown",
            0,
            True,
        )
        with pytest.raises(ModuleConflict, match="unresolved"):
            reopened.propose("proposer", 1, 1250)
    else:
        assert (recovered["status"], after["applied"], after["held"]) == ("applied", 1, False)
        assert after["registry"] == "verified" and after["enabled"] is False
