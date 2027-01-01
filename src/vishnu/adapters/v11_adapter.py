"""V2 — Frozen V11 integration adapter.

Read-only wrapper around the existing Night Backtester V11 engine adapter
(``src/night_backtester/engine/v11_adapter.py``). VISHNU never modifies the
frozen V11 engine, replaces its algorithms, or duplicates strategy generation.

Responsibilities:
- Verify frozen engine provenance (source hashes bound to commit 16150c3).
- Expose typed VISHNU qualification interfaces over ``run_research_job()``.
- Verify deterministic seeds and reproducible experiment identity.
- Preserve frozen engine inputs, outputs, semantics and tests.

Any genuine V11 limitation is reported as an explicit error; nothing is
silently substituted.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import time
from decimal import Decimal
from importlib.util import find_spec
from pathlib import Path
from typing import Any

from scalable_screen import ScreenWindow

from night_backtester.engine.v11_adapter import V11ResearchEngine as _V11ResearchEngine
from research_factory import SessionGap
from strategy_v6 import ComposedStrategy

# Reuse the existing frozen-engine adapter (read-only). It lazily imports the
# frozen V11 modules (research_job, research_factory, shared_features, ...)
# only when a job is executed.
from ..contracts import (
    QualificationState,
)
from .frozen_manifest import FROZEN_HASHES

# Authorized frozen V11 checkpoint. The engine source files on disk must match
# the manifest recorded against this commit; any drift aborts integration.
FROZEN_V11_COMMIT: str = "16150c3"


def _canonical_session_gaps(gaps: tuple[SessionGap, ...]) -> tuple[SessionGap, ...]:
    """Validate declared evidence and use the same deterministic order everywhere."""
    if len(gaps) > 64 or any(not isinstance(gap, SessionGap) for gap in gaps):
        raise ValueError("bounded typed session-gap evidence required")
    checked = tuple(SessionGap(gap.previous_at, gap.next_at, gap.reason) for gap in gaps)
    if len({(gap.previous_at, gap.next_at) for gap in checked}) != len(checked):
        raise ValueError("duplicate session-gap evidence")
    return tuple(sorted(checked, key=lambda gap: (gap.previous_at, gap.next_at, gap.reason)))


class V11EngineDrift(RuntimeError):
    """Raised when the on-disk frozen V11 engine no longer matches the
    authorized checkpoint manifest."""


@dataclass(frozen=True)
class FrozenEngineProvenance:
    commit: str
    module_hashes: dict[str, str]
    provenance_hash: str

    @property
    def identity(self) -> str:
        return self.provenance_hash


@dataclass(frozen=True)
class V11QualificationResult:
    candidate_id: str
    experiment_id: str
    state: QualificationState
    screening: dict[str, Any] | None = None
    validation: dict[str, Any] | None = None
    robustness: dict[str, Any] | None = None
    rejection_reason: str | None = None
    engine_provenance: FrozenEngineProvenance | None = None


def _frozen_engine_files() -> dict[str, Path]:
    files = {}
    for name in FROZEN_HASHES:
        spec = find_spec(name.removesuffix(".py"))
        if spec is None or spec.origin is None:
            raise V11EngineDrift(f"missing imported engine module: {name}")
        files[name] = Path(spec.origin)
    return files


def compute_engine_provenance(commit: str = FROZEN_V11_COMMIT) -> FrozenEngineProvenance:
    """Compute the sha256 of every frozen V11 engine module on disk.

    This is the provenance bound to the authorized checkpoint. Any change to
    a module (including comment-only edits) changes the hashes and fails
    verification.
    """
    module_hashes: dict[str, str] = {}
    if commit != FROZEN_V11_COMMIT:
        raise V11EngineDrift("only the authorized 16150c3 freeze is supported")
    for name, path in sorted(_frozen_engine_files().items()):
        if not path.is_file():
            raise V11EngineDrift(f"frozen engine module missing: {path}")
        module_hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    if module_hashes != FROZEN_HASHES:
        raise V11EngineDrift("imported engine files differ from the authorized 16150c3 manifest")
    payload = json.dumps(
        {"commit": commit, "modules": module_hashes}, sort_keys=True, separators=(",", ":")
    ).encode()
    provenance_hash = hashlib.sha256(payload).hexdigest()
    return FrozenEngineProvenance(
        commit=commit, module_hashes=module_hashes, provenance_hash=provenance_hash
    )


def verify_engine_provenance(expected: FrozenEngineProvenance) -> None:
    """Raise :class:`V11EngineDrift` if the on-disk engine differs from the
    expected frozen manifest."""
    actual = compute_engine_provenance(expected.commit)
    if actual != expected:
        differing = sorted(
            name
            for name in expected.module_hashes
            if expected.module_hashes[name] != actual.module_hashes.get(name)
        )
        raise V11EngineDrift(
            f"frozen V11 engine drift detected in modules: {differing}; "
            f"expected commit {expected.commit}"
        )


class V11FrozenEngine:
    """Typed VISHNU interface over the frozen V11 research engine.

    Delegates all research logic to ``V11ResearchEngine.run_research_job()``.
    VISHNU adds only orchestration, qualification typing and provenance
    binding — never engine logic.
    """

    def __init__(self, checkpoint_dir: Path | None = None, commit: str = FROZEN_V11_COMMIT):
        self.commit = commit
        self._provenance = compute_engine_provenance(commit)
        self._engine = _V11ResearchEngine(checkpoint_dir=checkpoint_dir)

    @property
    def provenance(self) -> FrozenEngineProvenance:
        return self._provenance

    def verify(self) -> None:
        """Confirm the on-disk frozen engine still matches the authorized
        checkpoint. Fail closed on drift."""
        verify_engine_provenance(self._provenance)

    def experiment_identity(
        self,
        *,
        strategy_digest: str,
        dataset_manifest_hash: str,
        config: dict[str, Any],
        seed: int,
        session_gaps: tuple[SessionGap, ...] = (),
        execution_plan: dict[str, Any] | None = None,
    ) -> str:
        """Reproducible experiment identity bound to engine provenance, the
        exact strategy, dataset, configuration, canonical session evidence,
        resolved execution plan and seed. Routing job IDs/paths are excluded.

        The same inputs always yield the same identity; any change (including
        an engine source edit) produces a different identity.
        """
        payload = {
            "schema": "vishnu.experiment.v2",
            "commit": self.commit,
            "engine_provenance": self._provenance.provenance_hash,
            "strategy_digest": strategy_digest,
            "dataset_manifest_hash": dataset_manifest_hash,
            "config": config,
            "seed": seed,
            "session_gaps": [
                {
                    "previous_at": gap.previous_at.isoformat(),
                    "next_at": gap.next_at.isoformat(),
                    "reason": gap.reason,
                }
                for gap in _canonical_session_gaps(session_gaps)
            ],
            "execution_plan": execution_plan,
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ).hexdigest()

    def run_qualification_job(
        self,
        *,
        job_id: str,
        strategies: list[ComposedStrategy],
        bars: tuple[Any, ...],
        instrument: str,
        timeframe: str,
        config: dict[str, Any],
        seed: int = 0,
        session_gaps: tuple[SessionGap, ...] = (),
    ) -> list[V11QualificationResult]:
        """Execute a bounded V11 research job and return typed qualification
        results without promoting any candidate.

        ``config`` may carry ``spread``, ``max_fill``, ``portfolio_limit``,
        ``train``, ``test``, ``step`` and ``decision_start``. Unknown mandatory
        risk inputs fail closed. All research logic is delegated to the frozen
        V11 ``run_research_job()``; VISHNU adds only orchestration, typing and
        provenance binding.
        """
        self.verify()
        if not strategies:
            return []
        if not 3 <= len(bars) <= 512:
            raise ValueError("bounded synthetic bar window required")
        if not 1 <= len(strategies) <= 32:
            raise ValueError("bounded candidate batch required")
        if not job_id or any(
            c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
            for c in job_id
        ):
            raise ValueError("safe local job identifier required")
        if instrument != "SYNTH":
            raise ValueError("synthetic instrument only; broker specifications are not inferred")
        if any(s.instrument != instrument or s.timeframe != timeframe for s in strategies):
            raise ValueError("strategy market scope mismatch")
        if seed != 0:
            raise ValueError(
                "frozen research_job has no configurable seed; only seed=0 is supported"
            )
        allowed = {
            "spread",
            "max_fill",
            "portfolio_limit",
            "train",
            "test",
            "step",
            "decision_start",
        }
        if set(config) - allowed:
            raise ValueError("unsupported research configuration; nothing is silently ignored")
        session_gaps = _canonical_session_gaps(session_gaps)
        strategy_digest = hashlib.sha256(
            json.dumps([s.configuration_digest for s in strategies], separators=(",", ":")).encode()
        ).hexdigest()
        dataset_manifest_hash = hashlib.sha256(
            json.dumps(
                [b.model_dump(mode="json") for b in bars], sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()
        decision_start = int(config.get("decision_start", 0))
        if not 0 <= decision_start < len(bars):
            raise ValueError("decision_start must be within the bar window")
        available = len(bars) - decision_start
        train = int(config.get("train", min(50, max(1, available - 3))))
        test = int(config.get("test", min(20, max(3, available - train))))
        step = int(config.get("step", min(10, max(1, test // 2))))
        if not 1 <= train < available:
            raise ValueError("train window must fit within available bars")
        if not 3 <= test <= available - train:
            raise ValueError("test window must fit within available bars")
        if not 1 <= step <= 32:
            raise ValueError("step must be bounded")

        spread = Decimal(str(config.get("spread", "0.0001")))
        max_fill = Decimal(str(config.get("max_fill", "0.01")))
        portfolio_limit = Decimal(str(config.get("portfolio_limit", "1")))

        from economic_simulator import AccountConfig, Instrument

        v11_instrument = Instrument(
            symbol=instrument,
            quote_currency="USD",
            contract_size=Decimal("100000"),
            tick_size=Decimal("0.00001"),
            tick_value=Decimal("1"),
            tick_value_currency="USD",
            point_size=Decimal("0.0001"),
            pip_size=Decimal("0.0001"),
            volume_min=Decimal("0.01"),
            volume_max=Decimal("100"),
            volume_step=Decimal("0.01"),
            session_start=time(0),
            session_end=time(23, 59),
            rollover=time(0),
        )
        v11_account = AccountConfig(
            id="research",
            currency="USD",
            starting_balance=Decimal("10000"),
            leverage=Decimal("30"),
            risk_limit=Decimal("0.1"),
            latency=__import__("datetime").timedelta(0),
            slippage=Decimal("0"),
            commission_per_lot=Decimal("0"),
            swap_per_lot_per_day=Decimal("0"),
            gap_stress=Decimal("0"),
        )

        def candidate_factory() -> Iterator[ComposedStrategy]:
            yield from strategies

        window = ScreenWindow(
            id=f"vishnu-{job_id}",
            instrument=instrument,
            timeframe=timeframe,
            bars=bars,
            decision_start=decision_start,
            session_gaps=session_gaps,
        )

        checkpoint_path = self._engine._checkpoint_dir / f"{job_id}.sqlite"
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        v11_job = self._engine._research_job.ResearchJob(
            id=job_id,
            window=window,
            candidate_factory=candidate_factory,
            expected_candidates=len(strategies),
            instrument=v11_instrument,
            account=v11_account,
            spread=spread,
            max_fill=max_fill,
            portfolio_limit=portfolio_limit,
            checkpoint_path=checkpoint_path,
            train=train,
            test=test,
            step=step,
            higher_bars=None,
            max_replays=8,
            candidate_source_id="vishnu_v11_qualification",
        )
        # Bind the effective frozen job, including wrapper-owned economic defaults,
        # rather than only caller-supplied config. Only routing identifiers are
        # omitted; the frozen checkpoint still binds its original job/window IDs.
        execution_plan = v11_job.to_record()
        execution_plan.pop("id")
        execution_plan["window"].pop("id")
        experiment_id = self.experiment_identity(
            strategy_digest=strategy_digest,
            dataset_manifest_hash=dataset_manifest_hash,
            config=config,
            seed=seed,
            session_gaps=session_gaps,
            execution_plan=execution_plan,
        )

        results: list[V11QualificationResult] = []
        for result in self._engine._research_job.run_research_job(v11_job):
            result = _decode_v11_result(result)
            candidate_id = result.get("candidate", "unknown")
            state = _map_eligibility(result.get("eligibility", "deferred"))
            results.append(
                V11QualificationResult(
                    candidate_id=candidate_id,
                    experiment_id=experiment_id,
                    state=state,
                    screening=result.get("screen"),
                    validation=result.get("validation"),
                    robustness=self._summarize_robustness(
                        result.get("validation"), result.get("economic")
                    ),
                    rejection_reason=(
                        "; ".join(result.get("deferred_reason", []))
                        if result.get("deferred_reason")
                        else None
                    ),
                    engine_provenance=self._provenance,
                )
            )
        return results

    def _summarize_robustness(
        self, validation: dict[str, Any] | None, economic: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        if validation is None and economic is None:
            return None
        return {
            "descriptive_only": validation.get("status") if validation else None,
            "eligible_for_review": validation.get("eligible_for_review") if validation else None,
            "complete_trade_samples": validation.get("complete_trade_samples")
            if validation
            else None,
            "sensitivity_variants": len(validation.get("sensitivity", [])) if validation else 0,
            "execution_stresses": len(validation.get("execution_stress", [])) if validation else 0,
            "monte_carlo_samples": len(validation.get("monte_carlo_net", [])) if validation else 0,
        }


def _decode_v11_result(value: Any) -> Any:
    """Decode V11 tagged JSON scalars (decimals/fractions) back to Python types."""
    if isinstance(value, dict):
        if set(value.keys()) == {"decimal"}:
            from decimal import Decimal

            return Decimal(value["decimal"])
        if (
            set(value.keys()) == {"fraction"}
            and isinstance(value["fraction"], list)
            and len(value["fraction"]) == 2
        ):
            from fractions import Fraction

            return Fraction(value["fraction"][0], value["fraction"][1])
        return {k: _decode_v11_result(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_decode_v11_result(item) for item in value]
    return value


def _map_eligibility(eligibility: str) -> QualificationState:
    mapping = {
        "screened": QualificationState.QUALIFIED,
        "rejected": QualificationState.REJECTED,
        "deferred": QualificationState.DEFERRED,
        "awaiting_independent_review": QualificationState.UNVERIFIED,
    }
    return mapping.get(eligibility, QualificationState.UNVERIFIED)
