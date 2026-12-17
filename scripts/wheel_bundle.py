"""Prepare or verify the lock-addressed offline wheel bundle."""

import argparse
import hashlib
import json
import platform
import re
import sys
import tomllib
from dataclasses import asdict, dataclass
from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "uv.lock"


@dataclass(frozen=True)
class Wheel:
    project: str
    version: str
    url: str
    sha256: str

    @property
    def filename(self) -> str:
        return urlsplit(self.url).path.rsplit("/", 1)[-1]


def locked_wheels() -> list[Wheel]:
    if platform.machine().lower() not in {"amd64", "x86_64"}:
        raise RuntimeError("Only x86-64 acceptance runners are supported")
    if sys.platform not in {"win32", "linux"}:
        raise RuntimeError("Only Windows and Linux acceptance runners are supported")

    wheels: list[Wheel] = []
    for entry in tomllib.loads(LOCK.read_text(encoding="utf-8"))["package"]:
        if entry["source"] == {"editable": "."}:
            if entry.get("dependencies") != [
                {"name": "aiofiles"},
                {"name": "aiosqlite"},
                {"name": "duckdb"},
                {"name": "pyarrow"},
                {"name": "pydantic"},
                {"name": "tzdata"},
            ]:
                raise RuntimeError(
                    "Direct runtime dependencies differ from the approved lock scope"
                )
            continue
        if entry["source"] != {"registry": "https://pypi.org/simple"}:
            raise RuntimeError(f"Unexpected dependency source for {entry['name']}")
        for artifact in entry["wheels"]:
            url = urlsplit(artifact["url"])
            filename = url.path.rsplit("/", 1)[-1]
            if (
                url.scheme != "https"
                or url.netloc != "files.pythonhosted.org"
                or not re.fullmatch(r"[A-Za-z0-9_.+-]+\.whl", filename)
                or not re.fullmatch(r"sha256:[a-f0-9]{64}", artifact["hash"])
            ):
                raise RuntimeError("Unexpected wheel provenance or filename")
            python_tags, abi_tags, platforms = filename[:-4].rsplit("-", 3)[-3:]
            abis = set(abi_tags.split("."))
            supported_python = any(
                (tag in {"py3", "py314", "cp314"} and bool(abis & {"none", "cp314"}))
                or ("abi3" in abis and re.fullmatch(r"cp3(?:[6-9]|1[0-4])", tag))
                for tag in python_tags.split(".")
            )
            supported_platform = (
                platforms == "any"
                or (sys.platform == "win32" and platforms == "win_amd64")
                or (
                    sys.platform == "linux"
                    and platforms.startswith("manylinux")
                    and platforms.endswith("_x86_64")
                )
            )
            if supported_python and supported_platform:
                wheels.append(
                    Wheel(entry["name"], entry["version"], artifact["url"], artifact["hash"][7:])
                )
    return sorted(wheels, key=lambda wheel: wheel.filename)


def inspect_wheel(wheel: Wheel, path: Path) -> str:
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != wheel.sha256:
        raise RuntimeError(f"Wheel hash mismatch: {wheel.filename}")

    with ZipFile(path) as archive:
        (metadata_file,) = (
            name
            for name in archive.namelist()
            if name.count("/") == 1 and name.endswith(".dist-info/METADATA")
        )
        metadata = BytesParser(policy=policy.default).parsebytes(archive.read(metadata_file))
    name = re.sub(r"[-_.]+", "-", str(metadata["Name"])).lower()
    if name != wheel.project or str(metadata["Version"]) != wheel.version:
        raise RuntimeError(f"Wheel metadata identity mismatch: {wheel.filename}")
    if metadata["License-Expression"]:
        return str(metadata["License-Expression"])
    classifiers = [
        value for value in metadata.get_all("Classifier", []) if value.startswith("License ::")
    ]
    if classifiers:
        return " / ".join(classifiers)
    if metadata["License"]:
        return str(metadata["License"]).splitlines()[0]
    raise RuntimeError(f"No license declaration for review: {wheel.filename}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "verify"))
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    wheels = locked_wheels()
    if not wheels:
        raise RuntimeError("No wheels match this platform")
    wheel_dir = args.bundle / "wheels"
    if args.mode == "prepare":
        wheel_dir.mkdir(parents=True, exist_ok=True)
        for wheel in wheels:
            destination = wheel_dir / wheel.filename
            if not destination.exists():
                with urlopen(wheel.url, timeout=60) as response:
                    if urlsplit(response.geturl()).netloc != "files.pythonhosted.org":
                        raise RuntimeError("Unexpected wheel redirect")
                    data = response.read()
                if hashlib.sha256(data).hexdigest() != wheel.sha256:
                    raise RuntimeError(f"Download hash mismatch: {wheel.filename}")
                destination.write_bytes(data)
    if {path.name for path in wheel_dir.iterdir()} != {wheel.filename for wheel in wheels}:
        raise RuntimeError("Wheel bundle has missing or unreviewed files")
    entries = [
        {
            **asdict(wheel),
            "filename": wheel.filename,
            "license": inspect_wheel(wheel, wheel_dir / wheel.filename),
        }
        for wheel in wheels
    ]
    manifest = (
        json.dumps(
            {"lock_sha256": hashlib.sha256(LOCK.read_bytes()).hexdigest(), "wheels": entries},
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    manifest_path = args.bundle / "wheel-manifest.json"
    if args.mode == "prepare":
        manifest_path.write_text(manifest, encoding="utf-8")
    elif manifest_path.read_text(encoding="utf-8") != manifest:
        raise RuntimeError("Wheel manifest differs from the approved lock and wheel metadata")
    print(f"Verified {len(entries)} wheel hashes and license declarations")
    for entry in entries:
        print(f"{entry['project']} {entry['version']}: {entry['license']}")


if __name__ == "__main__":
    main()
