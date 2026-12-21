"""Deterministic checkpoint and resume tests; no database or timing runs."""

import json
import runpy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def complete_attempt(scope, path, cell):
    path.mkdir(parents=True)
    (path / "cluster").mkdir()
    (path / "cluster/sqlite-fixtures").mkdir()
    shared = int(cell["portfolio"] == "shared")
    (path / f"cluster/sqlite-fixtures/seed-{cell['accounts']}-{shared}.sqlite").write_bytes(
        b"synthetic fixture"
    )
    offer = {
        "intent_id": "synthetic",
        "status": "committed",
        "reason": "reserved",
        "eligible_before_offer": True,
        "recovery": "replayed",
    }
    audit = {
        "intent_id": "synthetic",
        "request_digest": "synthetic-digest",
        "requested_at": "arrival",
        "expires_at": "deadline",
        "admission": {"synthetic": True},
        "proof": {},
        "duplicate": {"status": "replayed"},
    }
    wave = {
        "calls": [offer] * cell["accounts"],
        "durable_audit": [audit] * cell["accounts"],
        "protections": [
            {
                "status": "committed",
                "reason": "applied",
                "fixture_deadline_missed": False,
                "writer_deadline_missed": False,
                "protective_arrival_missed": False,
            }
        ]
        * 2,
        "protection_reconciliations": [{}, {}],
        "matched_inputs": {
            "offer_payloads": ["synthetic"] * cell["accounts"],
            "eligibility": [True] * cell["accounts"],
            "protective_payloads": ["a", "b"],
            "maintenance_payloads": [["c"]],
            "protective_inputs": [{}, {}],
            "maintenance_inputs": [[{}]],
        },
        "liabilities": {"accounts": [], "portfolios": []},
    }
    result = {
        "kind": "non-qualifying-matched-correctness",
        "accounts": cell["accounts"],
        "shared": cell["portfolio"] == "shared",
        "backend_order": cell["order"],
        "backends": {"sqlite": wave, "postgresql": wave},
        "per_request_comparison": [{}] * cell["accounts"],
    }
    header = {
        "postgres": "PostgreSQL 18.7 synthetic|127.0.0.1|on|on|on",
        "server_settings": "32|32MB|128MB|3s|1s|read committed",
        "trial_transaction_isolation": "SERIALIZABLE",
        "sqlite_journal": "DELETE/EXTRA",
        "driver": "3.3.10",
        "pool_capacity": 8,
    }
    order = (
        ["sqlite", "postgresql"] if cell["order"] == "sqlite-first" else ["postgresql", "sqlite"]
    )
    rows = [header, *({"kind": "backend-attempt", "backend": name} for name in order), result]
    (path / "result.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    (path / "telemetry.jsonl").write_text(
        '{"role":"client"}\n{"role":"server"}\n', encoding="utf-8"
    )
    for name in ("stderr.txt", "monitor-stderr.txt", "cluster/server.log"):
        (path / name).write_text("", encoding="utf-8")
    scope["check_result"](path, cell)
    names = scope["attempt_files"](cell)
    scope["checkpoint"](
        path / "done.json",
        {"cell": cell, "sha256": {name: scope["digest"](path / name) for name in names}},
    )


def test_failed_attempt_retained_and_resume_never_overwrites(tmp_path, monkeypatch):
    scope = runpy.run_path(str(ROOT / "scripts/run_p77_postgres_comparison.py"))
    run = scope["main"]
    functions = run.__globals__
    evidence = tmp_path / "host.txt"
    evidence.write_text("confirmed isolated host", encoding="utf-8")
    output = tmp_path / "results"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "runner",
            "--fixture-root",
            str(tmp_path),
            "--bin",
            str(tmp_path),
            "--driver",
            str(tmp_path),
            "--revision",
            "fixed",
            "--output",
            str(output),
            "--repetitions",
            "1",
            "--execute",
            "--isolation-confirmed",
            "--isolation-evidence",
            str(evidence),
        ],
    )
    monkeypatch.setitem(functions, "environment", lambda *args: {"revision": "fixed"})
    calls = []

    def failed(path, cell, *args):
        path.mkdir(parents=True)
        (path / "partial.txt").write_text("interrupted", encoding="utf-8")
        raise RuntimeError("synthetic interruption")

    monkeypatch.setitem(functions, "run_cell", failed)
    with pytest.raises(RuntimeError, match="synthetic interruption"):
        run()
    partial = output / "cell-001/attempt-001/partial.txt"
    assert partial.read_text() == "interrupted"

    def success(path, cell, *args):
        calls.append(path)
        complete_attempt(functions, path, cell)

    monkeypatch.setitem(functions, "run_cell", success)
    run()
    assert len(calls) == 5 and calls[0].name == "attempt-002"
    assert partial.read_text() == "interrupted"
    committed = (calls[0] / "result.jsonl").read_bytes()
    run()
    assert len(calls) == 5 and (calls[0] / "result.jsonl").read_bytes() == committed
    (calls[0] / "result.jsonl").write_text("damaged", encoding="utf-8")
    run()
    assert len(calls) == 6 and calls[-1].name == "attempt-003"
    assert (calls[0] / "result.jsonl").read_text() == "damaged"
    monkeypatch.setitem(functions, "environment", lambda *args: {"revision": "different"})
    with pytest.raises(ValueError, match="Resume identity"):
        run()
    assert len(calls) == 6


def test_execution_requires_explicit_isolation(tmp_path, monkeypatch):
    scope = runpy.run_path(str(ROOT / "scripts/run_p77_postgres_comparison.py"))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "runner",
            "--fixture-root",
            str(tmp_path),
            "--bin",
            str(tmp_path),
            "--driver",
            str(tmp_path),
            "--revision",
            "fixed",
            "--output",
            str(tmp_path / "out"),
            "--execute",
        ],
    )
    with pytest.raises(SystemExit):
        scope["main"]()
    assert not (tmp_path / "out").exists()


def test_backend_refusal_is_retained_as_an_outcome(tmp_path):
    scope = runpy.run_path(str(ROOT / "scripts/run_p77_postgres_comparison.py"))
    cell = {"accounts": 1, "portfolio": "independent", "repetition": 1, "order": "sqlite-first"}
    attempt = tmp_path / "attempt"
    complete_attempt(scope, attempt, cell)
    path = attempt / "result.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    record = rows[-1]
    postgres = record["backends"]["postgresql"]
    postgres["calls"][0].update(status="denied", reason="guardian_hold", recovery="absent")
    postgres["durable_audit"][0].update(proof=None, duplicate=None)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    scope["check_result"](attempt, cell)
    postgres["durable_audit"][0]["expires_at"] = "different"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    with pytest.raises(ValueError, match="deadline differs"):
        scope["check_result"](attempt, cell)
