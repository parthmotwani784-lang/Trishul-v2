"""Loopback-only read-only HTTP viewer using the Python standard library.

Extends the existing GET / and GET /api/v1/snapshot interface with bounded
pagination, filtering and stable ordering for unbounded collections. All
mutations return 405. Binding is loopback-only with Basic auth.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import json
import urllib.parse
from collections.abc import Callable
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from .service import DashboardService, Principal
from .terminal import SCRIPT_HASH, render_dashboard

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200

# Collections paginated when pagination parameters are present.
PAGINATED_COLLECTIONS = ("accounts", "strategies", "research_jobs", "audit", "notifications")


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
        except (ValueError, UnicodeDecodeError, binascii.Error):
            return None
        entry = self._entries.get(username)
        return entry[1] if entry and hmac.compare_digest(token, entry[0]) else None


def _parse_query(path: str) -> dict[str, list[str]]:
    """Parse query string into a dict of parameter name -> list of values."""
    if "?" not in path:
        return {}
    _, qs = path.split("?", 1)
    return urllib.parse.parse_qs(qs, keep_blank_values=True)


def _parse_int_param(
    params: dict[str, list[str]], name: str, default: int, minimum: int, maximum: int
) -> int:
    """Parse an integer query parameter with validation."""
    values = params.get(name)
    if not values:
        return default
    raw = values[0].strip()
    if not raw:
        return default
    try:
        value = int(raw, 10)
    except ValueError:
        raise ValueError(f"invalid {name}: must be an integer") from None
    if value < minimum:
        raise ValueError(f"invalid {name}: must be at least {minimum}")
    if value > maximum:
        raise ValueError(f"invalid {name}: must be at most {maximum}")
    return value


def _parse_enum_param(
    params: dict[str, list[str]], name: str, default: str, allowed: tuple[str, ...]
) -> str:
    """Parse an enumeration query parameter with validation."""
    values = params.get(name)
    if not values:
        return default
    raw = values[0].strip()
    if not raw:
        return default
    if raw not in allowed:
        raise ValueError(f"invalid {name}: must be one of {', '.join(allowed)}")
    return raw


def _paginate(
    items: tuple[Any, ...], page: int, page_size: int, sort_by: str | None = None, sort_order: str = "asc"
) -> dict[str, Any]:
    """Paginate a tuple of items with stable ordering.

    Returns a dict with items, total, page, page_size, has_more.
    Sorting is applied before pagination. Unknown sort_by fields are ignored
    (stable original order preserved).
    """
    total = len(items)
    sequence = list(items)

    # Stable sort: Python's sort is stable, so equal keys preserve input order.
    if sort_by is not None:
        try:
            sequence.sort(key=lambda item: getattr(item, sort_by, ""))
        except Exception:
            # If sorting fails, fall back to input order (stable).
            pass
        if sort_order == "desc":
            sequence.reverse()

    start = (page - 1) * page_size
    end = start + page_size
    page_items = sequence[start:end] if start < total else ()

    return {
        "items": [item.model_dump(mode="json") for item in page_items],
        "total": total,
        "page": page,
        "page_size": page_size,
        "has_more": end < total,
    }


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
                f"default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{SCRIPT_HASH}'; frame-ancestors 'none'",
            )
            if code == 401:
                self.send_header("WWW-Authenticate", 'Basic realm="TRISHUL read-only"')
            self.end_headers()
            self.wfile.write(body)

        def _json_error(self, code: int, message: str) -> None:
            body = json.dumps({"error": message}).encode("utf-8")
            self._send(code, body, "application/json; charset=utf-8")

        def do_GET(self) -> None:
            principal = credentials.authenticate(self.headers.get("Authorization"))
            if principal is None:
                self._json_error(401, "Authentication required")
                return

            path = self.path.split("?", 1)[0]
            params = _parse_query(self.path)

            if path not in {"/", "/api/v1/snapshot"}:
                self._json_error(404, "Not found")
                return

            try:
                snapshot = service.view(
                    principal, at=clock() if clock is not None else datetime.now(UTC)
                )
            except ValueError:
                self._json_error(503, "Snapshot unavailable")
                return
            except OSError:
                self._json_error(503, "Snapshot unavailable")
                return

            # Determine if pagination was requested.
            has_pagination = any(
                p in params for p in ("page", "page_size", "sort_by", "sort_order")
            )

            if path == "/api/v1/snapshot" and not has_pagination:
                # Backward-compatible: return full bounded snapshot.
                body = json.dumps(
                    snapshot.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
                ).encode()
                self._send(200, body, "application/json; charset=utf-8")
                return

            if path == "/api/v1/snapshot" and has_pagination:
                try:
                    page = _parse_int_param(params, "page", 1, 1, 10_000)
                    page_size = _parse_int_param(params, "page_size", DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE)
                    sort_by = _parse_enum_param(
                        params, "sort_by", "",
                        (
                            "",
                            "key",
                            "event_key",
                            "account_key",
                            "status",
                            "created_at",
                            "event_timestamp",
                            "instrument_id",
                        ),
                    )
                    sort_order = _parse_enum_param(params, "sort_order", "asc", ("asc", "desc"))
                except ValueError as exc:
                    self._json_error(400, str(exc))
                    return

                # Build paginated response
                data = snapshot.model_dump(mode="json")

                # Replace unbounded collections with paginated objects.
                for collection in PAGINATED_COLLECTIONS:
                    items = getattr(snapshot, collection, ())
                    if not items:
                        data[collection] = {
                            "items": [],
                            "total": 0,
                            "page": page,
                            "page_size": page_size,
                            "has_more": False,
                        }
                        continue

                    # Determine sort field based on collection
                    effective_sort_by: str | None = sort_by
                    if effective_sort_by == "":
                        effective_sort_by = None

                    data[collection] = _paginate(
                        items, page, page_size, sort_by=effective_sort_by, sort_order=sort_order
                    )

                # Add freshness metadata
                data["freshness"] = {
                    "read_freshness": snapshot.read_freshness,
                    "generated_at": snapshot.generated_at.isoformat(),
                }

                body = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
                self._send(200, body, "application/json; charset=utf-8")
                return

            if path == "/":
                html = render_dashboard(snapshot).encode("utf-8")
                self._send(200, html, "text/html; charset=utf-8")
                return

        def do_POST(self) -> None:
            self._send(405, b"Read-only endpoint", "text/plain; charset=utf-8")

        do_PUT = do_POST
        do_PATCH = do_POST
        do_DELETE = do_POST

    return HTTPServer(("127.0.0.1", port), Handler)
