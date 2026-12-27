from pathlib import Path
from uuid import uuid4

import pytest

from trishul.management_api.commands import Dispatcher, Outcome, Target
from trishul.management_api.errors import Denied
from trishul.management_api.principals import Grant, Principal
from trishul.management_api.receipts import Journal, RequestIdentity


def test_replay_precedes_current_precondition_and_checks_original(tmp_path: Path) -> None:
    journal = Journal(tmp_path / "receipts.db", b"k" * 32)
    dispatcher = Dispatcher(journal, lambda: True)
    target = Target("a", "shiva", "", "config", "config:immutable")
    grant = Grant("a", "shiva", "", frozenset({"apply"}))
    principal = Principal("fixture", 1, (grant,))
    etag = '"before"'
    key = str(uuid4())
    calls = []

    def invoke(receipt: str) -> Outcome:
        nonlocal etag
        calls.append(receipt)
        etag = '"after"'
        return Outcome({"state": "applied"})

    def submit(original: str):
        return dispatcher.submit(
            authenticate=lambda: principal,
            target=target,
            kind="apply",
            scope="apply",
            key=key,
            precondition=original,
            canonical_input={"version": 1},
            current_etag=lambda: etag,
            invoke=invoke,
        )

    first = submit('"before"')
    assert submit('"before"') == first
    with pytest.raises(Denied, match="request_conflict"):
        submit('"after"')
    principal = Principal("fixture", 2, ())
    with pytest.raises(Denied, match="resource_not_found"):
        submit('"before"')
    assert calls == [first.identifier]
    journal.close()


def test_restarted_dispatch_blocks_different_principal_and_key(tmp_path: Path) -> None:
    path = tmp_path / "receipts.db"
    journal = Journal(path, b"k" * 32)
    original = RequestIdentity("one", "a", "write", str(uuid4()), "account", None)
    tag = journal.tag(original, {"secret": "synthetic value"})
    first, claimed = journal.claim(original, tag, "credential-create:a")
    assert claimed
    journal.close()
    journal = Journal(path, b"k" * 32)
    replay = journal.replay(original, tag)
    assert (
        replay is not None and replay.identifier == first.identifier and replay.phase == "unknown"
    )
    other = RequestIdentity("two", "a", "write", str(uuid4()), "account", None)
    with pytest.raises(Denied, match="operation_held"):
        journal.claim(other, journal.tag(other, {}), "credential-create:a")
    journal.close()
    assert b"synthetic value" not in path.read_bytes()


def test_login_failure_limit_survives_journal_reopen(tmp_path: Path) -> None:
    path = tmp_path / "security.db"
    journal = Journal(path, b"k" * 32)
    for _ in range(5):
        journal.login_check("fixture-principal", False)
    journal.close()
    journal = Journal(path, b"k" * 32)
    with pytest.raises(Denied, match="authentication_limit"):
        journal.login_check("fixture-principal", True)
    journal.login_check("other-principal", True)
    journal.close()
    assert b"fixture-principal" not in path.read_bytes()
