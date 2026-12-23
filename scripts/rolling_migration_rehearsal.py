"""Create a guarded *copy* of a disposable offline Guardian store.

This is a migration rehearsal, not an in-place or production migration. The
caller supplies the experimental guard installer. No operation changes the
source file, no existing destination is overwritten, and a failed destination
is left for inspection. Readers and writers must not be pointed at this copy
as a production store.
"""

import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any


def rehearse_copy(ledger: Any, destination: Path, install: Any) -> Any:
    """Back up a supported source and install the fixture guard on the copy."""
    destination = destination.resolve()
    descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    with ledger._connect() as source:
        ledger._check(source)
        with closing(sqlite3.connect(destination)) as target:
            source.backup(target)
            result = target.execute("PRAGMA integrity_check").fetchone()
            if result is None or result[0] != "ok":
                raise RuntimeError("Copied store failed integrity check")
    copied = type(ledger)(destination, ledger._clock, ledger.trust)
    outcome = install(copied)
    if outcome.status != "committed":
        raise RuntimeError("Guard installation did not commit: " + outcome.reason)
    with copied._connect() as db:
        result = db.execute("PRAGMA integrity_check").fetchone()
        if result is None or result[0] != "ok":
            raise RuntimeError("Guarded copy failed integrity check")
    return copied
