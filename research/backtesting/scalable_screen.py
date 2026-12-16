"""Bounded synthetic pre-screen with shared features and restart-safe local evidence.

The vector pass can reject only an exact no-entry predicate. Every other case
requires the existing event-driven simulator and authoritative future gates.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from pipeline_v6 import validate_completed_batch
from research_factory import Bar, SessionGap
from shared_features import FeatureSpec, FeatureStream
from strategy_v5 import digest
from strategy_v6 import ComposedStrategy, Expr

SCREEN_ENGINE_VERSION = "research-screen-v11.1"


class DecimalVectorUnavailable(Exception):
    """Exact Arrow decimal representation is unavailable; defer the candidate."""


@dataclass(frozen=True)
class ScreenWindow:
    """One bounded causal data window with an explicit post-warmup decision start."""

    id: str
    instrument: str
    timeframe: str
    bars: tuple[Bar, ...]
    decision_start: int = 0
    session_gaps: tuple[SessionGap, ...] = ()

    def __post_init__(self):
        if not self.id or not 0 <= self.decision_start < len(self.bars):
            raise ValueError("bounded identified screen window required")


def semantic_fingerprint(candidate: ComposedStrategy) -> str:
    """Ignore research name/version while retaining every executable proposal."""

    def component_signature(component):
        return (
            component.category,
            component.operation,
            component.period,
            component.threshold,
            component.source_timeframe,
            component.session_start,
            component.session_end,
            component.feature,
            component.other_feature,
            component.lookback,
            component.sequence_length,
        )

    by_key = {component.key: component_signature(component) for component in candidate.components}

    def expression_signature(expr):
        return (
            ("leaf", by_key[expr.key])
            if expr.op == "leaf"
            else (expr.op, tuple(expression_signature(child) for child in expr.children))
        )

    components = tuple(sorted(by_key.values(), key=digest))
    return digest(
        (
            candidate.instrument,
            candidate.timeframe,
            components,
            *(
                expression_signature(expr)
                for expr in (
                    candidate.buy_when,
                    candidate.sell_when,
                    candidate.exit_buy_when,
                    candidate.exit_sell_when,
                )
            ),
            candidate.stop_distance,
            candidate.take_distance,
            candidate.quantity,
        )
    )


class FeatureTape:
    """Bounded reusable feature columns for one immutable synthetic bar window."""

    def __init__(
        self, bars: tuple[Bar, ...], *, instrument: str, timeframe: str,
        max_series: int = 64, session_gaps: tuple[SessionGap, ...] = ()
    ):
        if not 3 <= len(bars) <= 512 or not 1 <= max_series <= 256 or not instrument:
            raise ValueError("bounded synthetic feature tape required")
        validate_completed_batch(bars, timeframe, session_gaps=session_gaps)
        self.bars = bars
        self.instrument = instrument
        self.timeframe = timeframe
        self.session_gaps = session_gaps
        self.dataset_digest = digest(
            (instrument, timeframe, tuple(bar.model_dump(mode="json") for bar in bars),
             tuple((g.previous_at.isoformat(), g.next_at.isoformat(), g.reason) for g in session_gaps))
        )
        self.max_series = max_series
        self.series: OrderedDict[FeatureSpec, tuple] = OrderedDict()
        self.calculations: dict[FeatureSpec, int] = {}

    def column(self, spec: FeatureSpec) -> tuple:
        cached = self.series.get(spec)
        if cached is not None:
            self.series.move_to_end(spec)
            return cached
        stream = FeatureStream(spec)
        values = tuple(stream.update(bar) for bar in self.bars)
        if len(self.series) >= self.max_series:
            self.series.popitem(last=False)
        self.series[spec] = values
        self.calculations[spec] = self.calculations.get(spec, 0) + 1
        return values


def _eligible_for_vector(candidate: ComposedStrategy) -> bool:
    if any(
        c.source_timeframe is not None or c.operation not in {"feature_above", "feature_below"}
        for c in candidate.components
    ):
        return False

    def simple(expr: Expr) -> bool:
        return expr.op != "not" and all(simple(child) for child in expr.children)

    return simple(candidate.buy_when) and simple(candidate.sell_when)


def _exact_arrow_mask(values: tuple, threshold, *, above: bool):
    import pyarrow as pa
    import pyarrow.compute as pc

    try:
        joined = pa.array((*values, threshold))
        if not pa.types.is_decimal(joined.type) or any(
            joined[i].as_py() != value for i, value in enumerate((*values, threshold))
        ):
            raise DecimalVectorUnavailable("decimal vector is not exact")
        array = joined.slice(0, len(values))
        boundary = joined[-1]
        compared = pc.greater(array, boundary) if above else pc.less(array, boundary)
        return pc.fill_null(compared, False)
    except (ValueError, OverflowError, TypeError, pa.ArrowException) as exc:
        raise DecimalVectorUnavailable("exact Arrow decimal unavailable") from exc


def vector_screen_candidates(
    candidates: tuple[ComposedStrategy, ...], tape: FeatureTape, *, decision_start: int = 0
) -> tuple[dict, ...]:
    """Arrow comparisons over bars, shared by candidate predicates; no P&L claim."""
    if not 1 <= len(candidates) <= 64 or not 0 <= decision_start < len(tape.bars):
        raise ValueError("bounded vector screening batch required")
    if any(c.instrument != tape.instrument or c.timeframe != tape.timeframe for c in candidates):
        raise ValueError("mixed strategy market scopes")
    import pyarrow.compute as pc

    masks = {}
    output = []
    for candidate in candidates:
        row = {
            "candidate": candidate.identity,
            "fingerprint": semantic_fingerprint(candidate),
            "configuration_digest": candidate.configuration_digest,
            "status": "deferred",
            "reasons": (),
            "matched_bars": None,
            "engine": "arrow_decimal_exact",
        }
        if not _eligible_for_vector(candidate):
            row["reasons"] = ("unsupported_vector_predicate",)
            output.append(row)
            continue
        values = {}
        try:
            for component in candidate.components:
                column = tape.column(component.feature)
                if all(value is None for value in column[decision_start:]):
                    raise LookupError("insufficient_feature_warmup")
                key = (component.feature, component.operation, component.threshold)
                mask = masks.get(key)
                if mask is None:
                    mask = _exact_arrow_mask(
                        column, component.threshold, above=component.operation == "feature_above"
                    )
                    masks[key] = mask
                values[component.key] = mask

            def evaluate(expr: Expr, candidate_values=values):
                if expr.op == "leaf":
                    return candidate_values[expr.key]
                if expr.op == "and":
                    return pc.and_(evaluate(expr.children[0]), evaluate(expr.children[1]))
                if expr.op == "or":
                    return pc.or_(evaluate(expr.children[0]), evaluate(expr.children[1]))
                raise ValueError("unsupported vector expression")

            buy = evaluate(candidate.buy_when)
            sell = evaluate(candidate.sell_when)
            combined = pc.or_(buy, sell).slice(decision_start)
            count = sum(bool(value) for value in combined.to_pylist())
            row["matched_bars"] = count
            row["status"] = "event_replay_required" if count else "rejected"
            row["reasons"] = () if count else ("no_entry_predicate",)
        except LookupError:
            row["reasons"] = ("insufficient_feature_warmup",)
        except DecimalVectorUnavailable:
            row["reasons"] = ("decimal_vector_unavailable",)
        output.append(row)
    return tuple(output)


class BatchCheckpoint:
    """Single-writer SQLite checkpoint for synthetic research only."""

    def __init__(self, path: Path, *, plan_id: str, dataset_digest: str,
                 configuration_digest: str, expected_candidates: int):
        if not plan_id or not dataset_digest or not configuration_digest or expected_candidates < 1:
            raise ValueError("checkpoint provenance required")
        self.connection = sqlite3.connect(path, timeout=5)
        self.connection.execute("PRAGMA synchronous=FULL")
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS plan "
            "(id TEXT PRIMARY KEY, dataset_digest TEXT NOT NULL, "
            "configuration_digest TEXT NOT NULL, engine_version TEXT NOT NULL, "
            "candidate_count INTEGER NOT NULL)"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS outcome "
            "(position INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL, "
            "candidate TEXT NOT NULL, configuration_digest TEXT NOT NULL, "
            "payload TEXT NOT NULL, payload_digest TEXT NOT NULL)"
        )
        if (
            {row[1] for row in self.connection.execute("PRAGMA table_info(plan)")}
            != {"id", "dataset_digest", "configuration_digest", "engine_version", "candidate_count"}
            or {row[1] for row in self.connection.execute("PRAGMA table_info(outcome)")}
            != {"position", "fingerprint", "candidate", "configuration_digest", "payload", "payload_digest"}
        ):
            self.connection.close()
            raise ValueError("checkpoint schema incompatible; reviewed migration required")
        with self.connection:
            self.connection.execute(
                "INSERT OR IGNORE INTO plan VALUES (?,?,?,?,?)",
                (plan_id, dataset_digest, configuration_digest, SCREEN_ENGINE_VERSION,
                 expected_candidates),
            )
        actual = self.connection.execute(
            "SELECT id,dataset_digest,configuration_digest,engine_version,candidate_count FROM plan"
        ).fetchall()
        if actual != [(plan_id, dataset_digest, configuration_digest,
                       SCREEN_ENGINE_VERSION, expected_candidates)]:
            self.connection.close()
            raise ValueError("checkpoint plan or dataset identity mismatch")

    def get(self, position: int, fingerprint: str, candidate: str,
            configuration_digest: str) -> dict | None:
        row = self.connection.execute(
            "SELECT fingerprint,candidate,configuration_digest,payload,payload_digest "
            "FROM outcome WHERE position=?", (position,)
        ).fetchone()
        if row is None:
            return None
        if row[:3] != (fingerprint, candidate, configuration_digest):
            raise ValueError("candidate order or identity changed during resume; configuration mismatch")
        if hashlib.sha256(row[3].encode()).hexdigest() != row[4]:
            raise ValueError("checkpoint payload integrity failure")
        try:
            result = json.loads(row[3])
            valid = (
                isinstance(result, dict)
                and set(result) == {"candidate", "fingerprint", "configuration_digest",
                                    "status", "reasons", "matched_bars", "engine", "resumed"}
                and result["candidate"] == candidate
                and result["fingerprint"] == fingerprint
                and result["configuration_digest"] == configuration_digest
                and result["status"] in {"deferred", "rejected", "event_replay_required"}
                and isinstance(result["reasons"], list)
                and all(isinstance(reason, str) for reason in result["reasons"])
                and (result["matched_bars"] is None or (
                    type(result["matched_bars"]) is int and result["matched_bars"] >= 0
                ))
                and result["engine"] in {"arrow_decimal_exact", "deduplication"}
                and result["resumed"] is False
            )
            if not valid:
                raise ValueError("invalid checkpoint result")
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError("checkpoint payload integrity failure") from exc
        result["reasons"] = tuple(result["reasons"])
        result["resumed"] = True
        return result

    def put(self, position: int, fingerprint: str, candidate: str,
            configuration_digest: str, result: dict):
        payload = json.dumps(result, sort_keys=True, separators=(",", ":"))
        with self.connection:
            self.connection.execute(
                "INSERT INTO outcome VALUES (?,?,?,?,?,?)",
                (position, fingerprint, candidate, configuration_digest,
                 payload, hashlib.sha256(payload.encode()).hexdigest()),
            )

    def close(self):
        self.connection.close()


def screen_batches(
    candidates: Iterable[ComposedStrategy],
    tape: FeatureTape,
    *,
    checkpoint_path: Path,
    plan_id: str,
    batch_size: int = 32,
    max_candidates: int = 100000,
    expected_candidates: int,
    decision_start: int = 0,
    configuration_id: str = "default",
) -> Iterator[dict]:
    """Lazy 1,000+ capable interface; keeps only one bounded candidate batch."""
    if not 1 <= batch_size <= 64 or not 1 <= expected_candidates <= max_candidates <= 100000:
        raise ValueError("bounded screening plan required")
    if not 0 <= decision_start < len(tape.bars) or not configuration_id:
        raise ValueError("invalid decision start")
    checkpoint = BatchCheckpoint(
        checkpoint_path,
        plan_id=plan_id,
        dataset_digest=digest((tape.dataset_digest, decision_start)),
        configuration_digest=digest((configuration_id, SCREEN_ENGINE_VERSION,
                                     "exact_no_entry_only")),
        expected_candidates=expected_candidates,
    )
    seen: set[str] = set()
    try:
        from itertools import islice

        source = iter(candidates)
        position = 0
        while chunk := tuple(islice(source, batch_size)):
            if position + len(chunk) > expected_candidates:
                raise ValueError("candidate plan exceeds declared bound")
            pending = []
            results = [None] * len(chunk)
            for offset, candidate in enumerate(chunk):
                fingerprint = semantic_fingerprint(candidate)
                prior = checkpoint.get(position + offset, fingerprint, candidate.identity,
                                       candidate.configuration_digest)
                if prior is not None:
                    results[offset] = prior
                elif fingerprint in seen:
                    results[offset] = {
                        "candidate": candidate.identity,
                        "fingerprint": fingerprint,
                        "configuration_digest": candidate.configuration_digest,
                        "status": "rejected",
                        "reasons": ("duplicate_candidate",),
                        "matched_bars": None,
                        "engine": "deduplication",
                        "resumed": False,
                    }
                else:
                    pending.append((offset, candidate))
                seen.add(fingerprint)
            if pending:
                screened = vector_screen_candidates(
                    tuple(item for _, item in pending), tape, decision_start=decision_start
                )
                for (offset, _candidate), result in zip(pending, screened, strict=True):
                    result["resumed"] = False
                    results[offset] = result
            for offset, candidate in enumerate(chunk):
                result = results[offset]
                if not result["resumed"]:
                    checkpoint.put(
                        position + offset, result["fingerprint"], candidate.identity,
                        candidate.configuration_digest, result
                    )
                yield result
            position += len(chunk)
        if position != expected_candidates:
            raise ValueError("candidate plan ended before declared count")
    finally:
        checkpoint.close()


def screen_windows(
    windows: Iterable[ScreenWindow],
    *,
    candidate_factory: Callable[[ScreenWindow], Iterable[ComposedStrategy]],
    checkpoint_dir: Path,
    plan_id: str,
    expected_candidates: int,
    batch_size: int = 32,
    max_windows: int = 10000,
) -> Iterator[tuple[str, dict]]:
    """One window and one candidate batch at a time; no cross-window acceptance."""
    if not 1 <= max_windows <= 10000:
        raise ValueError("bounded window plan required")
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    seen_ids = set()
    for index, window in enumerate(windows):
        if index >= max_windows or window.id in seen_ids:
            raise ValueError("window plan bound or identity conflict")
        seen_ids.add(window.id)
        tape = FeatureTape(window.bars, instrument=window.instrument,
                           timeframe=window.timeframe, session_gaps=window.session_gaps)
        filename = digest((plan_id, window.id)) + ".sqlite"
        for row in screen_batches(
            candidate_factory(window),
            tape,
            checkpoint_path=checkpoint_dir / filename,
            plan_id=plan_id,
            expected_candidates=expected_candidates,
            batch_size=batch_size,
            decision_start=window.decision_start,
        ):
            yield window.id, row
