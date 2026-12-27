"""Build and independently re-read the bounded local VISHNU review package."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "cfe0303"
RESUME_BASELINE = "40426da"
NAME = "TRISHUL_V2_VISHNU_Independent_Review.zip"
EVIDENCE = ROOT / "evidence/independent-review"


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL)


def digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def verify(path: Path, *, compare_files: bool) -> int:
    with ZipFile(path) as archive:
        names = archive.namelist()
        assert len(names) == len(set(names)), "duplicate ZIP members"
        for name in names:
            member = PurePosixPath(name)
            assert not member.is_absolute() and ".." not in member.parts and "\\" not in name
        manifest = json.loads(archive.read("REVIEW_MANIFEST.json"))
        assert set(names) == set(manifest) | {"REVIEW_MANIFEST.json"}
        for name, expected in manifest.items():
            payload = archive.read(name)
            assert {"sha256": digest(payload), "bytes": len(payload)} == expected, name
            if compare_files and not name.startswith("artifacts/"):
                assert (ROOT / name).read_bytes() == payload, name
        assert archive.testzip() is None
    return len(names)


assert git("branch", "--show-current").decode().strip() == "feature/vishnu-strategy-qualification"
assert not git(
    "diff",
    BASELINE,
    "--",
    ".python-version",
    "pyproject.toml",
    "uv.lock",
    "research/backtesting",
    "src/night_backtester",
    "src/trishul",
), "protected scope changed"
scope = {
    "baseline": git("rev-parse", BASELINE).decode().strip(),
    "resume_baseline": git("rev-parse", RESUME_BASELINE).decode().strip(),
    "implementation_commit": git("rev-parse", "HEAD").decode().strip(),
    "frozen_commit": git("rev-parse", "16150c3").decode().strip(),
    "changed_paths": sorted(
        set(git("diff", "--name-only", BASELINE).decode().splitlines())
        | set(git("ls-files", "--others", "--exclude-standard").decode().splitlines())
    ),
    "protected_paths_unchanged": True,
    "runtime_evidence": "qualification.json and adjacent executed-command logs",
    "scope_evidence": "Git source comparison, not physical durability or real-market proof",
}
(EVIDENCE / "review-scope.json").write_text(
    json.dumps(scope, indent=2, sort_keys=True) + "\n", encoding="utf-8"
)
(EVIDENCE / "review.patch").write_bytes(
    git(
        "diff",
        "--binary",
        BASELINE,
        "--",
        "src/vishnu",
        "tests/vishnu",
        "scripts/pin_vishnu_engine.py",
        "scripts/qualify_vishnu.py",
        "scripts/vishnu_environment.py",
        "scripts/package_vishnu_review.py",
    )
)

for line in (ROOT / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
    expected, name = line.split("  ", 1)
    assert digest((ROOT / name).read_bytes()) == expected, name

paths = set(ROOT.glob("VISHNU_*.md"))
paths.update(
    ROOT / name
    for name in (
        "HANDOFF.md",
        "AGENTS.md",
        ".python-version",
        ".gitignore",
        "pyproject.toml",
        "uv.lock",
        "mypy.ini",
        "SHA256SUMS",
        "docs/MASTER_BLUEPRINT.md",
        "docs/ROADMAP.md",
        "docs/PROJECT_STATUS.md",
        "docs/ARCHITECTURE_DECISIONS.md",
        "docs/MIGRATION_POLICY.md",
    )
)
for directory in ("src/vishnu", "tests/vishnu"):
    paths.update((ROOT / directory).rglob("*.py"))
paths.update(
    ROOT / "scripts" / name
    for name in (
        "pin_vishnu_engine.py",
        "qualify_vishnu.py",
        "vishnu_environment.py",
        "package_vishnu_review.py",
    )
)
paths.update(path for path in EVIDENCE.iterdir() if path.is_file())
paths.update(
    ROOT / "evidence" / name for name in ("independent-before.txt", "independent-after-initial.txt")
)
members = {path.relative_to(ROOT).as_posix(): path.read_bytes() for path in paths}
wheel = ROOT / ".foundation/vishnu-wheel-one/trishul_v2-0.1.0-py3-none-any.whl"
wheel_bytes = wheel.read_bytes()
assert digest(wheel_bytes) == (EVIDENCE / "wheel-sha256.txt").read_text().strip()
members["artifacts/" + wheel.name] = wheel_bytes
manifest = {
    name: {"bytes": len(payload), "sha256": digest(payload)}
    for name, payload in sorted(members.items())
}
members["REVIEW_MANIFEST.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
package = ROOT / NAME
with ZipFile(package, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
    for name, payload in sorted(members.items()):
        info = ZipInfo(name, (2026, 12, 27, 0, 0, 0))
        info.compress_type = ZIP_DEFLATED
        info.external_attr = 0o100644 << 16
        archive.writestr(info, payload)
count = verify(package, compare_files=True)
package_digest = digest(package.read_bytes())
sidecar = ROOT / (NAME + ".sha256")
sidecar.write_text(f"{package_digest}  {NAME}\n", encoding="utf-8")
assert sidecar.read_text().split("  ", 1)[0] == digest(package.read_bytes())
verification = {
    "package": NAME,
    "sha256": package_digest,
    "verified_members": count,
    "bytes": package.stat().st_size,
    "implementation_commit": scope["implementation_commit"],
    "member_hashes_lengths_crc_safe_paths": "passed",
    "selected_worktree_bytes": "passed",
    "qualified_wheel_hash": "passed",
    "protected_scope": "unchanged",
}
(ROOT / (NAME + ".verification.json")).write_text(
    json.dumps(verification, indent=2) + "\n", encoding="utf-8"
)
print(json.dumps(verification, indent=2))
