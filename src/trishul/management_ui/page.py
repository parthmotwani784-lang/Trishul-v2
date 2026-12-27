"""Management workspace markup and responsive stylesheet."""

from trishul.dashboard.theme import THEME_CSS, THEME_OPTIONS

HTML = (
    """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Account management · Trishul V2</title>
<link rel="stylesheet" href="/workspace/theme">
<script src="/workspace/client" defer></script></head>
<body>
<header class="mast"><div><strong>TRISHUL <span>V2</span></strong><small>Account management</small></div>
<div class="mast-actions"><span class="pill">Offline fixture</span>
<label for="theme">Theme</label><select id="theme">"""
    + THEME_OPTIONS
    + """</select>
<button id="logout" hidden>Sign out</button></div></header>
<main>
<div id="notice" role="status" aria-live="polite" hidden></div>
<section id="signin" class="card login" aria-labelledby="login-heading">
<h1 id="login-heading">Sign in to management</h1>
<form id="login"><label>Operator name<input name="name" required autocomplete="username"></label>
<label>Management login secret<input name="secret" type="password" required autocomplete="off"></label>
<button class="primary">Sign in</button></form></section>
<div id="workspace" hidden>
<section class="overview"><div><h1>Account management</h1></div>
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
)

CSS = (
    THEME_CSS
    + """
:root{font:14px/1.5 system-ui,Segoe UI,sans-serif;color:var(--text);background:var(--bg);
--edge:var(--line);--panel:var(--surface)}
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0}button,input,select{font:inherit}button{cursor:pointer}
.mast{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;background:var(--surface);
border-bottom:1px solid var(--edge);padding:10px max(14px,3vw)}
.mast-actions{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.mast-actions label{display:inline;margin:0;color:var(--muted);font-size:12px}
.mast-actions select{width:auto;min-height:34px;padding:4px 7px}
.mast strong{font-size:17px;letter-spacing:.09em}.mast strong span{color:var(--accent)}
.mast small{display:block;color:var(--muted)}.pill{display:inline-block;
border:1px solid var(--line);border-radius:5px;padding:3px 8px;font-size:12px;white-space:nowrap}
.disabled{color:var(--warning);background:var(--warning-bg)}
main{max-width:1280px;margin:auto;padding:18px 22px 36px}
h1{font-size:clamp(23px,3vw,32px);margin:0 0 6px;letter-spacing:-.035em}
h2{font-size:21px;letter-spacing:-.02em;margin:0 0 8px}h3{font-size:16px;margin:17px 0 7px}
p{color:var(--muted);line-height:1.55;margin:0 0 12px}.step-label{color:var(--accent);
font-weight:650;font-size:13px;letter-spacing:.07em;margin-bottom:8px}
.overview{display:flex;justify-content:space-between;align-items:center;gap:18px}
.tabs{display:flex;flex-wrap:wrap;gap:6px;border-bottom:1px solid var(--edge);padding-bottom:10px;margin:10px 0 14px}
.tabs button[aria-pressed=true]{background:var(--selection);color:var(--accent);border-color:var(--accent)}
.layout{display:grid;grid-template-columns:208px minmax(0,1fr);gap:14px;align-items:start}
.card,.rail{min-width:0;border:1px solid var(--edge);background:var(--panel);border-radius:9px;padding:16px}
.login{max-width:500px;margin:40px auto}.rail{padding:12px}
.rail ol{list-style:none;margin:0;padding:0}.rail li{display:flex;align-items:center;gap:10px;
padding:9px 10px;margin:3px 0;color:var(--muted);font-size:14px}
.rail li[aria-current=step]{background:var(--selection);color:var(--accent);border-radius:7px;font-weight:700}
.number{display:inline-grid;place-items:center;min-width:25px;height:25px;border:1px solid var(--line);
border-radius:50%;font-size:12px}.fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
label{display:grid;gap:6px;margin:0 0 15px;font-size:14px;font-weight:600}
input,select{width:100%;border:1px solid var(--line);border-radius:6px;background:var(--subtle);color:var(--text);
min-height:38px;padding:7px 9px}input[readonly]{color:var(--muted)}
button{border:1px solid var(--line);background:var(--raised);color:var(--text);border-radius:6px;
padding:6px 11px;min-height:36px}button:hover:enabled{border-color:var(--accent)}
button[disabled]{cursor:default;opacity:.65}
.primary{background:var(--accent);color:var(--surface);border-color:var(--accent);font-weight:750}
.controls{display:flex;flex-wrap:wrap;gap:10px;border-top:1px solid var(--edge);padding-top:16px;margin-top:20px}
.cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.metric{border:1px solid var(--edge);border-radius:9px;padding:14px}
.metric span{display:block;color:var(--muted);font-size:13px;margin-bottom:5px}
#notice{padding:8px 12px;border:1px solid var(--line);background:var(--selection);border-radius:7px;margin:0 0 12px}
#notice[data-kind=error]{background:var(--danger-bg);border-color:var(--danger)}
dl{display:grid;grid-template-columns:minmax(100px,1fr) 2fr;gap:10px;margin:15px 0}
dt{color:var(--muted)}dd{margin:0;overflow-wrap:anywhere}.record{overflow-wrap:anywhere}
#reauth{max-width:520px;margin-top:20px}.audit{line-height:1.8}
@media(max-width:760px){main{padding:19px 15px}.layout{grid-template-columns:1fr;gap:12px}
.rail li:not([aria-current=step]){display:none}.card{padding:18px}.overview{align-items:start}
.mast{padding:12px 15px}}@media(max-width:440px){.fields,.cards{grid-template-columns:1fr}
.overview{flex-direction:column}.pill{white-space:normal}}
"""
)
