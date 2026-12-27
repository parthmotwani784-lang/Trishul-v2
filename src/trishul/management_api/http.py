"""Bounded HTTP/1.1 admission for an offline loopback TLS listener."""

import json
import re
import ssl
import time
from collections.abc import Callable

from .errors import Denied
from .routes import PageResponse, Request, Response

_HEADER = re.compile(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_PATH = re.compile(r"/[A-Za-z0-9/_-]{0,1023}")
_QUERY = re.compile(r"account_handle=([a-f0-9]{32})&command_kind=([a-z-]{1,64})")
_STATUS = {
    200: "OK",
    201: "Created",
    202: "Accepted",
    204: "No Content",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    409: "Conflict",
    411: "Length Required",
    412: "Precondition Failed",
    413: "Content Too Large",
    415: "Unsupported Media Type",
    417: "Expectation Failed",
    422: "Unprocessable Content",
    428: "Precondition Required",
    429: "Too Many Requests",
    503: "Service Unavailable",
}


def _decode_object(items: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _nonfinite(token: str) -> object:
    raise ValueError("nonfinite JSON number")


def _body(raw: bytes) -> object:
    value: object = json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=_decode_object,
        parse_constant=_nonfinite,
    )
    stack = [(value, 1)]
    nodes = 0
    while stack:
        node, depth = stack.pop()
        nodes += 1
        if nodes > 128 or depth > 8:
            raise Denied(422, "json_limits")
        if isinstance(node, dict):
            for key, child in node.items():
                key.encode("utf-8")
                stack.append((child, depth + 1))
        elif isinstance(node, list):
            stack.extend((child, depth + 1) for child in node)
        elif isinstance(node, str):
            node.encode("utf-8")
        elif isinstance(node, float):
            if not (-float("inf") < node < float("inf")):
                raise ValueError("invalid number")
    if not isinstance(value, dict):
        raise Denied(422, "invalid_input")
    return value


def parse_head(raw: bytes, host: str) -> tuple[str, str, dict[str, str], int]:
    lines = raw.split(b"\r\n")
    if len(raw) > 8192 or len(lines) > 33 or len(lines[0]) > 2048:
        raise Denied(413, "header_limits")
    method, path, version = lines[0].decode("ascii").split(" ")
    if method not in {"GET", "POST"}:
        raise Denied(405, "method_not_allowed")
    clean, separator, query = path.partition("?")
    if version != "HTTP/1.1" or not _PATH.fullmatch(clean) or "//" in clean:
        raise Denied(400, "invalid_target")
    if separator and (
        method != "GET"
        or not clean.startswith("/management/v1/request-receipts/")
        or not _QUERY.fullmatch(query)
    ):
        raise Denied(400, "invalid_query")
    headers: dict[str, str] = {}
    for line in lines[1:]:
        name, sep, value = line.partition(b":")
        if not sep or not _HEADER.fullmatch(name) or len(line) > 2048:
            raise Denied(400, "invalid_header")
        if any(byte < 32 or byte > 126 for byte in value):
            raise Denied(400, "invalid_header")
        key = name.decode("ascii").lower()
        if (
            key in headers
            or key.startswith("x-forwarded-")
            or key
            in {
                "forwarded",
                "transfer-encoding",
                "upgrade",
                "trailer",
            }
        ):
            raise Denied(400, "invalid_header")
        headers[key] = value.decode("ascii").strip(" ")
    if headers.get("host") != host:
        raise Denied(400, "invalid_host")
    origin = headers.get("origin")
    if (origin is not None or method == "POST") and origin != f"https://{host}":
        raise Denied(403, "invalid_origin")
    if headers.get("sec-fetch-site") not in {None, "same-origin", "none"}:
        raise Denied(403, "invalid_origin")
    if "expect" in headers:
        raise Denied(417, "invalid_expectation")
    if "content-encoding" in headers:
        raise Denied(415, "unsupported_encoding")
    length = headers.get("content-length")
    if method == "GET":
        if length not in {None, "0"}:
            raise Denied(400, "unexpected_body")
        return method, path, headers, 0
    if length is None:
        raise Denied(411, "length_required")
    if not re.fullmatch(r"[0-9]{1,6}", length):
        raise Denied(400, "invalid_length")
    size = int(length)
    max_size = 2048 if path.endswith(("/sessions", "/reauthenticate")) else 32768
    if size > max_size:
        raise Denied(413, "body_limits")
    if headers.get("content-type", "").lower() not in {
        "application/json",
        "application/json; charset=utf-8",
    }:
        raise Denied(415, "unsupported_content_type")
    return method, path, headers, size


def _read(sock: ssl.SSLSocket, limit: int, deadline: float) -> bytes:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    sock.settimeout(remaining)
    chunk = sock.recv(limit)
    if not chunk:
        raise EOFError
    return chunk


def _request(sock: ssl.SSLSocket, host: str) -> Request:
    deadline = time.monotonic() + 3
    data = bytearray()
    while (end := data.find(b"\r\n\r\n")) < 0:
        if len(data) >= 8196:
            raise Denied(413, "header_limits")
        data.extend(_read(sock, min(2048, 8196 - len(data)), deadline))
    method, path, headers, length = parse_head(bytes(data[:end]), host)
    body = data[end + 4 :]
    if len(body) > length:
        raise Denied(400, "unexpected_bytes")
    deadline = time.monotonic() + 5
    while len(body) < length:
        body.extend(_read(sock, length - len(body), deadline))
    path, _, query = path.partition("?")
    match = _QUERY.fullmatch(query)
    params = {"account_handle": match[1], "command_kind": match[2]} if match else None
    return Request(method, path, headers, _body(bytes(body)) if length else {}, params)


def _send(sock: ssl.SSLSocket, response: Response | PageResponse) -> None:
    if isinstance(response, PageResponse) and len(response.body) <= 262144:
        headers = [
            "HTTP/1.1 200 OK",
            "Connection: close",
            "Cache-Control: no-store",
            "X-Content-Type-Options: nosniff",
            "Referrer-Policy: no-referrer",
            "Cross-Origin-Resource-Policy: same-origin",
            f"Content-Type: {response.content_type}",
            f"Content-Security-Policy: {response.csp}",
            f"Content-Length: {len(response.body)}",
        ]
        sock.settimeout(2)
        sock.sendall(("\r\n".join(headers) + "\r\n\r\n").encode("ascii") + response.body)
        return
    if isinstance(response, PageResponse):
        response = Response(503, {"code": "response_limit"})
    body = (
        json.dumps(response.body, separators=(",", ":")).encode("utf-8")
        if response.body is not None
        else b""
    )
    if len(body) > 262144:
        response = Response(503, {"code": "response_limit"})
        body = b'{"code":"response_limit"}'
    headers = [
        f"HTTP/1.1 {response.status} {_STATUS[response.status]}",
        "Connection: close",
        "Cache-Control: no-store",
        "Pragma: no-cache",
        "Content-Type: application/json; charset=utf-8",
        "X-Content-Type-Options: nosniff",
        "Referrer-Policy: no-referrer",
        "Cross-Origin-Resource-Policy: same-origin",
        f"Content-Length: {len(body)}",
        *(f"Set-Cookie: {cookie}" for cookie in response.cookies),
    ]
    sock.settimeout(2)
    sock.sendall(("\r\n".join(headers) + "\r\n\r\n").encode("ascii") + body)


def serve_request(
    sock: ssl.SSLSocket, host: str, handle: Callable[[Request], Response | PageResponse]
) -> None:
    response: Response | PageResponse
    try:
        try:
            request = _request(sock, host)
        except Denied as error:
            response = Response(error.status, {"code": error.code})
        except ValueError, RecursionError:
            response = Response(400, {"code": "malformed_request"})
        else:
            try:
                response = handle(request)
            except Exception:
                response = Response(503, {"code": "request_outcome_unknown"})
        _send(sock, response)
    except TimeoutError, EOFError, OSError:
        return
