"""Durable synthetic strategy version registry with explicit reviewer trust."""

import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from strategy_v5 import Approval
from strategy_v6 import ComposedStrategy


class StrategyRegistry:
    def __init__(self, path: Path, reviewers: frozenset[str], *, capacity: int = 128):
        if not reviewers or not 1 <= capacity <= 1024:
            raise ValueError("bounded trusted reviewer configuration required")
        self._path, self._reviewers, self._capacity = path, reviewers, capacity
        with sqlite3.connect(path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS a24_strategies (
                identity TEXT PRIMARY KEY, name TEXT NOT NULL, version INTEGER NOT NULL,
                configuration TEXT NOT NULL, proposer TEXT NOT NULL, reviewer TEXT,
                evidence TEXT, accounts TEXT, deployment TEXT NOT NULL CHECK(deployment IN
                ('proposed','shadow','active','revoked')), UNIQUE(name,version)) STRICT""")

    def propose(self, strategy: ComposedStrategy, proposer: str) -> None:
        if not proposer or not strategy.name or strategy.version < 1:
            raise ValueError("strategy and proposer required")
        with sqlite3.connect(self._path) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT name,version,configuration,proposer FROM a24_strategies WHERE identity=?",
                (strategy.identity,),
            ).fetchone()
            expected = (strategy.name, strategy.version, strategy.configuration_digest, proposer)
            if existing is not None:
                if existing != expected:
                    raise ValueError("immutable strategy identity conflict")
                return
            if db.execute("SELECT count(*) FROM a24_strategies").fetchone()[0] >= self._capacity:
                raise ValueError("strategy registry capacity exceeded")
            db.execute(
                "INSERT INTO a24_strategies VALUES(?,?,?,?,?,NULL,NULL,NULL,'proposed')",
                (strategy.identity, *expected),
            )

    def approve(
        self,
        strategy: ComposedStrategy,
        *,
        reviewer: str,
        evidence: str,
        deployment: Literal["shadow", "active"],
        accounts: tuple[str, ...],
    ) -> Approval:
        if reviewer not in self._reviewers or not re.fullmatch(r"[0-9a-f]{64}", evidence):
            raise PermissionError("trusted synthetic reviewer and evidence digest required")
        if deployment not in {"shadow", "active"}:
            raise ValueError("unsupported deployment")
        if (
            not 1 <= len(accounts) <= 100
            or any(not item for item in accounts)
            or len(set(accounts)) != len(accounts)
        ):
            raise ValueError("explicit unique bounded account scope required")
        with sqlite3.connect(self._path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT configuration,proposer,deployment FROM a24_strategies WHERE identity=?",
                (strategy.identity,),
            ).fetchone()
            if (
                row is None
                or row[0] != strategy.configuration_digest
                or row[1] == reviewer
                or row[2] != "proposed"
            ):
                raise PermissionError("strategy review mismatch or already decided")
            db.execute(
                "UPDATE a24_strategies SET reviewer=?,evidence=?,accounts=?,deployment=? WHERE identity=?",
                (reviewer, evidence, json.dumps(sorted(accounts)), deployment, strategy.identity),
            )
        return Approval(
            strategy.identity, strategy.configuration_digest, reviewer, evidence, deployment
        )

    def revoke(self, strategy: ComposedStrategy, *, reviewer: str) -> None:
        if reviewer not in self._reviewers:
            raise PermissionError("trusted synthetic reviewer required")
        with sqlite3.connect(self._path) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS a24_revoked_active (
               identity TEXT PRIMARY KEY) STRICT""")
            db.execute(
                """INSERT INTO a24_revoked_active SELECT identity FROM a24_strategies
                   WHERE identity=? AND configuration=? AND deployment='active'""",
                (strategy.identity, strategy.configuration_digest),
            )
            updated = db.execute(
                "UPDATE a24_strategies SET deployment='revoked' WHERE identity=? AND configuration=? AND deployment IN ('active','shadow')",
                (strategy.identity, strategy.configuration_digest),
            )
            if updated.rowcount != 1:
                raise ValueError("active or shadow strategy required")

    @contextmanager
    def entry_fence(self, strategy: ComposedStrategy, account: str) -> Iterator[bool]:
        """Serialize synthetic entry dispatch with revocation of the exact version."""
        with sqlite3.connect(self._path, timeout=0) as db:
            try:
                db.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as error:
                if error.sqlite_errorcode & 255 not in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
                    raise
                yield False
                return
            approval = self.approval(strategy, account)
            yield approval is not None and approval.deployment == "active"

    def approval(
        self, strategy: ComposedStrategy, account: str, *, historical: bool = False
    ) -> Approval | None:
        with sqlite3.connect(self._path, timeout=0) as db:
            row = db.execute(
                "SELECT configuration,reviewer,evidence,deployment,accounts FROM a24_strategies WHERE identity=?",
                (strategy.identity,),
            ).fetchone()
            archived = (
                historical
                and row is not None
                and row[3] == "revoked"
                and db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='a24_revoked_active' AND type='table'"
                ).fetchone()
                is not None
                and db.execute(
                    "SELECT 1 FROM a24_revoked_active WHERE identity=?", (strategy.identity,)
                ).fetchone()
                is not None
            )
        if (
            row is None
            or row[0] != strategy.configuration_digest
            or not archived
            and row[3] not in {"active", "shadow"}
            or account not in json.loads(row[4])
        ):
            return None
        if row[1] not in self._reviewers:
            return None
        return Approval(strategy.identity, row[0], row[1], row[2], "active" if archived else row[3])
