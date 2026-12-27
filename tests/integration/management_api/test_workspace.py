"""Prove ownership across processes and reopen using only a synthetic workspace."""

import subprocess
import sys

import pytest

from trishul.management_api.errors import Denied
from trishul.management_api.service import disposable_routes
from trishul.management_api.workspace import create_workspace


def test_running_composition_excludes_other_process_and_reopens() -> None:
    key = b"fixture workspace ownership key".ljust(32, b"_")
    identifier = create_workspace(("a",), key)
    code = """
import sys
from trishul.management_api.errors import Denied
from trishul.management_api.service import disposable_routes
try:
    with disposable_routes({}, ('a',), workspace_id=sys.argv[1], workspace_key=bytes.fromhex(sys.argv[2])):
        pass
except Denied as error:
    if error.code == 'workspace_occupied':
        sys.exit(42)
    raise
"""
    with disposable_routes({}, ("a",), workspace_id=identifier, workspace_key=key) as (_, handles):
        child = subprocess.run(
            [sys.executable, "-I", "-B", "-c", code, identifier, key.hex()],
            check=False,
            capture_output=True,
            timeout=10,
        )
        assert child.returncode == 42, child.stderr
    with pytest.raises(Denied, match="workspace_unverified"):
        with disposable_routes({}, ("b",), workspace_id=identifier, workspace_key=key):
            pytest.fail("changed account registry must not open the workspace")
    with disposable_routes({}, ("a",), workspace_id=identifier, workspace_key=key) as (_, reopened):
        assert reopened == handles
