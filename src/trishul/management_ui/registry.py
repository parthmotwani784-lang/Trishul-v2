"""Identity and alias authority for an exclusively owned offline workspace."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import StringConstraints

from trishul.contracts.config_management import AccountConfigPayload
from trishul.contracts.credential import CredentialPurpose
from trishul.contracts.identity import AccountIdentity
from trishul.contracts.types import Identifier
from trishul.management_api.contracts import DTO
from trishul.management_api.errors import Denied
from trishul.management_api.principals import Grant, Principal

DigitAccount = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,32}$")]
CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
_ACCOUNT_PERMISSIONS = {
    "registry:read": {"config:read", "audit:read", "operations:read"},
    "registry:configure": {
        "config:create",
        "config:validate",
        "config:request_approval",
        "config:revise",
    },
    "registry:credentials": {"credential:associate"},
    "registry:approve": {"config:approve"},
    "registry:apply": {"config:apply"},
    "registry:recover": {"config:reconcile"},
}
_CREDENTIAL_PERMISSIONS = {
    "registry:read": {"credential:metadata:read", "operations:read"},
    "registry:credentials": {
        "credential:write",
        "credential:verify",
        "credential:replace",
        "credential:rotate",
        "credential:handover",
        "credential:revoke",
    },
    "registry:recover": {"credential:recover"},
}


class RegistrationInput(DTO):
    alias: Identifier
    platform: Literal["fixture-terminal", "fixture-api"]
    broker: Literal["fixture-broker"]
    server: Literal["fixture-server"]
    account_type: Literal["evaluation", "investor", "personal"]
    account_number: DigitAccount
    login_id: Identifier | None = None
    currency: CurrencyCode

    def payload(self) -> AccountConfigPayload:
        if self.platform == "fixture-api" and (self.account_type != "personal" or self.login_id):
            raise Denied(422, "invalid_fixture_catalog_combination")
        if self.platform == "fixture-terminal" and (
            self.account_type not in {"evaluation", "investor"} or self.login_id is None
        ):
            raise Denied(422, "invalid_fixture_catalog_combination")
        return AccountConfigPayload(
            schema_version=1,
            **self.model_dump(),
            environment="demo",
            execution_enabled=False,
            investor_read_only=self.account_type == "investor",
        )


class RevisionInput(DTO):
    desired_version: int
    alias: Identifier
    account_group: Identifier | None = None


class AssociationInput(DTO):
    desired_version: int
    credential_handle: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
    credential_version: int
    purpose: CredentialPurpose


@dataclass(frozen=True, slots=True)
class Account:
    key: str
    handle: str
    alias: str
    payload: AccountConfigPayload

    @property
    def purposes(self) -> tuple[CredentialPurpose, ...]:
        if self.payload.investor_read_only:
            return ("investor_password",)
        if self.payload.platform == "fixture-api":
            return ("api_key", "api_secret")
        return ("trading_password", "investor_password")

    def summary(self) -> dict[str, object]:
        return {
            "handle": self.handle,
            "alias": self.alias,
            "status": "registered",
            "platform": self.payload.platform,
            "account_type": self.payload.account_type,
            "execution_enabled": False,
        }


_SCHEMA = (
    """CREATE TABLE dm4_accounts (
        key TEXT PRIMARY KEY, handle TEXT NOT NULL UNIQUE, owner TEXT NOT NULL,
        environment TEXT NOT NULL, broker TEXT NOT NULL, server TEXT NOT NULL,
        account_number TEXT NOT NULL, alias TEXT NOT NULL, payload TEXT NOT NULL,
        UNIQUE(environment, broker, server, account_number))""",
    "CREATE INDEX dm4_accounts_owner ON dm4_accounts(owner,key)",
    """CREATE TABLE dm4_aliases (
        normalized TEXT PRIMARY KEY, account TEXT NOT NULL REFERENCES dm4_accounts(key))""",
    """CREATE TABLE dm4_registration_intents (
        owner TEXT NOT NULL, request_key TEXT NOT NULL, input TEXT NOT NULL,
        receipt TEXT NOT NULL UNIQUE, account TEXT NOT NULL REFERENCES dm4_accounts(key),
        result TEXT NOT NULL, PRIMARY KEY(owner,request_key))""",
    """CREATE TABLE dm4_credential_bindings (
        account TEXT NOT NULL REFERENCES dm4_accounts(key), config_version INTEGER NOT NULL,
        purpose TEXT NOT NULL, handle TEXT NOT NULL, ref TEXT NOT NULL, credential_version INTEGER NOT NULL,
        operation TEXT NOT NULL UNIQUE, PRIMARY KEY(account,config_version,purpose))""",
    """CREATE TRIGGER dm4_reserve_configuration_alias
    AFTER INSERT ON config_versions WHEN json_extract(NEW.payload, '$.type')='account'
      AND EXISTS(SELECT 1 FROM config_records r JOIN dm4_accounts a ON r.account_key=a.key
                 WHERE r.config_id=NEW.config_id)
    BEGIN
      SELECT RAISE(ABORT,'registry_alias_conflict')
      WHERE EXISTS(
        SELECT 1 FROM dm4_aliases a JOIN config_records r ON r.config_id=NEW.config_id
        WHERE a.normalized=lower(trim(json_extract(NEW.payload,'$.alias'))) AND a.account!=r.account_key
      );
      INSERT INTO dm4_aliases(normalized,account)
        SELECT lower(trim(json_extract(NEW.payload,'$.alias'))),account_key
        FROM config_records WHERE config_id=NEW.config_id
        ON CONFLICT(normalized) DO NOTHING;
      UPDATE dm4_accounts SET alias=json_extract(NEW.payload,'$.alias')
        WHERE key=(SELECT account_key FROM config_records WHERE config_id=NEW.config_id);
    END""",
)


def parse_key(value: str) -> str:
    try:
        parsed = UUID(value)
    except ValueError:
        raise Denied(400, "invalid_request_key") from None
    if parsed.version != 4 or str(parsed) != value:
        raise Denied(400, "invalid_request_key")
    return value


class Registry:
    def __init__(self, database: Path) -> None:
        self._database = database
        with self._write() as db:
            db.execute("CREATE TABLE IF NOT EXISTS dm4_schema(version INTEGER NOT NULL)")
            versions = [row[0] for row in db.execute("SELECT version FROM dm4_schema")]
            if not versions:
                if db.execute("SELECT 1 FROM config_records LIMIT 1").fetchone():
                    raise ValueError("account registry requires a new owned workspace")
                for statement in _SCHEMA:
                    db.execute(statement)
                db.execute("INSERT INTO dm4_schema VALUES (1)")
            elif versions != [1]:
                raise ValueError("unsupported registry schema")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._database, timeout=3)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        return db

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def _view(row: sqlite3.Row) -> Account:
        return Account(
            row["key"],
            row["handle"],
            row["alias"],
            AccountConfigPayload.model_validate_json(row["payload"]),
        )

    def resolve(self, handle: str) -> str | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT key FROM dm4_accounts WHERE handle=?", (handle,)).fetchone()
        return str(row[0]) if row else None

    def owned(self, owner: str, handle: str) -> Account:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM dm4_accounts WHERE owner=? AND handle=?", (owner, handle)
            ).fetchone()
        if row is None:
            raise Denied(404, "resource_not_found")
        return self._view(row)

    def directory(
        self, owner: str, search: str, after: str | None, limit: int
    ) -> dict[str, object]:
        if not 1 <= limit <= 50 or len(search) > 64:
            raise Denied(422, "invalid_directory_query")
        prefix = search.strip().lower()
        with closing(self._connect()) as db:
            cursor = ""
            if after is not None:
                row = db.execute(
                    "SELECT key FROM dm4_accounts WHERE owner=? AND handle=?", (owner, after)
                ).fetchone()
                if row is None:
                    raise Denied(404, "resource_not_found")
                cursor = row[0]
            rows = db.execute(
                """SELECT * FROM dm4_accounts WHERE owner=? AND key>?
                AND substr(lower(alias),1,length(?))=? ORDER BY key LIMIT ?""",
                (owner, cursor, prefix, prefix, limit + 1),
            ).fetchall()
        return {
            "items": [self._view(row).summary() for row in rows[:limit]],
            "next": rows[limit - 1]["handle"] if len(rows) > limit else None,
        }

    def grants(self, principal: Principal) -> tuple[Grant, ...]:
        """Project only explicitly delegated capabilities onto the principal's accounts."""

        def scopes(permissions: dict[str, set[str]]) -> frozenset[str]:
            return frozenset(
                action
                for permission, actions in permissions.items()
                if principal.permits(account="", module="shiva", purpose="", scope=permission)
                for action in actions
            )

        account_scopes = scopes(_ACCOUNT_PERMISSIONS)
        credential_scopes = scopes(_CREDENTIAL_PERMISSIONS)
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM dm4_accounts WHERE owner=? ORDER BY key", (principal.identifier,)
            )
            accounts = [self._view(row) for row in rows]
        return tuple(
            grant
            for account in accounts
            for grant in (
                Grant(account.key, "shiva", "", account_scopes),
                *(
                    Grant(account.key, "shiva", purpose, credential_scopes)
                    for purpose in account.purposes
                ),
            )
        )

    @staticmethod
    def _receipt(row: sqlite3.Row) -> dict[str, object]:
        return {
            "identifier": row["receipt"],
            "phase": "recorded",
            "result": AccountConfigPayload.model_validate_json(row["result"]).alias,
            "account_handle": row["handle"],
            "registration": "registered",
            "execution_enabled": False,
        }

    def lookup(self, owner: str, request_key: str) -> dict[str, object]:
        parse_key(request_key)
        with closing(self._connect()) as db:
            row = self._lookup(db, owner, request_key)
        if row is None:
            raise Denied(404, "resource_not_found")
        return self._receipt(row)

    @staticmethod
    def _lookup(db: sqlite3.Connection, owner: str, request_key: str) -> sqlite3.Row | None:
        row = db.execute(
            """SELECT i.*, a.handle FROM dm4_registration_intents i JOIN dm4_accounts a ON a.key=i.account
            WHERE i.owner=? AND i.request_key=?""",
            (owner, request_key),
        ).fetchone()
        return row if isinstance(row, sqlite3.Row) else None

    def register(self, owner: str, request_key: str, entry: RegistrationInput) -> dict[str, object]:
        parse_key(request_key)
        payload = entry.payload()
        identity = AccountIdentity(
            schema_version=1,
            environment="demo",
            broker_id=entry.broker,
            server_id=entry.server,
            account_id=entry.account_number,
        )
        canonical = entry.model_dump_json()
        with self._write() as db:
            existing = self._lookup(db, owner, request_key)
            if existing is not None:
                if existing["input"] != canonical:
                    raise Denied(409, "request_conflict")
                return self._receipt(existing)
            key, handle, receipt = uuid4().hex, uuid4().hex, uuid4().hex
            try:
                db.execute(
                    "INSERT INTO dm4_accounts VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        key,
                        handle,
                        owner,
                        identity.environment,
                        identity.broker_id,
                        identity.server_id,
                        identity.account_id,
                        payload.alias,
                        payload.model_dump_json(),
                    ),
                )
                db.execute("INSERT INTO dm4_aliases VALUES (?,?)", (payload.alias.lower(), key))
            except sqlite3.IntegrityError:
                raise Denied(409, "account_identity_or_alias_conflict") from None
            db.execute(
                "INSERT INTO dm4_registration_intents VALUES (?,?,?,?,?,?)",
                (owner, request_key, canonical, receipt, key, payload.model_dump_json()),
            )
            row = self._lookup(db, owner, request_key)
            assert row is not None
            return self._receipt(row)

    def bind(self, account: str, entry: AssociationInput, ref: str, operation: str) -> None:
        with self._write() as db:
            try:
                db.execute(
                    "INSERT INTO dm4_credential_bindings VALUES (?,?,?,?,?,?,?)",
                    (
                        account,
                        entry.desired_version,
                        entry.purpose,
                        entry.credential_handle,
                        ref,
                        entry.credential_version,
                        operation,
                    ),
                )
            except sqlite3.IntegrityError:
                raise Denied(409, "credential_binding_conflict") from None

    def bindings(self, account: str, version: int) -> list[sqlite3.Row]:
        with closing(self._connect()) as db:
            return list(
                db.execute(
                    "SELECT * FROM dm4_credential_bindings WHERE account=? AND config_version=? ORDER BY purpose",
                    (account, version),
                )
            )
