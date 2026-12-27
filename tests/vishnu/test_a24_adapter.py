"""V6 — A24 strategy registry handover typed interface tests.

No A24 module is imported or modified.
"""

from __future__ import annotations

import pytest

from vishnu.adapters.a24_adapter import (
    A24RegistryPort,
    A24StrategyHandover,
    UnavailableA24Registry,
    make_synthetic_a24_handover,
)


def test_a24_strategy_handover_defaults():
    handover = make_synthetic_a24_handover()
    assert handover.artifact_hash == "0" * 64
    assert handover.strategy_id == "synthetic-strategy"
    assert handover.experiment_id == "synthetic-experiment"
    assert handover.version == 1
    assert handover.engine_provenance == "vishnu-research-v1.0"
    assert handover.state == "unqualified"
    assert handover.approval_identity is None


def test_make_synthetic_a24_handover_custom():
    handover = make_synthetic_a24_handover(
        artifact_hash="a" * 64,
        strategy_id="custom-strategy",
    )
    assert handover.artifact_hash == "a" * 64
    assert handover.strategy_id == "custom-strategy"
    assert handover.state == "unqualified"
    assert handover.approval_identity is None

    custom = A24StrategyHandover(
        artifact_hash="a" * 64,
        strategy_id="custom-strategy",
        experiment_id="exp",
        version=2,
        engine_provenance="prov",
        parameter_fingerprint="pf",
        feature_fingerprint="ff",
        dataset_manifest_hash="dm",
        state="qualified",
        approval_identity="reviewer-alice",
    )
    assert custom.state == "qualified"
    assert custom.approval_identity == "reviewer-alice"
    assert custom.version == 2


def test_a24_registry_port_is_a_protocol():
    class FakeRegistry:
        def propose_artifact(self, handover: A24StrategyHandover) -> str:
            return handover.artifact_hash

        def artifact_status(self, artifact_hash: str) -> str:
            return "unknown"

    assert isinstance(FakeRegistry(), A24RegistryPort)


def test_unavailable_a24_registry_raises():
    unavailable = UnavailableA24Registry()
    handover = make_synthetic_a24_handover()
    with pytest.raises(RuntimeError, match="not authorized"):
        unavailable.propose_artifact(handover)
    with pytest.raises(RuntimeError, match="not authorized"):
        unavailable.artifact_status("a" * 64)

    assert isinstance(unavailable, A24RegistryPort)
