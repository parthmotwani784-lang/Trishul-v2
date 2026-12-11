"""Stage the explicitly authorized runtime candidate in a disposable CI checkout."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def replace(path: str, old: str, new: str) -> None:
    target = ROOT / path
    content = target.read_text(encoding="utf-8")
    if content.count(old) != 1:
        raise RuntimeError(f"Unexpected baseline: {path}")
    target.write_text(content.replace(old, new), encoding="utf-8")


def main() -> None:
    replace(".python-version", "3.12.16", "3.14.11")
    replace("pyproject.toml", ">=3.12,<3.13", ">=3.14,<3.15")
    replace("pyproject.toml", "py312", "py314")
    replace("pyproject.toml", 'python_version = "3.12"', 'python_version = "3.14"')
    replace("scripts/wheel_bundle.py", '"py312", "cp312"', '"py314", "cp314"')
    replace("scripts/wheel_bundle.py", "1[01]", "1[0-4]")


if __name__ == "__main__":
    main()
