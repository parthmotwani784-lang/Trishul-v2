"""Build and verify a local, uncommitted DM review ZIP from committed inputs."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import zipfile
from pathlib import Path


def git(*arguments: str) -> bytes:
    return subprocess.check_output(["git", *arguments])


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    baseline = "eb60f493d304a03419e8dfd3364adc8162a50f59"
    checkpoint = "3d0f771eb3cea15d329eecfdd846de9d0b8cb8f2"
    head = git("rev-parse", "HEAD").decode().strip()
    assert not git("status", "--porcelain"), "commit review inputs before packaging"
    destination = root / ".foundation" / "dm-authority-review"
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / f"TRISHUL_V2_DM1_DM2_Authority_Closure_{head[:12]}.zip"
    assert not path.exists(), "preserve previous generated archives"
    files: dict[str, bytes] = {}
    roots = ("src/", "tests/", "research/backtesting/", "scripts/", "docs/")
    special = {
        "AGENTS.md",
        "HANDOFF.md",
        "pyproject.toml",
        "uv.lock",
        ".python-version",
        ".gitignore",
    }
    with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", head))) as committed:
        for name in committed.namelist():
            if name.endswith(("/", ".zip")):
                continue
            if (
                name.startswith(roots)
                or name.startswith(("DM1_DM2_", "DASHBOARD_MANAGEMENT_"))
                or name in special
            ):
                files[name] = committed.read(name)
    files["review/REVIEWED_COMMIT.txt"] = (head + "\n").encode()
    files["review/BRANCH.txt"] = git("branch", "--show-current")
    wheel_evidence = (
        root / "docs/qualification/dm-wheel-packaging/accepted-run/wheel-qualification.json"
    )
    qualification = json.loads(wheel_evidence.read_text(encoding="utf-8"))
    wheel = (root / qualification["wheel_path"]).resolve()
    assert wheel.is_relative_to((root / ".foundation").resolve())
    wheel_bytes = wheel.read_bytes()
    assert hashlib.sha256(wheel_bytes).hexdigest() == qualification["wheel_sha256"]
    assert qualification["wheel_sha256"] == qualification["repeat_build_sha256"]
    assert qualification["installed_wheel_tests"] == "2 passed"
    assert qualification["installed_dm_tests"] == "409 passed"
    assert not git(
        "diff",
        qualification["source_commit"],
        head,
        "--",
        "src",
        "tests",
        "pyproject.toml",
        "uv.lock",
        ".python-version",
    ), "runtime source changed after wheel qualification"
    files[f"review/wheels/{wheel.name}"] = wheel_bytes
    files["review/FROZEN_RUNTIME_SOURCE_COMMIT.txt"] = (
        qualification["source_commit"] + "\n"
    ).encode()
    files["review/INSTALLED_WHEEL_QUALIFICATION.json"] = wheel_evidence.read_bytes()
    files["review/BRANCH_COMMIT_INVENTORY.txt"] = git(
        "log", "--reverse", "--format=%H %P %s", f"{baseline}..{head}"
    )
    files["review/CHECKPOINT_CORRECTION.diff"] = git("diff", "--binary", checkpoint, head)
    files["review/CUMULATIVE_BASELINE.diff"] = git("diff", "--binary", baseline, head)
    for commit in git("rev-list", "--reverse", f"{checkpoint}..{head}").decode().splitlines():
        files[f"review/commits/{commit}.diff"] = git("show", "--format=fuller", "--binary", commit)
    files["review/README.txt"] = (
        b"DM-1/DM-2 independent review candidate. No production/phase acceptance.\n"
        b"Exact reviewed Git commit is in REVIEWED_COMMIT.txt. Source is read from Git blobs.\n"
        b"Historical source/provenance reports name their actual tested checkpoints.\n"
        b"Use CPython 3.14.11 and the unchanged uv.lock in an independently authorized environment.\n"
        b"Run scripts/qualify_dm_closure.py LABEL -m pytest tests/unit/configuration tests/unit/credentials -vv.\n"
        b"The actual included wheel passed both unchanged installed-wheel probes and 409 DM tests on CPython 3.14.11.\n"
        b"Frozen runtime source SHA and wheel provenance are recorded separately from the final documentation commit.\n"
        b"P7.7 benchmark harness is deliberately excluded; no performance claims.\n"
        b"SHA256SUMS.txt covers every other ZIP member; outer checksum is a separate sidecar.\n"
    )
    manifest = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    )
    files["SHA256SUMS.txt"] = manifest.encode()
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            archive.writestr(name, data)
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        for row in archive.read("SHA256SUMS.txt").decode().splitlines():
            digest, name = row.split("  ", 1)
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest, name
        assert archive.read("review/REVIEWED_COMMIT.txt").decode().strip() == head
        assert {
            name for name in archive.namelist() if name.startswith("tests/unit/credentials/")
        } >= {
            "tests/unit/credentials/test_dm_r_corrections.py",
            "tests/unit/credentials/test_dm_s_corrections.py",
            "tests/unit/credentials/test_dm_t_closure.py",
            "tests/unit/credentials/test_dm_handover_matrix.py",
        }
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_suffix(".zip.sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    print("reviewed_commit:", head)
    print("archive:", path)
    print("members:", len(files))
    print("sha256:", digest)
    print("manifest_and_archive_verification: passed")


if __name__ == "__main__":
    main()
