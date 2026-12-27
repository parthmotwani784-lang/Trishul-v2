"""Drive one disposable Chromium instance against the offline fixture host."""

import base64
import hashlib
import runpy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic, sleep


def main() -> None:
    here = Path(__file__).resolve().parent
    functions = runpy.run_path(str(here / "test_workspace.py"))
    out = Path(sys.argv[1]).resolve()
    frontend = "--frontend" in sys.argv[2:]
    consolidated = frontend or "--consolidated" in sys.argv[2:]
    unified = "--unified" in sys.argv[2:]
    delegates = "--delegates" in sys.argv[2:]
    modules = delegates or "--modules" in sys.argv[2:]
    registered = consolidated or unified or modules or "--registry" in sys.argv[2:]
    out.mkdir(parents=True, exist_ok=True)
    browser = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
    if not browser.is_file():
        browser = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
    openssl = shutil.which("openssl") or "C:/Program Files/Git/usr/bin/openssl.exe"
    with tempfile.TemporaryDirectory(prefix="trishul-dm4-browser-") as temporary:
        folder = Path(temporary)
        cert, key = functions["issue_tls"](folder)
        pub = subprocess.check_output([openssl, "x509", "-in", str(cert), "-pubkey", "-noout"])
        der = subprocess.check_output([openssl, "pkey", "-pubin", "-outform", "DER"], input=pub)
        pin = base64.b64encode(hashlib.sha256(der).digest()).decode("ascii")
        profile = folder / "profile"
        host_context = (
            runpy.run_path(str(here / "test_dm8_consolidated.py"))["consolidated_host"](
                cert, key, cert
            )
            if consolidated
            else runpy.run_path(str(here / "test_unified.py"))["unified_host"](cert, key, cert)
            if unified
            else functions["host"](
                cert, key, cert, registered=registered, modules=modules, delegates=delegates
            )
        )
        with host_context as (port, _):
            chrome = subprocess.Popen(
                [
                    str(browser),
                    "--headless",
                    "--disable-gpu",
                    "--disable-background-networking",
                    "--disable-component-update",
                    "--disable-sync",
                    "--no-first-run",
                    "--disable-default-apps",
                    "--no-proxy-server",
                    "--disable-extensions",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                    f"--ignore-certificate-errors-spki-list={pin}",
                    "--remote-debugging-address=127.0.0.1",
                    "--remote-debugging-port=0",
                    f"--user-data-dir={profile}",
                    "--window-size=1200,1200" if registered else "--window-size=1200,1000",
                    "about:blank",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                ready = profile / "DevToolsActivePort"
                deadline = monotonic() + 12
                while not ready.is_file() and chrome.poll() is None and monotonic() < deadline:
                    sleep(0.1)
                debug = ready.read_text().splitlines()[0]
                script = (here / "browser_review.ps1").read_text(encoding="utf-8")
                quoted = str(out).replace("'", "''")
                command = (
                    "& {\n" + script + f"\n}} -DebugPort {int(debug)} -FixturePort {port}"
                    f" -Output '{quoted}' -Login '{functions['LOGIN']}'"
                    + (
                        " -Registry -Consolidated"
                        if consolidated
                        else " -Unified"
                        if unified
                        else " -Delegates"
                        if delegates
                        else " -Modules"
                        if modules
                        else " -Registry"
                        if registered
                        else ""
                    )
                    + (" -Frontend" if frontend else "")
                )
                result = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", command],
                    check=False,
                    timeout=90,
                )
                if result.returncode:
                    raise SystemExit(result.returncode)
            finally:
                try:
                    chrome.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    chrome.terminate()
                    chrome.wait(timeout=10)


if __name__ == "__main__":
    main()
