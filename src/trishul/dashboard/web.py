"""Loopback-only read-only HTTP viewer using the Python standard library."""

from __future__ import annotations

import base64
import binascii
import hmac
import json
from collections.abc import Callable
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

from .service import DashboardService, Principal
from .terminal import SCRIPT_HASH, render_dashboard


class CredentialStore:
    """In-memory scoped credentials supplied outside source control."""

    def __init__(self, entries: dict[str, tuple[str, Principal]]):
        if not entries or any(
            not username or len(token) < 16 or principal.name != username
            for username, (token, principal) in entries.items()
        ):
            raise ValueError("external scoped dashboard credentials required")
        self._entries = dict(entries)

    def authenticate(self, header: str | None) -> Principal | None:
        if not header or not header.startswith("Basic "):
            return None
        try:
            raw = base64.b64decode(header[6:], validate=True).decode("utf-8")
            username, token = raw.split(":", 1)
        except ValueError, UnicodeDecodeError, binascii.Error:
            return None
        entry = self._entries.get(username)
        return entry[1] if entry and hmac.compare_digest(token, entry[0]) else None


def make_server(
    service: DashboardService,
    credentials: CredentialStore,
    *,
    port: int = 0,
    clock: Callable[[], datetime] | None = None,
) -> HTTPServer:
    """Bind only to loopback. No mutation route or trading-system dependency."""
    if not 0 <= port <= 65535:
        raise ValueError("invalid local dashboard port")

    class Handler(BaseHTTPRequestHandler):
        timeout = 2.0

        def log_message(self, format: str, *args: object) -> None:
            return  # Never log authorization headers, aliases or query strings.

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                f"default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; script-src 'sha256-{SCRIPT_HASH}'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            )
            if code == 401:
                self.send_header("WWW-Authenticate", 'Basic realm="TRISHUL read-only"')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            principal = credentials.authenticate(self.headers.get("Authorization"))
            if principal is None:
                self._send(401, b"Authentication required", "text/plain; charset=utf-8")
                return
            if self.path not in {"/", "/api/v1/snapshot"}:
                self._send(404, b"Not found", "text/plain; charset=utf-8")
                return
            try:
                snapshot = service.view(
                    principal, at=clock() if clock is not None else datetime.now(UTC)
                )
            except ValueError, OSError:
                self._send(503, b"Snapshot unavailable", "text/plain; charset=utf-8")
                return
            if self.path == "/api/v1/snapshot":
                body = json.dumps(
                    snapshot.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
                ).encode()
                self._send(200, body, "application/json; charset=utf-8")
            else:
                self._send(200, render_dashboard(snapshot).encode(), "text/html; charset=utf-8")

        def do_POST(self) -> None:
            self._send(405, b"Read-only endpoint", "text/plain; charset=utf-8")

        do_PUT = do_POST
        do_PATCH = do_POST
        do_DELETE = do_POST

    return HTTPServer(("127.0.0.1", port), Handler)
