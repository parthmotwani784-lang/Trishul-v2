"""Execute the browser controller with synthetic, deterministic receipts."""

import re
import subprocess
from pathlib import Path

import pytest

from trishul.management_ui.client import JS
from trishul.management_ui.page import HTML


def browser_result(tmp_path: Path, script: str) -> str:
    browser = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
    if not browser.is_file():
        pytest.skip("local Chromium fixture browser unavailable")
    markup = re.sub(r'<script src="[^"]+" defer></script>', "", HTML)
    page = tmp_path / "recovery.html"
    page.write_text(
        markup.replace(
            "</body>", f"<pre id='result'>pending</pre><script>{JS}\n{script}</script></body>"
        ),
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            str(browser),
            "--headless",
            "--disable-gpu",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-sync",
            "--disable-extensions",
            "--no-first-run",
            "--host-resolver-rules=MAP * ~NOTFOUND",
            f"--user-data-dir={tmp_path / 'browser'}",
            "--virtual-time-budget=1800",
            "--dump-dom",
            page.as_uri(),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
        timeout=25,
    )
    match = re.search(r'<pre id="result">([^<]*)</pre>', result.stdout)
    assert match is not None
    return match[1]


def test_config_reconciliation_keeps_unrelated_credential_receipt(tmp_path):
    outcome = browser_result(
        tmp_path,
        """
const acct = "a".repeat(32), cfg = "b".repeat(32), original = "c".repeat(32),
  applicationReceipt = "e".repeat(32);
context = {handle:acct, configuration:{account_number:"000042"}, catalog:{purposes:[]}};
principal = "operator";
detailVisible = true;
configuration = {handle:cfg,state:"application_outcome_unknown",desired_version:1,applied_version:0,etag:'"x"'};
const credential = {account:acct,kind:"credentials",path:"/accounts/"+acct+"/credentials",key:"credential-key",
                    principal:"operator",complete:()=>{}};
stash({identifier:original,phase:"unknown"},credential,credential.complete);
const applying = {account:acct,kind:"application-requests",path:"/configurations/"+cfg+"/application-requests",
                  key:"application-key",principal:"operator",complete:()=>{}};
stash({identifier:applicationReceipt,phase:"unknown"},applying,applying.complete);
window.fetch = async (path) => {
  if (path.endsWith("/reconciliation-requests")) return {status:200,json:async()=>({
    identifier:"d".repeat(32),phase:"recorded",result:{...configuration,state:"applied",applied_version:1}
  })};
  if (path.endsWith("/operations/"+applicationReceipt)) return {status:200,json:async()=>({
    identifier:applicationReceipt,phase:"recorded",result:{state:"applied"}
  })};
  throw Error("unexpected request");
};
render();
Array.from(document.querySelectorAll("button")).find(node=>node.textContent==="Inspect original application").click();
setTimeout(()=>{
  const visible = Array.from(document.querySelectorAll("button")).some(
    node=>node.textContent==="Inspect original credential outcome");
  document.getElementById("result").textContent = configuration.state === "applied" && visible
    && pendingHere().length === 1 ? "preserved" : "cleared";
}, 200);
""",
    )
    assert outcome == "preserved"


def test_lost_response_denied_recovery_expiry_and_reload(tmp_path):
    outcome = browser_result(
        tmp_path,
        """
const acct = "a".repeat(32), cred = "c".repeat(32), config = "b".repeat(32);
const data = {handle:acct,configuration:{account_number:"000042"},catalog:{purposes:[]}};
context=data; principal="operator"; detailVisible=true;
const path="/accounts/"+acct+"/credentials";
const application={account:acct,principal,kind:"application-requests",path:"/configurations/"+config+"/application-requests",
  key:"config-request",complete:()=>{}};
stash({identifier:"e".repeat(32),phase:"unknown"},application,application.complete);
window.fetch=async()=>{throw Error("response lost");};
(async()=>{
  await command(path,{}, {kind:"credentials",recovery:true,complete:()=>{}});
  const ticket=pendingHere().find(item=>item.kind==="credentials");
  if (!ticket || pendingHere().length!==2) return;
  const check=await (async()=>{
    window.fetch=async()=>({status:404,json:async()=>({code:"resource_not_found"})});
    inspect(ticket);
    await new Promise(resolve=>setTimeout(resolve,50));
    if (pendingHere().length!==2) return false;
    const bound={...ticket,id:cred};
    stash({identifier:cred,phase:"unknown"},ticket,ticket.complete);
    window.fetch=async()=>({status:401,json:async()=>({code:"authentication_required"})});
    await recoverCredential(pending.get(locator(bound)));
    if (context || pending.size!==2) return false;
    context=data;
    const exact=pending.get(locator(bound));
    stash({identifier:"f".repeat(32),phase:"recorded"},exact,exact.complete);
    if(pending.size!==2)return false;
    stash({identifier:cred,phase:"recorded"},exact,exact.complete);
    return pendingHere().length===1 && pendingHere()[0].kind==="application-requests"
      && localStorage.length===0 && sessionStorage.length===0;
  })();
  document.getElementById("result").textContent=check?"preserved":"lost";
})();
""",
    )
    assert outcome == "preserved"
