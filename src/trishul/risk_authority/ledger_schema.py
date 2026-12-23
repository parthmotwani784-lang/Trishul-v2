"""Local SQLite candidate schemas and additive account-management migration."""

APPLICATION_ID = 0x54525632
SCHEMA_VERSION = 1
MANAGED_VERSION = 2
LEGACY_INTEGRATED_VERSION = 3
EXPOSURE_INTEGRATED_VERSION = 4
INTEGRATED_VERSION = 5
GUARDIAN_VERSION = 6
ROLLING_VERSION = 7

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

ROLLING_SCHEMA = (
    """
    CREATE TABLE rolling_fixture_clock (
        id INTEGER PRIMARY KEY CHECK(id=1),
        at TEXT NOT NULL,
        signal_limit INTEGER NOT NULL CHECK(signal_limit BETWEEN 1 AND 10)
    ) STRICT
    """,
    """
    CREATE TABLE rolling_claims (
        account TEXT NOT NULL,
        intent TEXT NOT NULL,
        digest TEXT NOT NULL,
        request BLOB NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('pending','committed','absent','released')),
        PRIMARY KEY(account,intent),
        FOREIGN KEY(account) REFERENCES accounts(id)
    ) STRICT
    """,
    """
    CREATE TABLE rolling_rotation (
        id INTEGER PRIMARY KEY CHECK(id=1),
        roster TEXT NOT NULL,
        next_index INTEGER NOT NULL
    ) STRICT
    """,
    """
    CREATE TABLE rolling_rotation_signals (
        signal_id TEXT PRIMARY KEY,
        signal_digest TEXT NOT NULL,
        roster TEXT NOT NULL,
        start_index INTEGER NOT NULL
    ) STRICT
    """,
)

ROLLING_TRIGGER_SQL = (
    """
    CREATE VIEW rolling_fixture_occupied AS
    SELECT a.id AS account FROM accounts a LEFT JOIN verified_exposure e ON e.account=a.id
    WHERE trim(replace(replace(a.reserved,'.',''),'0',''))<>''
       OR trim(replace(replace(a.committed,'.',''),'0',''))<>''
       OR e.external IS NULL OR trim(replace(replace(e.external,'.',''),'0',''))<>''
       OR e.account IS NULL OR e.state<>'ready'
       OR e.starts>(SELECT at FROM rolling_fixture_clock WHERE id=1)
       OR e.expires<=(SELECT at FROM rolling_fixture_clock WHERE id=1)
    UNION SELECT account FROM reservations WHERE status IN ('reserved','accepted','partial_fill','unknown')
    UNION SELECT account FROM internal_exposure
    UNION SELECT account FROM conflicts
    UNION SELECT account FROM guardian_protective WHERE status NOT IN ('reconciled','expired')
    UNION SELECT account FROM terminal_exposure_reviews
    UNION SELECT account FROM verified_exposure_groups WHERE kind='kind' AND label IN ('position','reservation') AND count>0
    UNION SELECT account FROM rolling_claims WHERE state IN ('pending','committed')
    """,
    """
    CREATE VIEW rolling_fixture_signal_history AS
    SELECT account,request FROM rolling_claims WHERE state<>'absent'
    UNION SELECT account,request FROM reservations
    """,
    """
    CREATE TRIGGER rolling_claim_guard BEFORE INSERT ON rolling_claims BEGIN
        SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM rolling_fixture_clock WHERE id=1)
            THEN RAISE(ABORT,'rolling_clock_missing') END;
        SELECT CASE WHEN EXISTS(SELECT 1 FROM rolling_fixture_occupied WHERE account=NEW.account)
            THEN RAISE(ABORT,'rolling_account_occupied') END;
        SELECT CASE WHEN (SELECT count(*) FROM rolling_fixture_occupied)>=10
            THEN RAISE(ABORT,'rolling_occupancy_cap') END;
        SELECT CASE WHEN NEW.state<>'pending' THEN RAISE(ABORT,'rolling_claim_state') END;
        SELECT CASE WHEN EXISTS(
            SELECT 1 FROM rolling_fixture_signal_history c
            WHERE json_extract(CAST(c.request AS TEXT),'$.signal.signal_id')=json_extract(CAST(NEW.request AS TEXT),'$.signal.signal_id')
            AND json_extract(CAST(c.request AS TEXT),'$.signal')<>json_extract(CAST(NEW.request AS TEXT),'$.signal')
        ) THEN RAISE(ABORT,'rolling_signal_conflict') END;
        SELECT CASE WHEN (SELECT count(DISTINCT account) FROM rolling_fixture_signal_history c
            WHERE json_extract(CAST(c.request AS TEXT),'$.signal.signal_id')=json_extract(CAST(NEW.request AS TEXT),'$.signal.signal_id'))>=(SELECT signal_limit FROM rolling_fixture_clock WHERE id=1)
            THEN RAISE(ABORT,'rolling_signal_limit') END;
    END
    """,
    """
    CREATE TRIGGER rolling_admission_guard BEFORE INSERT ON reservations
        WHEN NOT EXISTS(SELECT 1 FROM rolling_fixture_clock WHERE id=1)
          OR (SELECT count(*) FROM rolling_fixture_occupied)>10
          OR NOT EXISTS (SELECT 1 FROM rolling_claims c WHERE c.account=NEW.account
             AND c.intent=NEW.intent AND c.digest=NEW.request_digest
             AND c.request=NEW.request AND c.state='pending')
        BEGIN SELECT RAISE(ABORT,'rolling_claim_required'); END
    """,
    """
    CREATE TRIGGER rolling_admission_claim AFTER INSERT ON reservations
        BEGIN UPDATE rolling_claims SET state='committed'
             WHERE account=NEW.account AND intent=NEW.intent AND state='pending'; END
    """,
    """
    CREATE TRIGGER rolling_reservation_identity BEFORE UPDATE OF account,intent,request_digest,request ON reservations
        BEGIN SELECT RAISE(ABORT,'rolling_reservation_identity_immutable'); END
    """,
)

ROLLING_TRIGGER_NAMES = (
    "rolling_claim_guard",
    "rolling_admission_guard",
    "rolling_admission_claim",
    "rolling_reservation_identity",
)

ROLLING_TRIGGER_REASONS = (
    "rolling_clock_missing",
    "rolling_account_occupied",
    "rolling_occupancy_cap",
    "rolling_claim_state",
    "rolling_signal_conflict",
    "rolling_signal_limit",
    "rolling_claim_required",
    "rolling_reservation_identity_immutable",
)
