"""Import local, checksum-pinned XAUUSD monthly archives and validate UTC candles."""

import argparse
import json
import os
from dataclasses import asdict
from datetime import date
from pathlib import Path

from trishul.data_factory.files import atomic_bytes, json_bytes
from trishul.data_factory.histdata import Archive, import_downloads, import_window, validate_day
from trishul.data_factory.store import DatasetStore

PRIVATE = (Path(__file__).resolve().parents[1] / ".foundation").resolve()
REPOSITORY = PRIVATE.parent


def private_path(value: str) -> Path:
    path = Path(value).resolve()
    if path == PRIVATE or not path.is_relative_to(PRIVATE):
        raise argparse.ArgumentTypeError("Use a path under the repository's ignored .foundation")
    return path


def external_path(value: str) -> Path:
    path = Path(value).expanduser().resolve()
    if (
        path.is_relative_to(REPOSITORY)
        or REPOSITORY.is_relative_to(path)
        or any((parent / ".git").exists() for parent in (path, *path.parents))
    ):
        raise argparse.ArgumentTypeError(
            "Choose a dedicated data directory outside Git repositories"
        )
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    location = parser.add_mutually_exclusive_group()
    location.add_argument("--data-root", type=external_path, help="Permanent data directory")
    location.add_argument("--store", type=private_path, help="Legacy explicit-plan store")
    subcommands = parser.add_subparsers(dest="command", required=True)
    importer = subcommands.add_parser("import")
    importer.add_argument("--plan", type=private_path)
    importer.add_argument("--start", type=date.fromisoformat, default=date(2021, 1, 1))
    importer.add_argument("--stop", type=date.fromisoformat, default=date(2026, 1, 1))
    validator = subcommands.add_parser("validate")
    validator.add_argument("--day", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    root = args.data_root
    if args.store is None and root is None:
        try:
            root = external_path(
                os.environ.get("TRISHUL_MARKET_DATA_ROOT")
                or str(Path.home() / "MarketData" / "TRISHUL-V2")
            )
        except argparse.ArgumentTypeError as error:
            parser.error(str(error))
    if root is not None and (root / "store").resolve() != root / "store":
        parser.error("Use a real store directory inside the market-data root")
    store = DatasetStore(args.store if root is None else root / "store")
    if args.command == "import":
        if root is not None:
            if args.plan is not None:
                parser.error("--plan requires --store; the permanent data root scans inbox")
            report = import_downloads(root, args.start, args.stop)
            print(
                json.dumps(
                    {
                        "data_root": str(root),
                        "missing_archive_months": report["missing_archive_months"],
                        "coverage": str(store.root / f"coverage-{args.start}-{args.stop}.json"),
                    },
                    indent=2,
                )
            )
            return
        if args.plan is None:
            parser.error("--store import requires --plan")
        plan = json.loads(args.plan.read_bytes())
        archives = [
            Archive(
                date.fromisoformat(entry["month"] + "-01"),
                private_path(str(args.plan.parent / entry["path"])),
                entry["sha256"],
            )
            for entry in plan
        ]
        report = import_window(store, archives, args.start, args.stop)
        atomic_bytes(
            store.root / f"coverage-{args.start}-{args.stop}.json",
            json_bytes(report),
        )
    else:
        report, candles = validate_day(store, args.day)
        raw = json.dumps(
            {name: [asdict(bar) for bar in bars] for name, bars in candles.items()},
            default=str,
            sort_keys=True,
        ).encode("utf-8")
        atomic_bytes(store.root / f"candles-{args.day}.json", raw)
        atomic_bytes(store.root / f"validation-{args.day}.json", json_bytes(report))
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
