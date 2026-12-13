"""Deny-by-default transport policy exercised through synthetic DNS and TLS ports."""

import ipaddress
import re
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urljoin, urlsplit

from ..contracts.ruleswatcher import Destination, Format, Source
from ..ports.clock import Clock

MAX_COMPRESSED = 2 * 1024 * 1024
MAX_DECODED = 8 * 1024 * 1024
MAX_REDIRECTS = 2
CONNECT_NS = 5_000_000_000
TOTAL_NS = 20_000_000_000
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
HOST = re.compile(rf"(?:{LABEL}\.)+[a-z][a-z0-9-]{{1,62}}")
PATH = re.compile(r"/[A-Za-z0-9._~/-]*")
QUERY = re.compile(r"[A-Za-z0-9_.~-]+=[A-Za-z0-9_.~-]*")
NAT64_RANGES = tuple(ipaddress.IPv6Network(cidr) for cidr in ("64:ff9b::/96", "64:ff9b:1::/48"))
MIME: dict[Format, frozenset[str]] = {
    "html": frozenset({"text/html", "application/xhtml+xml"}),
    "text": frozenset({"text/plain"}),
    "sitemap": frozenset({"application/xml", "text/xml"}),
    "pdf": frozenset({"application/pdf"}),
    "dynamic": frozenset({"text/html"}),
}


class FetchIssue(ValueError):
    def __init__(
        self, code: str, *, retry: bool = False, delay: int = 0, status: int | None = None
    ):
        super().__init__(code)
        self.code = code
        self.retry = retry
        self.delay = delay
        self.status = status


@dataclass(frozen=True, slots=True)
class Address:
    url: str
    host: str
    path: str
    query: str


def address(raw: str) -> Address:
    if (
        not raw.isascii()
        or len(raw) > 2048
        or any(ord(char) <= 32 or char in "\\%#" for char in raw)
    ):
        raise FetchIssue("invalid_url")
    try:
        parsed = urlsplit(raw)
    except ValueError as error:
        raise FetchIssue("invalid_url") from error
    netloc = parsed.netloc.lower()
    host = netloc.removesuffix(":443")
    path = parsed.path or "/"
    query = parsed.query
    if (
        parsed.scheme.lower() != "https"
        or HOST.fullmatch(host) is None
        or len(host) > 253
        or PATH.fullmatch(path) is None
        or len(path) > 1536
        or "//" in path
        or any(segment in {".", ".."} for segment in path.split("/"))
    ):
        raise FetchIssue("invalid_url")
    if query:
        parts = query.split("&")
        if any(QUERY.fullmatch(part) is None for part in parts):
            raise FetchIssue("invalid_query")
        keys = [part.partition("=")[0] for part in parts]
        if len(keys) != len(set(keys)):
            raise FetchIssue("duplicate_query")
        # Retain query order because it can be meaningful to the publisher.
    return Address(f"https://{host}{path}" + (f"?{query}" if query else ""), host, path, query)


def permit_url(raw: str, policies: tuple[Destination, ...]) -> Address:
    target = address(raw)
    keys = {part.partition("=")[0] for part in target.query.split("&")} if target.query else set()
    for policy in policies:
        below = policy.allow_descendants and target.path.startswith(policy.path.rstrip("/") + "/")
        if (
            target.host == policy.host
            and (target.path == policy.path or below)
            and keys <= set(policy.query_keys)
        ):
            return target
    raise FetchIssue("destination_denied")


def validate_destination(policy: Destination) -> None:
    target = address(f"https://{policy.host}{policy.path}")
    if target.host != policy.host or target.path != policy.path or target.query:
        raise FetchIssue("noncanonical_destination")
    if len(set(policy.query_keys)) != len(policy.query_keys):
        raise FetchIssue("duplicate_destination_query")


def public_addresses(answers: tuple[str, ...]) -> tuple[str, ...]:
    if not 1 <= len(answers) <= 16:
        raise FetchIssue("dns_answers_invalid")
    pinned = set()
    for answer in answers:
        try:
            ip = ipaddress.ip_address(answer)
        except ValueError as error:
            raise FetchIssue("dns_answer_invalid") from error
        if (
            not ip.is_global
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_private
            or "%" in answer
            or (
                isinstance(ip, ipaddress.IPv6Address)
                and (
                    ip.ipv4_mapped is not None
                    or ip.sixtofour is not None
                    or ip.teredo is not None
                    or any(ip in network for network in NAT64_RANGES)
                )
            )
        ):
            raise FetchIssue("dns_address_denied")
        pinned.add(str(ip))
    return tuple(sorted(pinned))


@dataclass(frozen=True, slots=True)
class Validator:
    etag: str | None = None
    modified: str | None = None


@dataclass(frozen=True, slots=True)
class Request:
    target: Address
    pinned_ip: str
    headers: tuple[tuple[str, str], ...]
    connect_deadline_ns: int
    deadline_ns: int
    use_proxy: bool = False
    redirect_automatically: bool = False


@dataclass(frozen=True, slots=True)
class Response:
    status: int
    headers: tuple[tuple[str, str], ...]
    chunks: Iterable[bytes]
    peer_ip: str
    certified_host: str
    tls_verified: bool
    connected_ns: int


class OfflineResolver(Protocol):
    def lookup(self, hostname: str, deadline_ns: int) -> tuple[str, ...]: ...


class OfflineHTTP(Protocol):
    def request(self, request: Request) -> Response: ...


@dataclass(frozen=True, slots=True)
class Retrieved:
    status: int
    url: str
    content: bytes | None
    validator: Validator
    chain: tuple[str, ...]
    sent: Validator = Validator()


def _headers(response: Response) -> dict[str, str]:
    if len(response.headers) > 40:
        raise FetchIssue("too_many_headers")
    result = {}
    for key, value in response.headers:
        name = key.lower()
        if (
            not re.fullmatch(r"[a-z0-9-]{1,64}", name)
            or name in result
            or len(value) > 2048
            or not value.isascii()
            or any(ord(c) < 32 or ord(c) >= 127 for c in value)
        ):
            raise FetchIssue("invalid_headers")
        result[name] = value.strip()
    return result


def _body(
    response: Response,
    headers: dict[str, str],
    tick: Callable[[], int],
    deadline: int,
) -> bytes:
    coding = headers.get("content-encoding", "identity").lower()
    if coding not in {"identity", "gzip"}:
        raise FetchIssue("unsupported_encoding")
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS) if coding == "gzip" else None
    declared = headers.get("content-length")
    if declared is not None and (
        not declared.isdigit() or len(declared) > 10 or int(declared) > MAX_COMPRESSED
    ):
        raise FetchIssue("compressed_limit")
    result = bytearray()
    received = 0
    for index, chunk in enumerate(response.chunks, 1):
        if tick() >= deadline:
            raise FetchIssue("deadline", retry=True)
        if index > 8192 or not isinstance(chunk, bytes):
            raise FetchIssue("invalid_body_chunks")
        received += len(chunk)
        if received > MAX_COMPRESSED:
            raise FetchIssue("compressed_limit")
        if decoder is None:
            result.extend(chunk)
        else:
            try:
                result.extend(decoder.decompress(chunk, MAX_DECODED - len(result) + 1))
            except zlib.error as error:
                raise FetchIssue("invalid_gzip") from error
            if decoder.unconsumed_tail or decoder.unused_data:
                raise FetchIssue("invalid_or_oversized_gzip")
        if len(result) > MAX_DECODED:
            raise FetchIssue("decoded_limit")
    if declared is not None and received != int(declared):
        raise FetchIssue("content_length_mismatch")
    if decoder is not None and not decoder.eof:
        raise FetchIssue("incomplete_gzip")
    return bytes(result)


def _redirect(base: str, target: str) -> str:
    if (
        not target
        or target.startswith("//")
        or any(part in {".", ".."} for part in target.partition("?")[0].split("/"))
    ):
        raise FetchIssue("invalid_redirect")
    return urljoin(base, target)


class ControlledTransport:
    def __init__(self, resolver: OfflineResolver, http: OfflineHTTP, clock: Clock):
        self._resolver = resolver
        self._http = http
        self._clock = clock

    def retrieve(
        self,
        source: Source,
        url: str,
        *,
        format_: Format,
        grant: Callable[[str, int], None],
        validator: Validator = Validator(),
        validator_url: str | None = None,
        job_deadline: int | None = None,
        gate: Callable[[Address, int], None] | None = None,
    ) -> Retrieved:
        if source.rights == "blocked" or not source.enabled:
            raise FetchIssue("source_disabled")
        deadline = self._clock.monotonic_ns() + TOTAL_NS
        if job_deadline is not None:
            deadline = min(deadline, job_deadline)
        chain: list[str] = []
        for hop in range(MAX_REDIRECTS + 1):
            target = permit_url(url, source.destinations)
            if target.url in chain:
                raise FetchIssue("redirect_cycle")
            if self._clock.monotonic_ns() >= deadline:
                raise FetchIssue("deadline", retry=True)
            if gate is None:
                grant(target.host, deadline)
            else:
                gate(target, deadline)
            started = self._clock.monotonic_ns()
            connect_deadline = min(deadline, started + CONNECT_NS)
            if started >= deadline:
                raise FetchIssue("deadline", retry=True)
            pinned = public_addresses(self._resolver.lookup(target.host, connect_deadline))[0]
            if self._clock.monotonic_ns() >= connect_deadline:
                raise FetchIssue("connect_deadline", retry=True)
            conditional = target.url == validator_url and (validator.etag or validator.modified)
            headers = [("accept-encoding", "gzip"), ("user-agent", "TrishulOfflineFixture/1")]
            if conditional:
                if validator.etag:
                    headers.append(("if-none-match", validator.etag))
                if validator.modified:
                    headers.append(("if-modified-since", validator.modified))
            reply = self._http.request(
                Request(target, pinned, tuple(headers), connect_deadline, deadline)
            )
            if (
                not reply.tls_verified
                or reply.certified_host != target.host
                or reply.peer_ip != pinned
            ):
                raise FetchIssue("tls_binding_invalid")
            if not started <= reply.connected_ns < connect_deadline:
                raise FetchIssue("connect_deadline", retry=True)
            if self._clock.monotonic_ns() >= deadline:
                raise FetchIssue("deadline", retry=True)
            chain.append(target.url)
            fields = _headers(reply)
            if reply.status in {301, 302, 303, 307, 308}:
                if hop == MAX_REDIRECTS:
                    raise FetchIssue("redirect_limit")
                url = _redirect(target.url, fields.get("location", ""))
                continue
            response_validator = Validator(fields.get("etag"), fields.get("last-modified"))
            if reply.status == 304:
                if not conditional:
                    raise FetchIssue("unbound_not_modified")
                if (
                    response_validator.etag is not None
                    and response_validator.etag != validator.etag
                ) or (
                    response_validator.modified is not None
                    and response_validator.modified != validator.modified
                ):
                    raise FetchIssue("changed_304_validators", status=304)
                return Retrieved(304, target.url, None, response_validator, tuple(chain), validator)
            if reply.status in {408, 429, 500, 502, 503, 504}:
                wait = fields.get("retry-after")
                if wait is not None and (not wait.isdigit() or len(wait) > 9):
                    # Ambiguous provider delay is terminal for this slot.
                    raise FetchIssue("retry_after_unresolved", status=reply.status)
                raise FetchIssue(
                    "transient_response",
                    retry=True,
                    delay=int(wait or 0),
                    status=reply.status,
                )
            if reply.status in {404, 410}:
                raise FetchIssue("source_missing", status=reply.status)
            if reply.status != 200:
                raise FetchIssue("access_denied", status=reply.status)
            media = fields.get("content-type", "").split(";", 1)[0].strip().lower()
            if media not in MIME[format_]:
                raise FetchIssue("unexpected_media", status=reply.status)
            body = _body(reply, fields, self._clock.monotonic_ns, deadline)
            if self._clock.monotonic_ns() >= deadline:
                raise FetchIssue("deadline", retry=True)
            if not body:
                raise FetchIssue("empty_body", status=reply.status)
            return Retrieved(200, target.url, body, response_validator, tuple(chain))
        raise FetchIssue("redirect_limit")
