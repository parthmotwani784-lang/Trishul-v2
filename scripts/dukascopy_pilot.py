"""Explicit operator-only transport for the documented Dukascopy Requester Pays route."""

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

from trishul.data_factory.dukascopy import DUKASCOPY, DailyObject, Transfer, run_pilot

HOST = "cfg-public-proper-wallaby.s3.eu-west-1.amazonaws.com"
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
                "--header",
                "x-amz-request-payer: requester",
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
        response = body.read_bytes() if body.is_file() else b""
        status = int(result.stdout) if result.stdout.isdigit() else 0
        if result.returncode == 0 and status == 200:
            return Transfer("ok", response)
        if status == 404:
            return Transfer("missing", response)
        if 500 <= status < 600 or (not status and result.returncode in {6, 7, 18, 28, 52, 55, 56}):
            return Transfer("transient", response)
        return Transfer("denied", response)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved-private-plan", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    path = args.approved_private_plan.resolve()
    if not args.execute or not path.is_relative_to(PRIVATE.resolve()):
        parser.error("Explicit execution and an ignored private plan are required")

    plan = json.loads(path.read_bytes())
    if (
        not plan.get("confirmed_use_rights_reference")
        or not plan.get("confirmed_attribution_reference")
        or not plan.get("confirmed_requester_pays_account_and_budget_reference")
        or not plan.get("confirmed_instrument_date_coverage_reference")
    ):
        parser.error(
            "Document source rights, attribution, date coverage, and billing approval first"
        )

    items, urls, scales = [], {}, {}
    for entry in plan["objects"]:
        item = DailyObject(entry["symbol"], date.fromisoformat(entry["day"]), entry["max_bytes"])
        verify_url(entry["private_presigned_url"], item)
        items.append(item)
        urls[item.key] = entry["private_presigned_url"]
        if "verified_price_digits" in entry:
            digits = entry["verified_price_digits"]
            if type(digits) is not int or not 0 <= digits <= 18 or not entry.get("scale_reference"):
                parser.error("An explicit, sourced encoding scale is required")
            scales[item.symbol] = digits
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

    journal = run_pilot(
        PRIVATE / "dukascopy-pilot",
        items,
        fetch,
        now=lambda: datetime.now(UTC),
        monotonic=monotonic,
        sleep=sleep,
        mappings=mappings,
    )
    print(json.dumps(journal, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
