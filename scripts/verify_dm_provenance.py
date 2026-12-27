"""Read-only interpreter, lock, import and branch provenance checks."""

from __future__ import annotations

import ast
import hashlib
import importlib
import importlib.metadata
import platform
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path


def git(*arguments: str) -> str:
    return subprocess.check_output(["git", *arguments], text=True).strip()


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    baseline = "eb60f493d304a03419e8dfd3364adc8162a50f59"
    checkpoint = "3d0f771eb3cea15d329eecfdd846de9d0b8cb8f2"
    print("implementation:", platform.python_implementation())
    print("version:", sys.version)
    print("executable:", sys.executable)
    print("base_prefix:", sys.base_prefix)
    assert platform.python_implementation() == "CPython"
    assert sys.version_info[:3] == (3, 14, 11)
    print("branch:", git("branch", "--show-current"))
    print("HEAD:", git("rev-parse", "HEAD"))
    assert git("branch", "--show-current") == "feature/dashboard-configuration-management"
    for ancestor in (baseline, checkpoint):
        subprocess.run(["git", "merge-base", "--is-ancestor", ancestor, "HEAD"], check=True)
        print("verified ancestor:", ancestor)
    for module in (
        "trishul.configuration.store",
        "trishul.configuration.lifecycle",
        "trishul.contracts.config_management",
        "trishul.contracts.credential",
        "trishul.credentials.synthetic",
        "trishul.credentials.persistence",
        "research_factory",
    ):
        imported = importlib.import_module(module)
        path = Path(imported.__file__).resolve()
        print("import:", module, path)
        assert path.is_relative_to(root)
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    pins = {
        package["name"].lower().replace("_", "-"): package["version"] for package in lock["package"]
    }
    for dist in sorted(importlib.metadata.distributions(), key=lambda d: d.metadata["Name"]):
        name = dist.metadata["Name"].lower().replace("_", "-")
        print(
            "distribution:",
            name,
            dist.version,
            "locked" if pins.get(name) == dist.version else "not-in-lock",
        )
        if name not in {"pip"}:
            assert pins.get(name) == dist.version, (name, dist.version, pins.get(name))
    for name in ("pyproject.toml", "uv.lock", ".python-version"):
        content = (root / name).read_bytes()
        print("sha256:", name, hashlib.sha256(content).hexdigest())
        assert not git("diff", baseline, "--", name)
    source_paths = git("diff", "--name-only", baseline, "--", "src").splitlines()
    assert all(
        path.startswith(("src/trishul/configuration/", "src/trishul/credentials/"))
        or path
        in {"src/trishul/contracts/credential.py", "src/trishul/contracts/config_management.py"}
        for path in source_paths
    )
    print("source scope: only DM source and its two contracts differ from baseline")
    preserved = 0
    for relative in git(
        "ls-tree",
        "-r",
        "--name-only",
        checkpoint,
        "tests/unit/configuration",
        "tests/unit/credentials",
    ).splitlines():
        if not relative.endswith(".py"):
            continue
        previous = ast.parse(git("show", f"{checkpoint}:{relative}"))
        current = ast.parse((root / relative).read_text(encoding="utf-8"))
        for function in previous.body:
            if not isinstance(function, ast.FunctionDef):
                continue
            counterpart = next(
                n
                for n in current.body
                if isinstance(n, ast.FunctionDef) and n.name == function.name
            )
            old_assertions = [
                ast.dump(n, include_attributes=False)
                for n in ast.walk(function)
                if isinstance(n, ast.Assert)
            ]
            new_assertions = [
                ast.dump(n, include_attributes=False)
                for n in ast.walk(counterpart)
                if isinstance(n, ast.Assert)
            ]
            for assertion in old_assertions:
                assert assertion in new_assertions, (relative, function.name, assertion)
                preserved += 1
    print("unchanged original regression assertions:", preserved)
    prior_zip = root / "TRISHUL_V2_DM1_DM2_Implementation_Review.zip"
    with zipfile.ZipFile(prior_zip) as archive:
        for filename in ("test_dm_r_corrections.py", "test_dm_s_corrections.py"):
            relative = f"tests/unit/credentials/{filename}"
            candidates = [name for name in archive.namelist() if name.endswith(relative)]
            local = (root / relative).read_bytes().replace(b"\r\n", b"\n")
            print(
                "inherited ignored test:",
                relative,
                "sha256-lf:",
                hashlib.sha256(local).hexdigest(),
                "prior-zip-members:",
                candidates,
            )
            if candidates:
                archived = archive.read(candidates[0]).replace(b"\r\n", b"\n")
                print("prior ZIP source matches:", archived == local)
                assert ast.dump(ast.parse(archived)) == ast.dump(ast.parse(local))
    isolated_code = (
        "import sys; import trishul.configuration.store as s; print(sys.version); print(s.__file__)"
    )
    print(
        "isolated editable import:\n",
        subprocess.check_output([sys.executable, "-I", "-c", isolated_code], text=True),
    )
    print(
        "branch-specific inventory:\n",
        git("log", "--reverse", "--format=%H %P %s", f"{baseline}..HEAD"),
    )
    print("working tree:\n", git("status", "--short"))


if __name__ == "__main__":
    main()
