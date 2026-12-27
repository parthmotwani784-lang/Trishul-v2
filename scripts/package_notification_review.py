"""Build and verify the blocked Notification Delivery source/evidence review ZIP.

Run after committing the review source/docs/evidence. Uses tracked allowlisted
files and in-memory git artifacts; no credentials, databases, caches or venvs.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "eb60f493d304a03419e8dfd3364adc8162a50f59"
CHECKPOINT = "5e7c7171a689935d86a39d0c5cadc85cee8892bb"
TARGET = ROOT / "TRISHUL_V2_Notification_Delivery_Review.zip"
PREVIOUS = ROOT / "TRISHUL_V2_Notification_Delivery_Review.previous-5e7c717.zip"


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def selected(name: str) -> bool:
    prefixes = (
        "src/trishul/notification_system/",
        "src/trishul/contracts/",
        "tests/unit/notification_system/",
        "tests/integration/notification_system/",
        "tests/qualification/notification_system/",
        "docs/notifications/",
        "docs/adr/",
    )
    exact = {
        "AGENTS.md",
        "HANDOFF.md",
        "pyproject.toml",
        "uv.lock",
        "src/trishul/__init__.py",
        "src/trishul/ports/__init__.py",
        "src/trishul/ports/clock.py",
        "tests/conftest.py",
        "tests/unit/test_offline_review.py",
        "scripts/qualify_notification_gate.py",
        "scripts/package_notification_review.py",
        "docs/MASTER_BLUEPRINT.md",
        "docs/ROADMAP.md",
        "docs/PROJECT_STATUS.md",
        "docs/ARCHITECTURE_DECISIONS.md",
        "docs/MIGRATION_POLICY.md",
    }
    return name.startswith(prefixes) or name in exact


def main() -> None:
    head = git("rev-parse", "HEAD").decode().strip()
    assert git("branch", "--show-current").decode().strip() == "feature/notification-delivery"
    git("merge-base", "--is-ancestor", BASE, head)
    git("merge-base", "--is-ancestor", CHECKPOINT, head)
    assert not git("diff", "--name-only", "HEAD"), "commit tracked changes before packaging"
    assert not git("diff", "--cached", "--name-only"), "commit staged changes before packaging"
    assert not git("diff", CHECKPOINT, head, "--", "src"), (
        "blocked audit must not change application source"
    )
    members = {}
    names = git("ls-files", "-z").decode().split("\0")
    for name in sorted(filter(None, names)):
        if not selected(name):
            continue
        path = ROOT / name
        assert path.resolve().is_relative_to(ROOT)
        assert path.suffix.lower() not in {
            ".db",
            ".sqlite",
            ".sqlite3",
            ".pyc",
            ".zip",
            ".pem",
            ".key",
        }
        assert not any(
            part in {"__pycache__", ".venv", ".venv314", ".pytest_cache"} for part in path.parts
        )
        members[name] = path.read_bytes()

    assert "src/trishul/notification_system/providers/credentials.py" in members
    source_count = sum(name.startswith("src/trishul/notification_system/") for name in members)
    assert source_count >= 33
    members["review/git-ancestry.txt"] = git("log", "--format=%H %P %s", f"{BASE}..{head}")
    members["review/changed-files-from-baseline.txt"] = git("diff", "--name-status", BASE, head)
    members["review/changed-files-this-audit.txt"] = git("diff", "--name-status", CHECKPOINT, head)
    members["review/cumulative-from-baseline.diff"] = git("diff", "--binary", BASE, head)
    members["review/this-audit.diff"] = git("diff", "--binary", CHECKPOINT, head)
    members["review/tracked-inventory.txt"] = ("\n".join(sorted(members)) + "\n").encode()
    previous_sha = None
    if PREVIOUS.exists():
        previous_sha = sha(PREVIOUS.read_bytes())
    elif TARGET.exists():
        previous_bytes = TARGET.read_bytes()
        PREVIOUS.write_bytes(previous_bytes)
        previous_sha = sha(previous_bytes)
    provenance = {
        "verdict": "BLOCKED / NOT QUALIFIED; audit only, no application correction",
        "head": head,
        "checkpoint": CHECKPOINT,
        "baseline": BASE,
        "branch": "feature/notification-delivery",
        "notification_source_files": source_count,
        "previous_archive_sha256": previous_sha,
        "application_source_changed": False,
        "qualification": {"failed": 17, "passed": 2, "skipped": 0, "xfail": 0},
        "notification_unit_passed": 216,
        "notification_integration_passed": 16,
        "offline_application_passed": 9,
        "locked_distributions_matching": "19/24",
        "passing_after_remediation": "not run; stopped at owner-required decision gate",
    }
    members["review/provenance.json"] = (json.dumps(provenance, indent=2) + "\n").encode()
    members["README_REVIEW.md"] = (
        "# BLOCKED Notification Delivery audit\n\n"
        f"Exact review HEAD: `{head}`. Application checkpoint: `{CHECKPOINT}`.\n\n"
        "Read docs/notifications/NOTIFICATION_FINAL_INDEPENDENT_AUDIT.md, the ND-V remediation "
        "report, and proposed ND-ADR-001. No application fix or passing-after qualification "
        "is claimed. New safety tests intentionally fail: 17 failed, 2 native controls passed. "
        "Existing notification unit/integration: 216/16 passed; offline application: 9 passed. "
        "Strict typing, lint, formatting and pip check passed; exact lock check failed (19/24).\n\n"
        "Full notification source/contracts/ports/services and tests are included. Shared "
        "contracts/clock source and application regression test are included for review; "
        "rerunning the wider offline application test requires the original repository at "
        "the recorded HEAD, including its frozen research modules. Do not install dependencies "
        "or use real credentials/network deliveries to reproduce this audit.\n\n"
        "Reproduce in the existing dedicated CPython 3.14.11 environment with "
        "`python scripts/qualify_notification_gate.py counterexamples` and "
        "`python scripts/qualify_notification_gate.py verification`. Both command groups "
        "are expected to return nonzero at this blocked gate. The raw logs record exact "
        "commands, exit codes and environment paths. Initial harness/import failures are "
        "retained separately and do not establish product qualification.\n\n"
        "Synthetic token/canary strings in fixtures and failing-before logs are deliberately "
        "nonsecret test material. providers/credentials.py is a protocol and synthetic resolver "
        "source file, not a credential data store. No databases, venvs or caches are included.\n\n"
        "SHA256SUMS.txt covers every other archive member; the external .zip.sha256 covers "
        "the whole archive. Git history and cumulative/audit diffs identify exact committed "
        "changes. The previous archive is preserved separately; its hash is in provenance.\n"
    ).encode()
    members["SHA256SUMS.txt"] = "".join(
        f"{sha(content)}  {name}\n" for name, content in sorted(members.items())
    ).encode()
    staging = TARGET.with_suffix(".building.zip")
    with zipfile.ZipFile(staging, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(members.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 26, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content)
    with zipfile.ZipFile(staging) as archive:
        assert archive.testzip() is None
        assert len(archive.namelist()) == len(members)
        for line in archive.read("SHA256SUMS.txt").decode().splitlines():
            digest, name = line.split("  ", 1)
            assert sha(archive.read(name)) == digest
    staging.replace(TARGET)
    digest = sha(TARGET.read_bytes())
    TARGET.with_suffix(".zip.sha256").write_text(f"{digest}  {TARGET.name}\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "head": head,
                "archive": str(TARGET),
                "sha256": digest,
                "members": len(members),
                "notification_source_files": source_count,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
