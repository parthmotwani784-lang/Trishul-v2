"""V7/V8 independent synthetic handover, resume and evidence integrity."""

from vishnu.offline import run_synthetic_review


def test_synthetic_review_reopens_without_external_dependencies(tmp_path):
    first = run_synthetic_review(tmp_path)
    second = run_synthetic_review(tmp_path)
    assert first == second
    report = first["report"]
    assert len(report["candidates"]) == 1
    assert report["approval"] == "not_requested"
    assert report["activation"] == "unavailable"
    assert not report["readiness"]["broker_dispatch_authorized"]
    assert not report["readiness"]["kaggle_available"]
    assert not report["readiness"]["night_backtester_available"]


def test_corrupted_review_evidence_is_never_overwritten(tmp_path):
    import pytest

    result = run_synthetic_review(tmp_path)
    path = tmp_path / f"review-{result['digest']}.json"
    path.write_text("corrupt", encoding="utf-8")
    with pytest.raises(ValueError, match="corrupted"):
        run_synthetic_review(tmp_path)
    assert path.read_text() == "corrupt"
