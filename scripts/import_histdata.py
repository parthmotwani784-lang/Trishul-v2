"""Import local, checksum-pinned XAUUSD monthly archives and validate UTC candles."""

import argparse
import json
from dataclasses import asdict
from datetime import date
from pathlib import Path

from trishul.data_factory.files import atomic_bytes, json_bytes
from trishul.data_factory.histdata import Archive, import_window, validate_day
from trishul.data_factory.store import DatasetStore

PRIVATE = (Path(__file__).resolve().parents[1] / ".foundation").resolve()


def private_path(value: str) -> Path:
    path = Path(value).resolve()
    if path == PRIVATE or not path.is_relative_to(PRIVATE):
        raise argparse.ArgumentTypeError("Use a path under the repository's ignored .foundation")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=private_path, required=True)
    subcommands = parser.add_subparsers(dest="command", required=True)
    importer = subcommands.add_parser("import")
    importer.add_argument("--plan", type=private_path, required=True)
    importer.add_argument("--start", type=date.fromisoformat, required=True)
    importer.add_argument("--stop", type=date.fromisoformat, required=True)
    validator = subcommands.add_parser("validate")
    validator.add_argument("--day", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    store = DatasetStore(args.store)
    if args.command == "import":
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
