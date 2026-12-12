"""Operator-only transport for a rights-verified Dukascopy pilot."""

import argparse
import json
import re
import shutil
import subprocess
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit

from trishul.data_factory.dukascopy import (
    DUKASCOPY,
    DailyObject,
    HourlyObject,
    Transfer,
    hourly_coverage,
    run_pilot,
)

HOST = "cfg-public-proper-wallaby.s3.eu-west-1.amazonaws.com"
LEGACY_HTTPS = "https://datafeed.dukascopy.com/datafeed"
PRIVATE = Path(__file__).resolve().parents[1] / ".foundation"


def verify_url(url: str, item: DailyObject) -> None:
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    if (
        parsed.scheme != "https"
        or parsed.netloc != HOST
        or parsed.path != f"/{item.key}"
        or parsed.fragment
        or not re.fullmatch(r"[!-~]+", url)
        or any(char in url for char in ('"', "\\"))
        or not re.fullmatch(r"[0-9a-f]{64}", query.get("X-Amz-Signature", [""])[0])
        or "x-amz-request-payer" not in query.get("X-Amz-SignedHeaders", [""])[0].split(";")
    ):
        raise ValueError("Only a presigned exact Dukascopy archive URL is supported")


def curl_fetch(curl: str, url: str, item: DailyObject, timeout: float) -> Transfer:
    headers = (
        [] if isinstance(item, HourlyObject) else ["--header", "x-amz-request-payer: requester"]
    )
    with TemporaryDirectory(dir=PRIVATE) as folder:
        body = Path(folder) / "body"
        result = subprocess.run(
            [
                curl,
                "--disable",
                "--config",
                "-",
                "--proto",
                "=https",
                "--globoff",
                "--silent",
                "--fail",
                *headers,
                "--max-time",
                str(timeout),
                "--max-filesize",
                str(item.max_bytes),
                "--output",
                str(body),
                "--write-out",
                "%{http_code}",
            ],
            input=f'url = "{url}"\n',
            capture_output=True,
            encoding="ascii",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        # Never print curl stderr or the private plan.
        if result.returncode == 63 or (body.is_file() and body.stat().st_size > item.max_bytes):
            return Transfer("over-limit", b"")
        response = body.read_bytes() if body.is_file() else b""
        status = int(result.stdout) if result.stdout.isdigit() else 0
        if result.returncode == 0 and status == 200 and response:
            return Transfer("ok", response)
        if status == 404:
            return Transfer("missing", response)
        if status in {500, 502, 504} or (
            status in {0, 200} and result.returncode in {6, 7, 18, 28, 52, 55, 56}
        ):
            return Transfer("transient", response)
        return Transfer("denied", response)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved-private-plan", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--requester-pays", action="store_true", help="Explicitly select daily S3")
    args = parser.parse_args()
    path = args.approved_private_plan.resolve()
    if not args.execute or not path.is_relative_to(PRIVATE.resolve()):
        parser.error("Explicit execution and an ignored private plan are required")

    try:
        plan = json.loads(path.read_bytes())
        if not isinstance(plan, dict):
            raise ValueError("Expected a private plan")
        items, urls, scales = prepare_plan(plan, requester_pays=args.requester_pays)
    except KeyError, OSError, TypeError, ValueError:
        parser.error("The private plan is invalid or lacks verified access, rights or metadata")
    mappings = tuple(
        replace(
            mapping, encoded_price_digits=scales.get(mapping.symbol, mapping.encoded_price_digits)
        )
        for mapping in DUKASCOPY
    )

    curl = shutil.which("curl")
    if curl is None:
        parser.error("An installed curl 8.4 or newer is required")
    version = subprocess.check_output([curl, "--disable", "--version"], text=True)
    match = re.match(r"curl ([0-9]+)\.([0-9]+)\.", version)
    if not match or tuple(map(int, match.groups())) < (8, 4):
        parser.error("curl 8.4 or newer is required for a streaming size cap")

    def fetch(item: DailyObject, *, timeout: float) -> Transfer:
        try:
            return curl_fetch(curl, urls[item.key], item, timeout)
        except subprocess.TimeoutExpired:
            # The persisted reservation covers this attempt even if its body byte count is unknown.
            raise TimeoutError("Pilot request deadline reached") from None

    root = PRIVATE / "dukascopy-pilot"
    journal = run_pilot(
        root,
        items,
        fetch,
        now=lambda: datetime.now(UTC),
        monotonic=monotonic,
        sleep=sleep,
        mappings=mappings,
    )
    if not args.requester_pays:
        journal["hourly_coverage"] = {
            item.symbol: hourly_coverage(root, item.symbol, item.day)
            for item in items
            if isinstance(item, HourlyObject) and item.hour == 0
        }
    print(json.dumps(journal, sort_keys=True, indent=2))


def prepare_plan(
    plan: dict[str, object], *, requester_pays: bool
) -> tuple[list[DailyObject], dict[str, str], dict[str, int]]:
    required = (
        "confirmed_use_rights_reference",
        "confirmed_attribution_reference",
        "confirmed_instrument_date_coverage_reference",
        "confirmed_requester_pays_account_and_budget_reference"
        if requester_pays
        else "confirmed_https_access_reference",
    )
    for field in required:
        evidence = plan.get(field)
        if not isinstance(evidence, str) or not evidence.strip():
            raise ValueError("Required evidence is missing")

    items: list[DailyObject] = []
    urls: dict[str, str] = {}
    scales: dict[str, int] = {}
    entries = plan["objects"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 4:
        raise ValueError("One day per selected instrument is required")
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Invalid instrument entry")
        symbol, day = entry["symbol"], date.fromisoformat(entry["day"])
        digits, reference = entry.get("verified_price_digits"), entry.get("scale_reference")
        if not requester_pays or digits is not None:
            if (
                type(digits) is not int
                or not 0 <= digits <= 18
                or not isinstance(reference, str)
                or not reference.strip()
            ):
                raise ValueError("A source-verified price scale is required")
            scales[symbol] = digits
        if requester_pays:
            item = DailyObject(symbol, day, entry["max_bytes"])
            verify_url(entry["private_presigned_url"], item)
            items.append(item)
            urls[item.key] = entry["private_presigned_url"]
        else:
            for hour in range(24):
                hourly = HourlyObject(symbol, day, entry["max_hour_bytes"], hour)
                items.append(hourly)
                urls[hourly.key] = f"{LEGACY_HTTPS}/{hourly.key}"
    return items, urls, scales


if __name__ == "__main__":
    main()
