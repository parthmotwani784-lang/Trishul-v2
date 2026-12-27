import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from trishul.configuration.store import ConfigurationStore
from trishul.management_api.errors import Denied
from trishul.management_api.receipts import Journal, RequestIdentity


@pytest.mark.parametrize(
    "boundary", ["before-claim", "after-claim", "after-effect", "after-receipt"]
)
def test_process_exit_keeps_receipt_truthful(tmp_path: Path, boundary: str) -> None:
    path = tmp_path / "transport.sqlite"
    effect = tmp_path / "effect"
    key = str(uuid4())
    code = """
import os, sys
from pathlib import Path
from trishul.configuration.store import ConfigurationStore
from trishul.contracts.config_management import AccountConfigPayload
from trishul.management_api.receipts import Journal, RequestIdentity

path, effect, key, boundary = sys.argv[1:]
journal = Journal(Path(path), b'fixture-key'.ljust(32, b'0'))
identity = RequestIdentity('first', 'a', 'write', key, 'fixture', None)
if boundary == 'before-claim':
    os._exit(17)
receipt, claimed = journal.claim(identity, journal.tag(identity, {}), 'account:a')
assert claimed
if boundary == 'after-claim':
    os._exit(17)
store = ConfigurationStore(database_path=effect)
store.create_draft(config_id='fixture', account_key='a', module='shiva', operation_id=receipt.identifier,
    payload=AccountConfigPayload(alias='fixture', account_number='fixture', broker='fixture',
        platform='mt5', server='fixture', environment='demo', account_type='fixture', currency='USD'))
if boundary == 'after-effect':
    os._exit(17)
journal.record(receipt, {'outcome': 'synthetic effect recorded'})
os._exit(17)
"""
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", code, str(path), str(effect), key, boundary],
        env={k: v for k, v in os.environ.items() if k.upper() not in {"PYTHONPATH", "PYTHONHOME"}},
        capture_output=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 17, result.stderr
    with pytest.MonkeyPatch.context():
        journal = Journal(path, b"fixture-key".ljust(32, b"0"))
        original = RequestIdentity("first", "a", "write", key, "fixture", None)
        replay = journal.replay(original, journal.tag(original, {}))
        if boundary == "before-claim":
            assert replay is None
        elif boundary == "after-receipt":
            assert replay is not None and replay.phase == "recorded"
        else:
            assert replay is not None and replay.phase == "unknown"
            competing = RequestIdentity("second", "a", "write", str(uuid4()), "fixture", None)
            with pytest.raises(Denied, match="operation_held"):
                journal.claim(competing, journal.tag(competing, {}), "account:a")
        assert effect.exists() == (boundary in {"after-effect", "after-receipt"})
        if effect.exists():
            store = ConfigurationStore(database_path=str(effect))
            record = store.get("fixture")
            assert record is not None and replay is not None
            assert record.operation_id == replay.identifier
            store.close()
        journal.close()
