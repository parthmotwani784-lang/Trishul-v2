"""Durable receipt claims and resource fencing for disposable management stores."""

import hashlib
import hmac
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from time import time
from uuid import uuid4

from .errors import Denied

_SCHEMA = (
    """CREATE TABLE receipt (
        id TEXT PRIMARY KEY, principal TEXT NOT NULL, account TEXT NOT NULL,
        kind TEXT NOT NULL, request_key TEXT NOT NULL, tag BLOB NOT NULL,
        lane TEXT NOT NULL, phase TEXT NOT NULL, result TEXT,
        module TEXT NOT NULL, purpose TEXT NOT NULL, scope TEXT NOT NULL,
        UNIQUE(principal,account,kind,request_key)
    )""",
    """CREATE UNIQUE INDEX occupied_lane ON receipt(lane)
       WHERE phase IN ('dispatching','unknown')""",
    """CREATE TABLE resource (
       handle TEXT PRIMARY KEY, account TEXT NOT NULL, module TEXT NOT NULL,
       purpose TEXT NOT NULL, kind TEXT NOT NULL, domain_id TEXT NOT NULL,
       UNIQUE(kind,account,domain_id)
    )""",
)

_SECURITY_SCHEMA = (
    "CREATE TABLE login_failure(bucket BLOB NOT NULL, recorded REAL NOT NULL)",
    "CREATE TABLE security_event(sequence INTEGER PRIMARY KEY, action TEXT NOT NULL, result TEXT NOT NULL, recorded REAL NOT NULL)",
)


@dataclass(frozen=True, slots=True)
class RequestIdentity:
    principal: str
    account: str
    kind: str
    key: str
    target: str
    precondition: str | None

    def namespace(self) -> tuple[str, str, str, str]:
        return self.principal, self.account, self.kind, self.key


@dataclass(frozen=True, slots=True)
class Receipt:
    identifier: str
    phase: str
    result: dict[str, object] | None


@dataclass(frozen=True, slots=True)
class Resource:
    handle: str
    account: str
    module: str
    purpose: str
    kind: str
    domain_id: str


class Journal:
    def __init__(self, path: Path, comparison_key: bytes) -> None:
        if len(comparison_key) < 32:
            raise ValueError("comparison key must contain at least 32 bytes")
        self._key = comparison_key
        self._mutex = RLock()
        self._db = sqlite3.connect(path, timeout=2, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=FULL")
            with self._transaction():
                version = self._db.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    for statement in _SCHEMA:
                        self._db.execute(statement)
                    self._db.execute("PRAGMA user_version=1")
                elif version not in {1, 2, 3}:
                    raise ValueError("unsupported management journal version")
                if version < 2:
                    for statement in _SECURITY_SCHEMA:
                        self._db.execute(statement)
                    self._db.execute("PRAGMA user_version=2")
                if version < 3:
                    self._db.execute(
                        """UPDATE receipt SET phase='unknown' WHERE kind='application-requests'
                        AND phase='recorded' AND json_extract(result,'$.state')='application_outcome_unknown'"""
                    )
                    self._db.execute("PRAGMA user_version=3")
                self._db.execute("UPDATE receipt SET phase='unknown' WHERE phase='dispatching'")
        except BaseException:
            self._db.close()
            raise

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        with self._mutex:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise

    def close(self) -> None:
        with self._mutex:
            self._db.close()

    def lane_held(self, lane: str) -> bool:
        with self._mutex:
            return (
                self._db.execute(
                    "SELECT 1 FROM receipt WHERE lane=? AND phase IN ('dispatching','unknown')",
                    (lane,),
                ).fetchone()
                is not None
            )

    def login_check(self, principal_bucket: str, valid: bool) -> None:
        """Commit throttling across restarts using keyed fixture principal buckets."""
        bucket = hmac.digest(self._key, principal_bucket.encode("utf-8"), hashlib.sha256)
        with self._transaction():
            now = time()
            self._db.execute("DELETE FROM login_failure WHERE recorded <= ?", (now - 300,))
            recent = self._db.execute(
                "SELECT count(*) FROM login_failure WHERE recorded > ?",
                (now - 60,),
            ).fetchone()[0]
            matches = self._db.execute(
                "SELECT count(*) FROM login_failure WHERE bucket=?",
                (bucket,),
            ).fetchone()[0]
            limited = recent >= 20 or matches >= 5
            if not valid and not limited:
                self._db.execute("INSERT INTO login_failure VALUES (?,?)", (bucket, now))
            self._audit("login", "limited" if limited else "allowed" if valid else "denied")
        if limited:
            raise Denied(429, "authentication_limit")

    def _audit(self, action: str, result: str) -> None:
        self._db.execute(
            "INSERT INTO security_event(action,result,recorded) VALUES (?,?,?)",
            (action, result, time()),
        )
        self._db.execute(
            "DELETE FROM security_event WHERE sequence <= (SELECT max(sequence)-10000 FROM security_event)"
        )

    def tag(self, identity: RequestIdentity, canonical_input: object) -> bytes:
        encoded = json.dumps(
            [identity.target, identity.precondition, canonical_input],
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        return hmac.digest(self._key, encoded, hashlib.sha256)

    @staticmethod
    def _view(row: sqlite3.Row) -> Receipt:
        result = json.loads(row["result"]) if row["result"] is not None else None
        return Receipt(row["id"], row["phase"], result)

    def _match(self, identity: RequestIdentity, tag: bytes) -> Receipt | None:
        row = self._db.execute(
            "SELECT * FROM receipt WHERE principal=? AND account=? AND kind=? AND request_key=?",
            identity.namespace(),
        ).fetchone()
        if row is None:
            return None
        if not hmac.compare_digest(row["tag"], tag):
            raise Denied(409, "request_conflict")
        return self._view(row)

    def replay(self, identity: RequestIdentity, tag: bytes) -> Receipt | None:
        """Call only after current authorization for the submitted target."""
        with self._mutex:
            return self._match(identity, tag)

    def claim(
        self,
        identity: RequestIdentity,
        tag: bytes,
        lane: str,
        *,
        module: str = "",
        purpose: str = "",
        scope: str = "",
    ) -> tuple[Receipt, bool]:
        with self._transaction():
            replay = self._match(identity, tag)
            if replay is not None:
                return replay, False
            if self._db.execute("SELECT count(*) FROM receipt").fetchone()[0] >= 10000:
                raise Denied(503, "journal_capacity")
            if self._db.execute(
                "SELECT 1 FROM receipt WHERE lane=? AND phase IN ('dispatching','unknown')",
                (lane,),
            ).fetchone():
                raise Denied(409, "operation_held")
            identifier = uuid4().hex
            self._db.execute(
                "INSERT INTO receipt VALUES (?,?,?,?,?,?,?,'dispatching',NULL,?,?,?)",
                (identifier, *identity.namespace(), tag, lane, module, purpose, scope),
            )
            self._audit("dispatch", "claimed")
            return Receipt(identifier, "dispatching", None), True

    def record(
        self,
        receipt: Receipt,
        result: dict[str, object],
        *,
        uncertain: bool = False,
        resource: Resource | None = None,
        resolved_application: tuple[str, str] | None = None,
    ) -> Receipt:
        phase = "unknown" if uncertain else "recorded"
        with self._transaction():
            if resource is not None:
                self._insert_resource(resource)
            changed = self._db.execute(
                "UPDATE receipt SET phase=?, result=? WHERE id=? AND phase='dispatching'",
                (phase, json.dumps(result, allow_nan=False), receipt.identifier),
            )
            if changed.rowcount != 1:
                raise Denied(409, "receipt_not_owned")
            if resolved_application is not None and not uncertain:
                original, configuration = resolved_application
                self._db.execute(
                    """UPDATE receipt SET phase='recorded', result=?
                    WHERE id=? AND lane=? AND kind='application-requests' AND phase='unknown'""",
                    (
                        json.dumps(result, allow_nan=False),
                        original,
                        f"configuration:{configuration}",
                    ),
                )
            self._audit("dispatch", phase)
            if result.get("code") == "credential_reference_unusable":
                self._audit("credential_reference", "unusable")
        return Receipt(receipt.identifier, phase, result)

    def _insert_resource(self, resource: Resource) -> None:
        self._db.execute(
            "INSERT INTO resource VALUES (?,?,?,?,?,?)",
            (
                resource.handle,
                resource.account,
                resource.module,
                resource.purpose,
                resource.kind,
                resource.domain_id,
            ),
        )

    def credential_hold(
        self,
        identifier: str,
        principal: str,
    ) -> tuple[str, str, str, str, Receipt, str] | None:
        with self._mutex:
            row = self._db.execute(
                """SELECT * FROM receipt WHERE id=? AND principal=?
                AND lane='credentials:' || account""",
                (identifier, principal),
            ).fetchone()
            if row is None:
                return None
            return (*self._scoped_receipt(row), row["kind"])

    def complete_credential(
        self,
        receipt: Receipt,
        principal: str,
        result: dict[str, object],
        resource: Resource | None,
    ) -> Receipt:
        with self._transaction():
            changed = self._db.execute(
                """UPDATE receipt SET phase='recorded', result=? WHERE id=? AND principal=?
                AND phase='unknown' AND lane='credentials:' || account""",
                (json.dumps(result, allow_nan=False), receipt.identifier, principal),
            )
            if changed.rowcount != 1:
                raise Denied(409, "receipt_not_owned")
            if resource is not None:
                self._insert_resource(resource)
            self._audit("credential_recovery", "recorded")
        return Receipt(receipt.identifier, "recorded", result)

    def resource(self, handle: str) -> Resource | None:
        with self._mutex:
            row = self._db.execute("SELECT * FROM resource WHERE handle=?", (handle,)).fetchone()
            return Resource(*row) if row else None

    def complete_launcher(
        self, receipt: Receipt, principal: str, result: dict[str, object]
    ) -> Receipt:
        """Record verified owner evidence only for an original Launcher receipt."""
        with self._transaction():
            changed = self._db.execute(
                """UPDATE receipt SET phase='recorded', result=?
                WHERE id=? AND principal=? AND phase='unknown' AND lane='launcher:offline'
                AND module='launcher' AND kind IN ('launcher-start','launcher-stop')""",
                (json.dumps(result, allow_nan=False), receipt.identifier, principal),
            )
            if changed.rowcount != 1:
                raise Denied(409, "receipt_not_owned")
            self._audit("launcher_recovery", "recorded")
        return Receipt(receipt.identifier, "recorded", result)

    def pending_launcher(self, principal: str) -> tuple[str, str, str, str, Receipt] | None:
        with self._mutex:
            row = self._db.execute(
                """SELECT * FROM receipt WHERE principal=? AND lane='launcher:offline'
                AND module='launcher' AND phase IN ('dispatching','unknown')""",
                (principal,),
            ).fetchone()
            return self._scoped_receipt(row) if row else None

    def resource_for(self, *, account: str, kind: str, domain: str) -> Resource | None:
        with self._mutex:
            row = self._db.execute(
                "SELECT * FROM resource WHERE account=? AND kind=? AND domain_id=?",
                (account, kind, domain),
            ).fetchone()
            return Resource(*row) if row else None

    def status(self, identifier: str, principal: str) -> tuple[str, str, str, str, Receipt] | None:
        with self._mutex:
            row = self._db.execute(
                "SELECT * FROM receipt WHERE id=? AND principal=?",
                (identifier, principal),
            ).fetchone()
            return self._scoped_receipt(row) if row else None

    def status_by_key(
        self, request_key: str, principal: str, account: str, kind: str
    ) -> tuple[str, str, str, str, Receipt] | None:
        with self._mutex:
            row = self._db.execute(
                "SELECT * FROM receipt WHERE request_key=? AND principal=? AND account=? AND kind=?",
                (request_key, principal, account, kind),
            ).fetchone()
            return self._scoped_receipt(row) if row else None

    def _scoped_receipt(self, row: sqlite3.Row) -> tuple[str, str, str, str, Receipt]:
        return row["account"], row["module"], row["purpose"], row["scope"], self._view(row)
