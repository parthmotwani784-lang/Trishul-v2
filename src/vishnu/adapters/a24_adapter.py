"""V6 — A24 strategy registry handover (typed interface only).

A24 strategy registry handover interface. No modifications to A24; integration
is a separate gate. Approval never authorizes broker dispatch.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class A24StrategyHandover:
    """Immutable artifact handed to the A24 strategy registry (separate gate)."""

    artifact_hash: str
    strategy_id: str
    experiment_id: str
    version: int
    engine_provenance: str
    parameter_fingerprint: str
    feature_fingerprint: str
    dataset_manifest_hash: str
    state: str
    approval_identity: str | None


@runtime_checkable
class A24RegistryPort(Protocol):
    """Interface the A24 strategy registry implements; VISHNU references it
    only."""

    def propose_artifact(self, handover: A24StrategyHandover) -> str: ...
    def artifact_status(self, artifact_hash: str) -> str: ...


def make_synthetic_a24_handover(
    *, artifact_hash: str = "0" * 64, strategy_id: str = "synthetic-strategy"
) -> A24StrategyHandover:
    """Synthetic fixture for offline testing; no A24 integration performed."""
    return A24StrategyHandover(
        artifact_hash=artifact_hash,
        strategy_id=strategy_id,
        experiment_id="synthetic-experiment",
        version=1,
        engine_provenance="vishnu-research-v1.0",
        parameter_fingerprint="",
        feature_fingerprint="",
        dataset_manifest_hash="",
        state="unqualified",
        approval_identity=None,
    )


class UnavailableA24Registry:
    """Explicitly unavailable A24 registry dependency until a separate gate."""

    def propose_artifact(self, handover: A24StrategyHandover) -> str:
        raise RuntimeError("A24 strategy registry handover is not authorized")

    def artifact_status(self, artifact_hash: str) -> str:
        raise RuntimeError("A24 strategy registry handover is not authorized")
