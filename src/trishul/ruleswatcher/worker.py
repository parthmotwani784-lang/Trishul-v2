"""Explicitly invoked offline watcher worker. No background loop or live adapters."""

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256

from ..contracts.rule_evidence import record_digest
from ..contracts.ruleswatcher import (
    AffectedBinding,
    CaptureRecord,
    CaptureResult,
    ChangeSet,
    DiscoveryProposal,
    Format,
    Impact,
    Source,
    UnsupportedFinding,
)
from ..ports.clock import Clock
from .content import (
    ExtractionPort,
    FixtureCategory,
    OfflineFormat,
    checked_extraction,
    discovery_links,
    inert_document,
)
from .store import Checkpoint, Completed, Lease, WatchStore
from .transport import (
    TOTAL_NS,
    Address,
    ControlledTransport,
    FetchIssue,
    Retrieved,
    Validator,
    permit_url,
)

DISCOVERY_MAX_NODES = 8
DISCOVERY_DEPTH = 2
EMPTY_VALIDATOR = Validator()


@dataclass(frozen=True, slots=True)
class OfflineAdapters:
    pdf: OfflineFormat | None = None
    dynamic: OfflineFormat | None = None
    extractor: ExtractionPort | None = None
    fixture_tokens: int = 0
    fixture_currency_microunits: int = 0


class OfflineWatcher:
    def __init__(
        self,
        store: WatchStore,
        transport: ControlledTransport,
        clock: Clock,
        *,
        wait_fixture: Callable[[float], None],
        adapters: OfflineAdapters = OfflineAdapters(),
        affected: tuple[AffectedBinding, ...] = (),
    ):
        if len(affected) > 200 or len({x.account_scope for x in affected}) != len(affected):
            raise ValueError("Duplicate or excessive synthetic account bindings")
        self._store = store
        self._transport = transport
        self._clock = clock
        self._wait = wait_fixture
        self._adapters = adapters
        self._affected = tuple(sorted(affected, key=lambda x: x.account_scope))

    def _grant(self, lease: Lease, run: int, destination: Address, deadline: int) -> None:
        outcome = self._store.request_permit(
            lease, destination.host, run=run, target_url=destination.url
        )
        if outcome.result == "wait" and (
            self._clock.monotonic_ns() + int(outcome.wait_seconds * 1_000_000_000) < deadline
        ):
            self._wait(outcome.wait_seconds)
            outcome = self._store.request_permit(
                lease, destination.host, run=run, target_url=destination.url
            )
        if outcome.result == "budget":
            raise FetchIssue("attempt_budget_exhausted")
        if outcome.result == "wait":
            raise FetchIssue("host_busy", retry=True)
        if outcome.result != "granted":
            raise FetchIssue("lease_or_host_denied")

    def _get(
        self,
        source: Source,
        lease: Lease,
        run: int,
        url: str,
        format_: Format,
        *,
        validator: Validator = EMPTY_VALIDATOR,
        validator_url: str | None = None,
        deadline: int | None = None,
    ) -> Retrieved:
        reply = self._transport.retrieve(
            source,
            url,
            format_=format_,
            grant=lambda host, end: None,
            gate=lambda target, end: self._grant(lease, run, target, end),
            job_deadline=deadline,
            validator=validator,
            validator_url=validator_url,
        )
        self._store.note_response(lease, run, reply, format_)
        return reply

    def run_once(self, owner: str) -> str | None:
        lease = self._store.claim(owner)
        if lease is None:
            return None
        return self.run_lease(lease)

    def run_lease(self, lease: Lease) -> str:
        source = self._store.source(lease)
        if source is None:
            raise ValueError("Watcher lease lost")
        run, previous = self._store.begin_run(lease)
        try:
            if lease.task == "discover":
                completed = self._discover(source, lease, previous, run)
            else:
                completed = self._capture(source, lease, previous, run)
        except FetchIssue as error:
            completed = self._issue(source, lease, previous, error)
        except UnicodeError, TimeoutError:
            completed = self._issue(source, lease, previous, FetchIssue("invalid_or_timed_out_io"))
        return self._store.finish(lease, completed, run)

    def _record(
        self,
        source: Source,
        lease: Lease,
        previous: Checkpoint,
        result: CaptureResult,
        reason: str,
        *,
        reply: Retrieved | None = None,
        raw: str | None = None,
        semantic: str | None = None,
        retained: bool = False,
        status: int | None = None,
    ) -> CaptureRecord:
        return CaptureRecord(
            schema_version=1,
            kind="watch_capture",
            source_digest=lease.source,
            slot_key=lease.key,
            observed_at=self._clock.now_utc(),
            result=result,
            status_code=reply.status if reply else status,
            final_url=reply.url if reply else None,
            format=source.format,
            raw_sha256=raw,
            semantic_sha256=semantic,
            previous_capture=previous.evidence_capture,
            retained=retained,
            reason=reason,
        )

    def _capture(self, source: Source, lease: Lease, prior: Checkpoint, run: int) -> Completed:
        # Audits request the complete representation, independently of freshness validators.
        conditional = prior.validator if lease.task == "refresh" else Validator()
        reply = self._get(
            source,
            lease,
            run,
            source.url,
            source.format,
            validator=conditional,
            validator_url=prior.url,
        )
        if reply.status == 304:
            if prior.evidence_capture is None:
                raise FetchIssue("missing_validated_representation")
            return Completed(
                self._record(
                    source,
                    lease,
                    prior,
                    "not_modified",
                    "bound_validator",
                    reply=reply,
                    semantic=prior.semantic,
                ),
                route=reply.chain,
            )
        if source.rights == "metadata_only":
            raise FetchIssue("content_retention_unapproved", status=reply.status)
        assert reply.content is not None
        raw = sha256(reply.content).hexdigest()
        if raw == prior.raw_sha256 and prior.semantic is not None:
            capture = self._record(
                source,
                lease,
                prior,
                "unchanged",
                "identical_wire_bytes",
                reply=reply,
                raw=raw,
                semantic=prior.semantic,
            )
            return Completed(capture, validator=reply.validator, route=reply.chain)
        adapter = (
            self._adapters.pdf
            if source.format == "pdf"
            else self._adapters.dynamic
            if source.format == "dynamic"
            else None
        )
        document = inert_document(reply.content, source.format, adapter)
        if source.format in {"pdf", "dynamic"} and not self._store.format_supported(
            source.format,
            reply.content,
            document.text,
        ):
            raise FetchIssue("format_adapter_unavailable")
        if not self._store.extraction_permit(
            lease,
            tokens=self._adapters.fixture_tokens,
            money=self._adapters.fixture_currency_microunits,
        ):
            raise FetchIssue("extraction_budget_exhausted", status=reply.status)
        extracted = checked_extraction(document, model=self._adapters.extractor)
        result: CaptureResult = (
            "noise" if extracted.semantic_digest == prior.semantic else "changed"
        )
        capture = self._record(
            source,
            lease,
            prior,
            result,
            "canonical_semantics",
            reply=reply,
            raw=raw,
            semantic=extracted.semantic_digest,
            retained=True,
        )
        change = None
        if result == "changed":
            impacts = tuple(
                Impact(
                    schema_version=1,
                    account_scope=b.account_scope,
                    mode=b.mode,
                    retain_manual_limits=True,
                    hold_recommended=b.mode != "manual",
                )
                for b in self._store.affected_bindings(source, self._affected)
                if b.policy_scope == source.scope.policy_scope
            )
            change = ChangeSet(
                schema_version=1,
                source_digest=lease.source,
                capture_digest=record_digest(capture),
                previous_capture=prior.evidence_capture,
                semantic_digest=extracted.semantic_digest,
                extracted=extracted.claims,
                impact=impacts,
                hold_recommended=True,
                authorizes_new_risk=False,
            )
        return Completed(
            capture,
            body=reply.content,
            document=document.text,
            extracted=extracted,
            change=change,
            validator=reply.validator,
            route=reply.chain,
        )

    def _discover(self, source: Source, lease: Lease, prior: Checkpoint, run: int) -> Completed:
        if source.rights != "synthetic_bytes":
            raise FetchIssue("discovery_retention_unapproved")
        hosts = frozenset(policy.host for policy in source.destinations)
        queue: list[tuple[str, Format, int]] = [(source.url, source.format, 0)]
        deadline = self._clock.monotonic_ns() + TOTAL_NS
        visited: set[str] = set()
        discovered: dict[str, FixtureCategory] = {}
        route: list[str] = []
        reply = None
        while queue and len(visited) < DISCOVERY_MAX_NODES:
            url, media, level = queue.pop(0)
            if url in visited:
                continue
            visited.add(url)
            reply = self._get(source, lease, run, url, media, deadline=deadline)
            assert reply.content is not None
            route.extend(reply.chain)
            document = inert_document(reply.content, media)
            for link, category in discovery_links(document, reply.url, hosts):
                if link not in discovered and len(discovered) < 64 and link != source.url:
                    discovered[link] = category
                if level < DISCOVERY_DEPTH and len(queue) < DISCOVERY_MAX_NODES:
                    try:
                        allowed = permit_url(link, source.destinations)
                    except FetchIssue:
                        continue
                    if allowed.url not in visited:
                        queue.append(
                            (allowed.url, "sitemap" if category == "sitemap" else "html", level + 1)
                        )
        if self._clock.monotonic_ns() >= deadline:
            raise FetchIssue("discovery_deadline", retry=True)
        capture = self._record(
            source, lease, prior, "discovered", "bounded_fixture_discovery", reply=reply
        )
        digest = record_digest(capture)
        proposals = tuple(
            DiscoveryProposal(
                schema_version=1,
                origin_source=lease.source,
                capture_digest=digest,
                url=url,
                category=category,
                scope=source.scope,
                approved=False,
            )
            for url, category in sorted(discovered.items())
        )
        return Completed(capture, discoveries=proposals, route=tuple(route))

    def _issue(
        self,
        source: Source,
        lease: Lease,
        prior: Checkpoint,
        error: FetchIssue,
    ) -> Completed:
        result: CaptureResult
        if error.code.endswith("budget_exhausted"):
            result = "budget_exhausted"
        elif error.retry:
            result = "transient"
        elif error.code == "source_missing":
            result = "missing"
        elif error.code in {
            "format_adapter_unavailable",
            "unsupported_rule_field",
            "unsupported_field_value",
            "content_retention_unapproved",
        }:
            result = "unsupported"
        elif error.code in {
            "malformed_extraction",
            "unsubstantiated_extraction",
            "conflicting_rule_field",
            "invalid_rule_line",
            "no_verified_fields",
        }:
            result = "invalid"
        else:
            result = "blocked"
        capture = self._record(source, lease, prior, result, error.code, status=error.status)
        unsupported = None
        if result == "unsupported":
            unsupported = UnsupportedFinding(
                schema_version=1,
                occurrence=error.code,
                source_digest=lease.source,
                capture_digest=record_digest(capture),
                capability=source.format,
                version_needed=2,
                reason=error.code,
                authorizes_new_risk=False,
            )
        return Completed(
            capture,
            unsupported=unsupported,
            retry_seconds=error.delay if error.retry else None,
        )
