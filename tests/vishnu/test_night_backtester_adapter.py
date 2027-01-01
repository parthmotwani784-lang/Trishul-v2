"""V6 — Night Backtester typed integration interface tests.

No Night Backtester module is imported or modified.
"""

from __future__ import annotations

import pytest

from vishnu.adapters.night_backtester_adapter import (
    NightBacktesterPort,
    NightBacktesterRequest,
    NightBacktesterResult,
    UnavailableNightBacktester,
    make_synthetic_night_backtester_request,
)


def test_night_backtester_request_defaults():
    request = NightBacktesterRequest(
        job_id="vishnu-job-1",
        dataset_manifest_hash="a" * 64,
        strategy_digests=("s1", "s2"),
        config={"train": 30},
    )
    assert request.seed == 0
    assert request.partition == "research"


def test_make_synthetic_night_backtester_request():
    request = make_synthetic_night_backtester_request()
    assert request.job_id == "vishnu-nb-synthetic-001"
    assert request.dataset_manifest_hash == "0" * 64
    assert request.strategy_digests == ()
    assert request.config == {}

    custom = NightBacktesterRequest(
        job_id="custom",
        dataset_manifest_hash="c" * 64,
        strategy_digests=("s1",),
        config={"spread": "0.0001"},
        seed=7,
    )
    assert custom.job_id == "custom"
    assert custom.seed == 7


def test_night_backtester_result_fields():
    result = NightBacktesterResult(
        job_id="vishnu-job-1",
        candidate_id="s1",
        state="qualified",
        evidence_digest="a" * 64,
        rejection_reason=None,
        compute_seconds=1.5,
    )
    assert result.compute_seconds == 1.5
    deferred = NightBacktesterResult(
        job_id="vishnu-job-1",
        candidate_id="s2",
        state="deferred",
        evidence_digest=None,
        rejection_reason="unsupported_rule",
        compute_seconds=0.0,
    )
    assert deferred.evidence_digest is None


def test_night_backtester_port_is_a_protocol():
    class FakePort:
        def request_qualification(self, request: NightBacktesterRequest) -> str:
            return "job-id"

        def hand_over_results(self, job_id: str) -> tuple[NightBacktesterResult, ...]:
            return ()

    assert isinstance(FakePort(), NightBacktesterPort)


def test_unavailable_night_backtester_raises():
    unavailable = UnavailableNightBacktester()
    with pytest.raises(RuntimeError, match="not authorized"):
        unavailable.request_qualification(make_synthetic_night_backtester_request())
    with pytest.raises(RuntimeError, match="not authorized"):
        unavailable.hand_over_results("vishnu-job-1")

    # It structurally satisfies the port but must not be callable.
    assert isinstance(unavailable, NightBacktesterPort)
