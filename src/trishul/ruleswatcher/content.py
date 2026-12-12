"""Inert document parsing, fixture-only extraction and evidence verification."""

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from html.parser import HTMLParser
from typing import Literal, Protocol
from urllib.parse import urljoin
from xml.etree import ElementTree

from ..contracts.ruleswatcher import Extraction, FieldClaim, Format
from ..contracts.types import decode_contract
from .transport import FetchIssue, address

MAX_TEXT = 256 * 1024
MAX_LINKS = 64
MAX_EVENTS = 10000
MAX_CLAIMS = 200
MAX_OUTPUT = 64 * 1024
RULE_LINE = re.compile(
    rb"RULE ([a-z][a-z0-9_-]{0,63})\.([a-z][a-z0-9_-]{0,31}) = ([A-Za-z0-9_.:+%-]{1,96})"
)
DECIMAL = re.compile(r"(0|[1-9][0-9]{0,30})(?:\.[0-9]{1,30})?")
FIELDS = {
    ("daily_drawdown", "amount"): "decimal",
    ("overall_drawdown", "amount"): "decimal",
    ("position_risk", "lots"): "decimal",
    ("consistency", "fraction"): "fraction",
    ("automation", "allowed"): "boolean",
    ("copy", "allowed"): "boolean",
    ("hedge", "allowed"): "boolean",
}
FixtureCategory = Literal["official_root", "help_center", "terms", "program", "sitemap"]


@dataclass(frozen=True, slots=True)
class Document:
    text: bytes
    links: tuple[str, ...] = ()


class OfflineFormat(Protocol):
    def parse(self, body: bytes) -> Document: ...


class ExtractionPort(Protocol):
    """An offline fixture receives only the bounded inert document."""

    def extract(self, document: bytes) -> bytes: ...


@dataclass(frozen=True, slots=True)
class Extracted:
    claims: Extraction
    semantic_digest: str


class _HTML(HTMLParser):
    _ignored = {"script", "style", "iframe", "template", "head", "noscript", "svg", "object"}
    _void = {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
    _blocks = {"p", "div", "pre", "li", "section", "tr", "br", "article", "main", "h1", "h2"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hidden: list[str] = []
        self.links: list[str] = []
        self.parts: list[str] = []
        self.size = 0
        self.events = 0

    def _event(self) -> None:
        self.events += 1
        if self.events > MAX_EVENTS:
            raise FetchIssue("markup_event_limit")

    def _text(self, data: str) -> None:
        raw = data.encode("utf-8")
        self.size += len(raw)
        if self.size > MAX_TEXT:
            raise FetchIssue("inert_text_limit")
        self.parts.append(data)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._event()
        data = dict(attrs)
        if self.hidden or tag in self._ignored or "hidden" in data:
            if tag not in self._void:
                self.hidden.append(tag)
                if len(self.hidden) > 64:
                    raise FetchIssue("markup_depth_limit")
            return
        if tag in self._blocks:
            self._text("\n")
        if tag == "a" and len(self.links) < MAX_LINKS:
            link = data.get("href")
            if link and len(link) <= 2048:
                self.links.append(link)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in self._void:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        self._event()
        if self.hidden:
            if self.hidden[-1] == tag:
                self.hidden.pop()
            return
        if tag in self._blocks:
            self._text("\n")

    def handle_data(self, data: str) -> None:
        self._event()
        if not self.hidden:
            self._text(data)


def _sitemap(body: bytes) -> Document:
    if len(body) > MAX_TEXT or b"<!" in body or b"\x00" in body or not body.isascii():
        raise FetchIssue("sitemap_markup_denied")
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError as error:
        raise FetchIssue("invalid_sitemap") from error
    tags = {"urlset": "url", "sitemapindex": "sitemap"}
    namespace = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    child_tag = tags.get(root.tag.removeprefix(namespace))
    if child_tag is None:
        raise FetchIssue("invalid_sitemap")
    links = []
    for item in root:
        if item.tag not in {child_tag, namespace + child_tag}:
            continue
        for node in item:
            if node.tag in {"loc", namespace + "loc"} and node.text and len(node.text) <= 2048:
                links.append(node.text.strip())
                if len(links) >= MAX_LINKS:
                    return Document(b"", tuple(links))
    return Document(b"", tuple(links))


def inert_document(body: bytes, format_: Format, adapter: OfflineFormat | None = None) -> Document:
    if format_ in {"pdf", "dynamic"}:
        if adapter is None:
            raise FetchIssue("format_adapter_unavailable")
        document = adapter.parse(body)
        if len(document.text) > MAX_TEXT or len(document.links) > MAX_LINKS:
            raise FetchIssue("fixture_adapter_limit")
        return document
    if format_ == "sitemap":
        return _sitemap(body)
    if format_ == "text":
        if len(body) > MAX_TEXT:
            raise FetchIssue("inert_text_limit")
        body.decode("utf-8", errors="strict")
        return Document(body)
    parser = _HTML()
    parser.feed(body.decode("utf-8", errors="strict"))
    parser.close()
    if parser.hidden:
        raise FetchIssue("unclosed_inert_markup")
    return Document("".join(parser.parts).encode("utf-8"), tuple(parser.links))


def discovery_links(
    document: Document,
    base: str,
    hosts: frozenset[str],
) -> tuple[tuple[str, FixtureCategory], ...]:
    proposals: dict[str, FixtureCategory] = {}
    for link in document.links:
        if link.startswith(("//", "#")) or any(
            p in {".", ".."} for p in link.partition("?")[0].split("/")
        ):
            continue
        try:
            target = address(urljoin(base, link))
        except FetchIssue, ValueError:
            continue
        if target.host not in hosts:
            continue
        path = target.path.lower()
        category: FixtureCategory
        if path == "/":
            category = "official_root"
        elif path.endswith(".xml"):
            category = "sitemap"
        elif "terms" in path or "agreement" in path:
            category = "terms"
        elif "program" in path or "challenge" in path:
            category = "program"
        elif "help" in path or "support" in path:
            category = "help_center"
        else:
            category = "program"
        proposals[target.url] = category
    return tuple(sorted(proposals.items()))


def _normalized(kind: str, value: str) -> str:
    if kind == "boolean":
        if value in {"true", "false"}:
            return value
    elif DECIMAL.fullmatch(value):
        if kind != "fraction" or Decimal(value) <= 1:
            return value.rstrip("0").rstrip(".") if "." in value else value
    raise FetchIssue("unsupported_field_value")


def checked_extraction(document: Document, *, model: ExtractionPort | None = None) -> Extracted:
    if len(document.text) > MAX_TEXT:
        raise FetchIssue("inert_text_limit")
    raw = document.text
    claims: dict[tuple[str, str], FieldClaim] = {}
    semantic: dict[tuple[str, str], str] = {}
    cursor = 0
    for line in raw.splitlines(keepends=True):
        entry = line.strip()
        if entry.startswith(b"RULE "):
            match = RULE_LINE.fullmatch(entry)
            if match is None:
                raise FetchIssue("invalid_rule_line")
            rule, field, value = (token.decode("ascii") for token in match.groups())
            key = (rule, field)
            expected = FIELDS.get(key)
            if expected is None:
                raise FetchIssue("unsupported_rule_field")
            normalized = _normalized(expected, value)
            if key in semantic and semantic[key] != normalized:
                raise FetchIssue("conflicting_rule_field")
            position = cursor + len(line) - len(line.lstrip())
            if key not in claims:
                claims[key] = FieldClaim(
                    schema_version=1,
                    rule_type=rule,
                    field=field,
                    value=value,
                    start=position,
                    end=position + len(entry),
                )
                semantic[key] = normalized
        cursor += len(line)
    if not claims:
        raise FetchIssue("no_verified_fields")
    if len(claims) > MAX_CLAIMS:
        raise FetchIssue("claim_limit")
    digest = sha256(raw).hexdigest()
    ordered = tuple(claims[key] for key in sorted(claims))
    if model is not None:
        output = model.extract(raw)
        if len(output) > MAX_OUTPUT:
            raise FetchIssue("extraction_output_limit")
        try:
            candidate = decode_contract(Extraction, output)
        except ValueError as error:
            raise FetchIssue("malformed_extraction") from error
        proposed = tuple(sorted(candidate.claims, key=lambda c: (c.rule_type, c.field)))
        if candidate.document_digest != digest or proposed != ordered:
            raise FetchIssue("unsubstantiated_extraction")
    normalized_payload = [[*key, value] for key, value in sorted(semantic.items())]
    normalized_digest = sha256(
        json.dumps(normalized_payload, separators=(",", ":")).encode("ascii")
    )
    return Extracted(
        Extraction(schema_version=1, document_digest=digest, claims=ordered),
        normalized_digest.hexdigest(),
    )
