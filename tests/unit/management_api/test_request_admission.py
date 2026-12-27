import pytest

from trishul.management_api.errors import Denied
from trishul.management_api.http import _body, parse_head

HOST = "127.0.0.1:18443"
BASE = (
    b"POST /management/v1/session/logout HTTP/1.1\r\n"
    b"Host: 127.0.0.1:18443\r\nOrigin: https://127.0.0.1:18443\r\n"
    b"Content-Type: application/json\r\nContent-Length: 2"
)


@pytest.mark.parametrize(
    ("extra", "code"),
    [
        (b"\r\nHost: 127.0.0.1:18443", "invalid_header"),
        (b"\r\nContent-Length: 2", "invalid_header"),
        (b"\r\nTransfer-Encoding: chunked", "invalid_header"),
        (b"\r\nX-Forwarded-Host: 127.0.0.1:18443", "invalid_header"),
        (b"\r\n continuation", "invalid_header"),
        (b"\r\nX-Header: invalid\nvalue", "invalid_header"),
        (b"\r\nContent-Encoding: gzip", "unsupported_encoding"),
        (b"\r\nExpect: 100-continue", "invalid_expectation"),
        (b"\r\nSec-Fetch-Site: cross-site", "invalid_origin"),
    ],
)
def test_request_boundary_rejects_ambiguous_or_foreign_headers(extra: bytes, code: str) -> None:
    with pytest.raises(Denied, match=code):
        parse_head(BASE + extra, HOST)


@pytest.mark.parametrize(
    ("original", "replacement", "code"),
    [
        (b"Content-Length: 2", b"Content-Length: 40000", "body_limits"),
        (b"Content-Length: 2", b"X-Other: 2", "length_required"),
        (b"application/json", b"text/plain", "unsupported_content_type"),
        (b"https://127.0.0.1:18443", b"null", "invalid_origin"),
        (b"/management/v1/session/logout", b"/management/v1/session/%2flogout", "invalid_target"),
        (
            b"/management/v1/session/logout",
            b"/management/v1/session/logout?secret=synthetic",
            "invalid_query",
        ),
    ],
)
def test_request_boundary_denies_unsupported_values(
    original: bytes,
    replacement: bytes,
    code: str,
) -> None:
    with pytest.raises(Denied, match=code):
        parse_head(BASE.replace(original, replacement), HOST)


@pytest.mark.parametrize(
    "body",
    [
        b'{"x":0,"x":1}',
        b'{"x":NaN}',
        b'{"x":1e999}',
        b'{"x":"\\ud800"}',
        b'{"x":"\xff"}',
    ],
)
def test_json_admission_rejects_ambiguous_and_invalid_values(body: bytes) -> None:
    with pytest.raises(ValueError):
        _body(body)


def test_request_accepts_canonical_management_origin_and_json() -> None:
    method, path, headers, length = parse_head(BASE, HOST)
    assert (method, path, length, headers["host"]) == (
        "POST",
        "/management/v1/session/logout",
        2,
        HOST,
    )
    assert _body(b"{}") == {}
