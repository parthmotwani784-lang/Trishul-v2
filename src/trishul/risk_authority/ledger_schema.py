"""Local SQLite candidate schema, version 1."""

APPLICATION_ID = 0x54525632
SCHEMA_VERSION = 1

SCHEMA = (
    """
    CREATE TABLE portfolios (
        id TEXT PRIMARY KEY,
        revision TEXT NOT NULL,
        currency TEXT NOT NULL,
        ceiling TEXT NOT NULL,
        reserved TEXT NOT NULL,
        committed TEXT NOT NULL
    ) STRICT
    """,
    """
    CREATE TABLE accounts (
        id TEXT PRIMARY KEY,
        config BLOB NOT NULL,
        portfolio_id TEXT NOT NULL REFERENCES portfolios(id),
        reserved TEXT NOT NULL,
        committed TEXT NOT NULL
    ) STRICT
    """,
    """
    CREATE TABLE reservations (
        account TEXT NOT NULL REFERENCES accounts(id),
        intent TEXT NOT NULL,
        request_digest TEXT NOT NULL,
        request BLOB NOT NULL,
        decision BLOB NOT NULL,
        reservation BLOB NOT NULL,
        reserved TEXT NOT NULL,
        committed TEXT NOT NULL,
        filled TEXT NOT NULL,
        status TEXT NOT NULL CHECK (
            status IN ('reserved', 'accepted', 'partial_fill', 'filled', 'unknown',
                       'canceled', 'rejected')
        ),
        broker_order TEXT,
        last_event TEXT,
        PRIMARY KEY (account, intent)
    ) STRICT
    """,
    "CREATE INDEX unresolved_account ON reservations(account) WHERE status = 'unknown'",
    """
    CREATE TABLE intents (
        account TEXT NOT NULL,
        id TEXT NOT NULL,
        payload BLOB NOT NULL,
        PRIMARY KEY (account, id),
        FOREIGN KEY (account, id) REFERENCES reservations(account, intent)
    ) STRICT
    """,
    """
    CREATE TABLE outbox (
        id TEXT PRIMARY KEY,
        account TEXT NOT NULL,
        intent TEXT NOT NULL,
        payload BLOB NOT NULL,
        UNIQUE (account, intent),
        FOREIGN KEY (account, intent) REFERENCES intents(account, id)
    ) STRICT
    """,
    """
    CREATE TABLE broker_events (
        account TEXT NOT NULL,
        event TEXT NOT NULL,
        intent TEXT NOT NULL,
        digest TEXT NOT NULL,
        payload BLOB NOT NULL,
        PRIMARY KEY (account, event),
        FOREIGN KEY (account, intent) REFERENCES intents(account, id)
    ) STRICT
    """,
    """
    CREATE TABLE conflicts (
        account TEXT NOT NULL REFERENCES accounts(id),
        kind TEXT NOT NULL,
        key TEXT NOT NULL,
        digest TEXT NOT NULL,
        PRIMARY KEY (account, kind, key, digest)
    ) STRICT
    """,
)
