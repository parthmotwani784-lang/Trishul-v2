"""Package the corrected offline candidate, exact commits, evidence and manifest."""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

from package_notification_review import BASE, ROOT, git, selected, sha

CHECKPOINT = "f25c96bc51dfd5355e70066eb1434b7989715e73"
TARGET = ROOT / "TRISHUL_V2_Notification_Delivery_Review.zip"
PREVIOUS = ROOT / "TRISHUL_V2_Notification_Delivery_Review.previous-f25c96b.zip"


def main() -> None:
    head = git("rev-parse", "HEAD").decode().strip()
    assert git("branch", "--show-current").decode().strip() == "feature/notification-delivery"
    git("merge-base", "--is-ancestor", CHECKPOINT, head)
    assert not git("diff", "HEAD", "--name-only")
    assert not git("diff", "--cached", "--name-only")
    assert not git(
        "diff", CHECKPOINT, head, "--", "uv.lock", "pyproject.toml", "docs/MASTER_BLUEPRINT.md"
    )
    assert not git(
        "diff",
        CHECKPOINT,
        head,
        "--",
        "tests/qualification/notification_system/test_nd_v_counterexamples.py",
    )
    extras = {
        "scripts/qualify_notification_final.py",
        "scripts/check_notification_installed_wheel.py",
        "scripts/package_notification_final_review.py",
    }
    members = {}
    for name in filter(None, git("ls-files", "-z").decode().split("\0")):
        if not selected(name) and name not in extras:
            continue
        path = ROOT / name
        assert path.resolve().is_relative_to(ROOT)
        assert path.suffix.lower() not in {
            ".db",
            ".sqlite",
            ".sqlite3",
            ".pem",
            ".key",
            ".zip",
            ".pyc",
        }
        members[name] = path.read_bytes()
    assert "src/trishul/notification_system/providers/credentials.py" in members
    assert "src/trishul/notification_system/services/worker_child.py" in members
    final = ROOT / "docs/notifications/evidence/nd-v-final"
    result = (final / "pytest-corrected-full.txt").read_text(encoding="utf-8")
    match = re.search(r"(\d+) passed in", result)
    assert match and "EXIT: 0" in result
    provenance = json.loads((final / "provenance.json").read_text(encoding="utf-8"))
    assert all(item["matches"] for item in provenance["packages"])
    installed_text = (final / "installed-wheel.txt").read_text(encoding="utf-8")
    assert "Exit: 0" in installed_text
    installed, _ = json.JSONDecoder().raw_decode(installed_text.lstrip())
    for relative, digest in installed["source_hashes"].items():
        name = "src/trishul/notification_system/" + Path(relative).as_posix()
        assert sha(members[name]) == digest, (
            "archive source differs from installed-wheel qualification"
        )
    if not PREVIOUS.exists():
        assert (
            sha(TARGET.read_bytes())
            == "151bb7b3e6c9ba82b851e677badb7fb5d98171843457b1afcdaa55d1dce02029"
        )
        PREVIOUS.write_bytes(TARGET.read_bytes())
    review = {
        "head": head,
        "checkpoint": CHECKPOINT,
        "baseline": BASE,
        "verdict": "Corrected Windows synthetic offline candidate; independent owner review required",
        "corrected_full_passed": int(match[1]),
        "application_passed": 9,
        "historical_original_source": "17 failed, 2 passed; unchanged assertions and original 5e7c717 source",
        "locked_distributions": "24/24",
        "notification_source_files": sum(
            name.startswith("src/trishul/notification_system/") for name in members
        ),
        "linux_runtime": "not exercised; gate remains open",
        "operational_dm1_adapter": "not integrated; unsupported resolver transfer fails closed",
        "physical_durability_and_production": "not qualified or authorized",
        "previous_archive_sha256": sha(PREVIOUS.read_bytes()),
    }
    members["review/provenance.json"] = (json.dumps(review, indent=2) + "\n").encode()
    members["review/git-ancestry.txt"] = git("log", "--format=%H %P %s", f"{BASE}..{head}")
    members["review/changed-files-from-baseline.txt"] = git("diff", "--name-status", BASE, head)
    members["review/changed-files-this-remediation.txt"] = git(
        "diff", "--name-status", CHECKPOINT, head
    )
    members["review/cumulative-from-baseline.diff"] = git("diff", "--binary", BASE, head)
    members["review/this-remediation.diff"] = git("diff", "--binary", CHECKPOINT, head)
    members["review/commit-diffs.txt"] = git(
        "log", "--format=fuller", "-p", f"{CHECKPOINT}..{head}"
    )
    members["README_REVIEW.md"] = (
        "# Notification Delivery corrected offline candidate\n\n"
        f"Exact review HEAD: `{head}`. Read docs/notifications/NOTIFICATION_FINAL_QUALIFICATION_MATRIX.md "
        "and NOTIFICATION_WORKER_LIFECYCLE_IMPLEMENTATION_REPORT.md first. Windows synthetic process/"
        "provider/recovery evidence is qualified only to the reported tests. Linux runtime, operational "
        "DM-1 integration, real providers, physical durability and production remain open.\n\n"
        "No live delivery is authorized. No external exactly-once claim. Credentials.py is protocol/"
        "synthetic resolver source, not credential data. Canary/token strings are synthetic. No keys, "
        "databases, environments or historical datasets are included. The installed wheel is identified "
        "by SHA-256 and per-source hashes in raw evidence; binary wheel/build caches are excluded.\n\n"
        "Reproduce using the existing dedicated CPython 3.14.11 environment: "
        "`python scripts/qualify_notification_final.py historical` reproduces the original failing-before "
        "assertions on a disposable git snapshot. `... source` runs corrected equivalents and regressions; "
        "`... wheel` builds/installs locally with --no-index and checks hashes and a real contained child. "
        "These commands never synchronize dependencies automatically. Exact lock synchronization used "
        "preexisting local uv artifacts only; see environment evidence. The historical source run "
        "requires git ancestry; the application regression also requires the recorded full repository, "
        "including its unchanged frozen research modules.\n\n"
        "SHA256SUMS.txt hashes every other member. The external .zip.sha256 hashes the whole archive. "
        "Old audit/report evidence and original counterexamples remain in the package.\n"
    ).encode()
    members["review/inventory.txt"] = ("\n".join(sorted(members)) + "\n").encode()
    members["SHA256SUMS.txt"] = "".join(
        f"{sha(data)}  {name}\n" for name, data in sorted(members.items())
    ).encode()
    staging = TARGET.with_suffix(".building.zip")
    with zipfile.ZipFile(staging, "w", compression=zipfile.ZIP_DEFLATED) as output:
        for name, data in sorted(members.items()):
            item = zipfile.ZipInfo(name, date_time=(2026, 12, 26, 0, 0, 0))
            item.compress_type = zipfile.ZIP_DEFLATED
            output.writestr(item, data)
    with zipfile.ZipFile(staging) as archive:
        assert archive.testzip() is None
        assert len(archive.namelist()) == len(members)
        for line in archive.read("SHA256SUMS.txt").decode().splitlines():
            digest, name = line.split("  ", 1)
            assert sha(archive.read(name)) == digest
    staging.replace(TARGET)
    digest = sha(TARGET.read_bytes())
    TARGET.with_suffix(".zip.sha256").write_text(f"{digest}  {TARGET.name}\n", encoding="utf-8")
    print(json.dumps({**review, "archive_sha256": digest, "members": len(members)}, indent=2))


if __name__ == "__main__":
    main()
