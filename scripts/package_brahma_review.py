"""Build and reopen a focused review ZIP, verifying every member against disk."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "TRISHUL_V2_BRAHMA_Implementation_Review.zip"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    results = json.loads((ROOT / "qualification/brahma-independent/results.json").read_text())
    assert results["tests"]["tests"] == 740
    assert all(results["tests"][key] == 0 for key in ("failures", "errors", "skipped"))
    for name, expected in results["source_snapshot"].items():
        assert digest((ROOT / name).read_bytes()) == expected, name
    assert (
        digest(
            (
                ROOT / "qualification/brahma-independent/build-a/trishul_v2-0.1.0-py3-none-any.whl"
            ).read_bytes()
        )
        == results["wheel_sha256"]
    )
    files = set(ROOT.glob("BRAHMA*.md"))
    files.update((ROOT / "src/trishul/brahma").glob("*.py"))
    files.update((ROOT / "tests/unit/brahma").glob("*.py"))
    files.update((ROOT / "qualification/brahma-independent").glob("*.json"))
    files.update((ROOT / "qualification/brahma-independent").glob("*.log"))
    files.update((ROOT / "qualification/brahma-independent").glob("*.xml"))
    for name in (
        "HANDOFF.md",
        "docs/PROJECT_STATUS.md",
        "pyproject.toml",
        "uv.lock",
        ".python-version",
        "scripts/check_boundaries.py",
        "scripts/qualify_brahma_offline.py",
        "scripts/package_brahma_review.py",
        "BRAHMA_DESIGN_REVIEW_SHA256.txt",
        "TRISHUL_V2_BRAHMA_Design_Review.zip",
        "qualification/brahma-independent/build-a/trishul_v2-0.1.0-py3-none-any.whl",
    ):
        files.add(ROOT / name)
    payloads = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in sorted(files)}
    manifest = {
        name: {"sha256": digest(data), "bytes": len(data)} for name, data in payloads.items()
    }
    payloads["REVIEW_MANIFEST.json"] = json.dumps(manifest, indent=2, sort_keys=True).encode()
    with ZipFile(OUTPUT, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(payloads.items()):
            info = ZipInfo(name, date_time=(2026, 12, 27, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, data)
    with ZipFile(OUTPUT) as archive:
        assert archive.testzip() is None
        assert len(archive.namelist()) == len(set(archive.namelist())) == len(payloads)
        assert set(archive.namelist()) == set(payloads)
        for name, data in payloads.items():
            assert archive.read(name) == data
        reopened = json.loads(archive.read("REVIEW_MANIFEST.json"))
        for name, entry in reopened.items():
            assert digest(archive.read(name)) == entry["sha256"]
            assert len(archive.read(name)) == entry["bytes"]
            assert (ROOT / name).read_bytes() == archive.read(name)
    sha = digest(OUTPUT.read_bytes())
    summary = (
        "BRAHMA independent offline implementation review — verified SHA-256 manifest\n"
        f"ZIP SHA-256: {sha}  {OUTPUT.name}\n"
        f"Verified members: {len(payloads)}; CRC and all member hashes/bytes match disk.\n"
        "The ZIP contains REVIEW_MANIFEST.json with every payload hash and size.\n\n"
        + "\n".join(f"{v['sha256']}  {v['bytes']:9d}  {k}" for k, v in sorted(manifest.items()))
        + "\n"
    )
    (ROOT / "BRAHMA_IMPLEMENTATION_REVIEW_SHA256.txt").write_text(summary, encoding="utf-8")
    print(json.dumps({"zip": OUTPUT.name, "sha256": sha, "verified_members": len(payloads)}))


if __name__ == "__main__":
    main()
