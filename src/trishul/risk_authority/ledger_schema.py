"""Local SQLite candidate schemas and additive account-management migration."""

APPLICATION_ID = 0x54525632
SCHEMA_VERSION = 1
MANAGED_VERSION = 2
LEGACY_INTEGRATED_VERSION = 3
EXPOSURE_INTEGRATED_VERSION = 4
INTEGRATED_VERSION = 5
GUARDIAN_VERSION = 6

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


MANAGED_SCHEMA = (
    """
    CREATE TABLE account_profiles (
        account TEXT NOT NULL REFERENCES accounts(id),
        revision INTEGER NOT NULL CHECK (revision > 0),
        payload BLOB NOT NULL,
        PRIMARY KEY (account, revision)
    ) STRICT
    """,
    """
    CREATE TABLE session_leases (
        account TEXT NOT NULL REFERENCES accounts(id),
        fence INTEGER NOT NULL CHECK (fence > 0),
        payload BLOB NOT NULL,
        revoked_at TEXT,
        PRIMARY KEY (account, fence)
    ) STRICT
    """,
    """
    CREATE TABLE legacy_signals (
        account TEXT NOT NULL REFERENCES accounts(id),
        signal TEXT NOT NULL,
        PRIMARY KEY (account, signal)
    ) STRICT
    """,
    "CREATE INDEX broker_events_by_intent ON broker_events(account, intent)",
)

# F1/F2 Safety Remediation tables (added at INTEGRATED_VERSION = 5)
F1_F2_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS terminal_exposure_reviews (
        review_id TEXT PRIMARY KEY,
        account TEXT NOT NULL REFERENCES accounts(id),
        portfolio_id TEXT NOT NULL,
        portfolio_revision TEXT NOT NULL,
        account_revision TEXT NOT NULL,
        session BLOB NOT NULL,
        strategy BLOB NOT NULL,
        signal_id TEXT NOT NULL,
        original_intent_id TEXT NOT NULL,
        original_broker_order_id TEXT,
        terminal_broker_order_id TEXT,
        terminal_broker_event_id TEXT,
        terminal_cumulative_quantity TEXT NOT NULL,
        terminal_fill_price TEXT,
        terminal_event_at TEXT NOT NULL,
        reviewed_at TEXT NOT NULL,
        reviewed_by TEXT NOT NULL,
        liability_delta TEXT NOT NULL,
        exposure_before TEXT NOT NULL,
        exposure_after TEXT NOT NULL
    ) STRICT
    """,
    "CREATE INDEX IF NOT EXISTS terminal_reviews_by_intent ON terminal_exposure_reviews(account, original_intent_id)",
    """
    CREATE TABLE IF NOT EXISTS broker_order_replacements (
        replacement_id TEXT PRIMARY KEY,
        account TEXT NOT NULL REFERENCES accounts(id),
        original_broker_order_id TEXT NOT NULL,
        replacement_broker_order_id TEXT NOT NULL,
        original_broker_event_id TEXT,
        replacement_reason TEXT NOT NULL CHECK (
            replacement_reason IN ('retry', 'modify', 'cancel_replace', 'unknown')
        ),
        session BLOB NOT NULL,
        strategy BLOB NOT NULL,
        signal_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        approved_at TEXT,
        approved_by TEXT
    ) STRICT
    """,
    """
    CREATE TABLE IF NOT EXISTS broker_ownership (
        account TEXT NOT NULL REFERENCES accounts(id),
        intent TEXT NOT NULL,
        broker_order_id TEXT NOT NULL,
        registered_at TEXT NOT NULL,
        PRIMARY KEY (account, broker_order_id),
        FOREIGN KEY (account, intent) REFERENCES intents(account, id)
    ) STRICT
    """,
)
