"""Management workspace markup and responsive stylesheet."""

HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Account management · Trishul V2</title>
<link rel="stylesheet" href="/workspace/theme">
<script src="/workspace/client" defer></script></head>
<body>
<header class="mast"><div><strong>TRISHUL <span>V2</span></strong><small>Account management</small></div>
<div><span class="pill">Offline fixture</span> <button id="logout" hidden>Sign out</button></div></header>
<main>
<div id="notice" role="status" aria-live="polite" hidden></div>
<section id="signin" class="card login" aria-labelledby="login-heading">
<h1 id="login-heading">Sign in to management</h1>
<form id="login"><label>Operator name<input name="name" required autocomplete="username"></label>
<label>Management login secret<input name="secret" type="password" required autocomplete="off"></label>
<button class="primary">Sign in</button></form></section>
<div id="workspace" hidden>
<section class="overview"><div><p class="context">ACCOUNT WORKSPACE</p><h1>Account setup</h1>
<p>Prepare and review a configuration for your assigned fixture account.</p></div>
<span class="pill disabled">Execution disabled</span></section>
<nav class="tabs" aria-label="Management views"><button id="show-directory" hidden>Accounts</button><button id="show-wizard" aria-pressed="true">Setup wizard</button>
<button id="show-detail" aria-pressed="false">Account detail</button></nav>
<div id="setup" class="layout"><aside class="rail" aria-label="Onboarding steps"><ol id="steps"></ol></aside>
<section id="panel" class="card" aria-live="off"></section></div>
<section id="detail" class="card" hidden aria-labelledby="detail-heading"></section>
<section id="directory" class="card" hidden aria-labelledby="directory-heading"></section>
<section id="reauth" class="card" hidden aria-labelledby="reauth-heading">
<h2 id="reauth-heading">Confirm your session</h2><form id="renew">
<label>Management login secret<input type="password" name="secret" required autocomplete="off"></label>
<button class="primary">Reauthenticate</button> <button type="button" id="cancel-renew">Cancel</button></form></section>
</div>
</main></body></html>"""

CSS = """
:root{color-scheme:dark;font-family:system-ui,sans-serif;color:#ecf2f7;background:#111923;
--muted:#aebdcc;--edge:#344356;--panel:#1a2533;--accent:#8de1d2;--text:#ecf2f7}
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0}button,input,select{font:inherit}button{cursor:pointer}
button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #9bf6e2;outline-offset:3px}
.mast{display:flex;justify-content:space-between;align-items:center;gap:14px;background:#17212e;
border-bottom:1px solid var(--edge);padding:18px max(22px,5vw)}
.mast strong{font-size:17px;letter-spacing:.09em}.mast strong span{color:var(--accent)}
.mast small{display:block;color:var(--muted);margin-top:4px}.pill{display:inline-block;
border:1px solid #3c5367;border-radius:18px;padding:6px 12px;font-size:13px;white-space:nowrap}
.disabled{color:#fff0c4;border-color:#7c6844;background:#342d23}
main{max-width:1160px;margin:auto;padding:30px 28px 48px}
h1{font-size:clamp(28px,4vw,39px);margin:0 0 8px;letter-spacing:-.035em}
h2{font-size:25px;letter-spacing:-.02em;margin:0 0 8px}h3{font-size:17px;margin:22px 0 8px}
p{color:var(--muted);line-height:1.6;margin:0 0 15px}.context,.step-label{color:var(--accent);
font-weight:650;font-size:13px;letter-spacing:.07em;margin-bottom:8px}
.overview{display:flex;justify-content:space-between;align-items:center;gap:18px}
.tabs{display:flex;gap:8px;border-bottom:1px solid var(--edge);padding-bottom:12px;margin:15px 0 22px}
.tabs button[aria-pressed=true]{background:#28423f;color:#d3fff5;border-color:#5c9c92}
.layout{display:grid;grid-template-columns:245px minmax(0,1fr);gap:22px;align-items:start}
.card,.rail{border:1px solid var(--edge);background:var(--panel);border-radius:12px;padding:24px}
.login{max-width:500px;margin:40px auto}.rail{padding:12px}
.rail ol{list-style:none;margin:0;padding:0}.rail li{display:flex;align-items:center;gap:10px;
padding:9px 10px;margin:3px 0;color:var(--muted);font-size:14px}
.rail li[aria-current=step]{background:#283e43;color:#e7fffa;border-radius:7px;font-weight:700}
.number{display:inline-grid;place-items:center;min-width:25px;height:25px;border:1px solid #587181;
border-radius:50%;font-size:12px}.fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
label{display:grid;gap:6px;margin:0 0 15px;font-size:14px;font-weight:600}
input,select{width:100%;border:1px solid #53657b;border-radius:6px;background:#141e2a;color:var(--text);
min-height:42px;padding:9px 11px}input[readonly]{color:var(--muted)}
button{border:1px solid #52677c;background:#243446;color:var(--text);border-radius:7px;
padding:8px 13px;min-height:41px}button[disabled]{cursor:default;opacity:.65}
.primary{background:var(--accent);color:#102723;border-color:var(--accent);font-weight:750}
.controls{display:flex;flex-wrap:wrap;gap:10px;border-top:1px solid var(--edge);padding-top:16px;margin-top:20px}
.cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.metric{border:1px solid var(--edge);border-radius:9px;padding:14px}
.metric span{display:block;color:var(--muted);font-size:13px;margin-bottom:5px}
#notice{padding:10px 14px;border:1px solid #508176;background:#203c3b;border-radius:8px;margin:0 0 18px}
#notice[data-kind=error]{background:#422d30;border-color:#ad7478}
dl{display:grid;grid-template-columns:minmax(100px,1fr) 2fr;gap:10px;margin:15px 0}
dt{color:var(--muted)}dd{margin:0;overflow-wrap:anywhere}.record{overflow-wrap:anywhere}
#reauth{max-width:520px;margin-top:20px}.audit{line-height:1.8}
@media(max-width:760px){main{padding:19px 15px}.layout{grid-template-columns:1fr;gap:12px}
.rail li:not([aria-current=step]){display:none}.card{padding:18px}.overview{align-items:start}
.mast{padding:12px 15px}}@media(max-width:440px){.fields,.cards{grid-template-columns:1fr}
.overview{flex-direction:column}.pill{white-space:normal}}
"""
