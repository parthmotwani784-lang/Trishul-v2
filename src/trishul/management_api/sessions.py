"""Independent authentication and revocable in-memory sessions."""

import hashlib
import hmac
import re
import secrets
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from threading import RLock

from .errors import Denied
from .principals import Principal

_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
SESSION_COOKIE = "__Host-trishul_dm3"
PREAUTH_COOKIE = "__Host-trishul_dm3_bootstrap"


def _token() -> str:
    return secrets.token_urlsafe(32)


@dataclass(frozen=True, slots=True)
class LoginRecord:
    principal: Principal
    verifier: bytes = field(repr=False)


@dataclass(slots=True)
class Session:
    principal: Principal
    csrf: str = field(repr=False)
    issued: float
    touched: float
    recent: float
    login_name: str = field(repr=False)
    login_verifier: bytes = field(repr=False)


class Sessions:
    def __init__(
        self,
        records: Mapping[str, LoginRecord],
        clock: Callable[[], float] = time.monotonic,
        login_check: Callable[[str, bool], None] | None = None,
    ) -> None:
        self._records = records
        self._clock = clock
        self._login_check = login_check
        self._active: dict[str, Session] = {}
        self._challenges: dict[str, tuple[str, float]] = {}
        self._bootstrap: deque[float] = deque()
        self._failures: deque[tuple[str, float]] = deque()
        self._lock = RLock()

    def current_principal(self, identifier: str) -> Principal | None:
        """Resolve the current configured identity for an independent authority check."""
        with self._lock:
            matches = {
                record.principal
                for record in self._records.values()
                if record.principal.identifier == identifier
            }
            return next(iter(matches)) if len(matches) == 1 else None

    def bootstrap(self) -> tuple[str, str]:
        with self._lock:
            now = self._clock()
            self._challenges = {k: v for k, v in self._challenges.items() if now < v[1]}
            while self._bootstrap and now - self._bootstrap[0] >= 60:
                self._bootstrap.popleft()
            if len(self._bootstrap) >= 10 or len(self._challenges) >= 32:
                raise Denied(429, "bootstrap_limit")
            self._bootstrap.append(now)
            key, csrf = _token(), _token()
            self._challenges[key] = (csrf, now + 60)
            return key, csrf

    @staticmethod
    def _csrf(expected: str, actual: str) -> None:
        if not _TOKEN.fullmatch(actual) or not hmac.compare_digest(expected, actual):
            raise Denied(403, "csrf_rejected")

    def _verify(self, name: str, secret: str) -> LoginRecord:
        now = self._clock()
        record = self._records.get(name)
        bucket = name if record else ""
        while self._failures and now - self._failures[0][1] >= 300:
            self._failures.popleft()
        if (
            sum(now - stamp < 60 for _, stamp in self._failures) >= 20
            or sum(key == bucket for key, _ in self._failures) >= 5
        ):
            raise Denied(429, "authentication_limit")
        digest = hashlib.sha256(secret.encode("utf-8")).digest()
        valid = hmac.compare_digest(record.verifier if record else bytes(32), digest)
        valid = valid and record is not None and _TOKEN.fullmatch(secret) is not None
        if self._login_check is not None:
            self._login_check(bucket, valid)
        if not valid or record is None:
            self._failures.append((bucket, now))
            raise Denied(401, "authentication_required")
        return record

    def login(self, challenge: str, csrf: str, name: str, secret: str) -> tuple[str, Session]:
        with self._lock:
            pending = self._challenges.get(challenge)
            if pending is None or self._clock() >= pending[1]:
                raise Denied(403, "csrf_rejected")
            self._csrf(pending[0], csrf)
            del self._challenges[challenge]
            return self._issue(name, self._verify(name, secret))

    def _issue(self, name: str, record: LoginRecord) -> tuple[str, Session]:
        principal = record.principal
        now = self._clock()
        for key in tuple(self._active):
            try:
                self.require(key, touch=False)
            except Denied:
                pass
        if (
            len(self._active) >= 32
            or sum(s.principal.identifier == principal.identifier for s in self._active.values())
            >= 2
        ):
            raise Denied(429, "session_limit")
        key = _token()
        session = Session(principal, _token(), now, now, now, name, record.verifier)
        self._active[key] = session
        return key, session

    def require(
        self,
        key: str,
        *,
        csrf: str | None = None,
        recent: bool = False,
        touch: bool = True,
    ) -> Session:
        with self._lock:
            session = self._active.get(key)
            record = self._records.get(session.login_name) if session else None
            now = self._clock()
            if session is None or not (
                session.issued <= session.touched <= now
                and now - session.touched < 600
                and now - session.issued < 1800
                and record is not None
                and record.principal == session.principal
                and hmac.compare_digest(record.verifier, session.login_verifier)
            ):
                self._active.pop(key, None)
                raise Denied(401, "authentication_required")
            if csrf is not None:
                self._csrf(session.csrf, csrf)
            if recent and now - session.recent >= 120:
                raise Denied(403, "reauthentication_required")
            if touch:
                session.touched = now
            return session

    def reauthenticate(self, key: str, csrf: str, secret: str) -> tuple[str, Session]:
        with self._lock:
            session = self.require(key, csrf=csrf)
            name = session.login_name
            record = self._verify(name, secret)
            del self._active[key]
            return self._issue(name, record)

    def revoke(self, key: str, csrf: str, *, all_sessions: bool = False) -> None:
        with self._lock:
            session = self.require(key, csrf=csrf, recent=all_sessions)
            if all_sessions and not session.principal.permits(
                account="",
                module="",
                purpose="",
                scope="session:self_revoke",
            ):
                raise Denied(403, "scope_required")
            for token, active in tuple(self._active.items()):
                if token == key or (
                    all_sessions and active.principal.identifier == session.principal.identifier
                ):
                    del self._active[token]
