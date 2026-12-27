"""Self-contained, same-origin browser client. No external scripts or storage."""

JS = r"""
"use strict";
const base = "/management/v1";
const $ = id => document.getElementById(id);
const themePicker = $("theme");
themePicker.addEventListener("change", () => {
  document.documentElement.dataset.theme = themePicker.value;
});
const steps = ["Platform & account type", "Account identity", "Credentials", "Validation",
  "Verification", "Prop-firm rules", "Strategy compatibility", "Execution permissions", "Review & save"];
const purposes = {trading_password:"Trading password", investor_password:"Investor password",
  api_key:"API key", api_secret:"API secret", access_token:"Access token", certificate:"Certificate"};
const stageActions = {
  draft:[["validation-requests","Validate saved version"]],
  validated:[["approval-requests","Request approval"]],
  awaiting_approval:[["approvals","Approve","approve"],["approvals","Reject","reject"]],
  approved:[["application-requests","Apply approved version"]],
  applying:[["reconciliation-requests","Inspect original application"]],
  application_outcome_unknown:[["reconciliation-requests","Inspect original application"]]
};
const actionScope = {"validation-requests":"config:validate", "approval-requests":"config:request_approval",
  approvals:"config:approve", "application-requests":"config:apply",
  "reconciliation-requests":"config:reconcile"};
const states = {draft:"Draft", validated:"Validated", awaiting_approval:"Awaiting approval",
  approved:"Approved", applying:"Applying", applied:"Applied", rejected:"Rejected", superseded:"Superseded",
  application_outcome_unknown:"Application outcome unknown", application_failed:"Application failed"};
const errors = {authentication_required:"Sign in again. Use the original receipt to check any pending request.",
  recent_authentication_required:"Reauthenticate, then review the current version before continuing.",
  reauthentication_required:"Reauthenticate, then review the current version before continuing.",
  resource_not_found:"The requested resource is unavailable to this session.",
  stale_resource:"The version changed. Refresh the detail before making another decision.",
  capability_unavailable:"This capability is unavailable in the offline workspace.",
  credential_reference_unusable:"The referenced credential cannot be used.",
  operation_held:"An earlier operation is held. Inspect its original receipt.",
  account_identity_or_alias_conflict:"That identity or normalized alias is already reserved.",
  registered_identity_mismatch:"The draft does not match the registered identity and current alias.",
  invalid_fixture_catalog_combination:"The registered fields do not match the synthetic platform catalog.",
  credential_binding_conflict:"A credential is already associated for that version and purpose.",
  account_revision_held:"Only an applied configuration with a resolved outcome can be revised.",
  stale_version:"The desired version changed. Refresh before making another decision.",
  fixture_identity_mismatch:"The entered identity does not match the assigned fixture account.",
  invalid_input:"Check the required fields and try again.",
  authentication_limit:"Sign-in is temporarily limited."};
let csrf = "", context = null, principal = "", activeStep = 0, alias = "", profileConfirmed = false;
let checked = false, verification = "", configuration = null, receipt = null, busy = false;
let savedAlias = "";
const pending = new Map();
let createAttempted = false, detailVisible = false, authGeneration = 0;
let firmMode = "unassigned", overridePreview = "";
const credentials = new Map();
const rotations = new Map();
let registryMode = false, directoryVisible = false, canRegister = false;
function accountAllows(scope) { return !registryMode || (context?.scopes || []).includes(scope); }
function credentialAllows(purpose, scope) {
  return !registryMode || (context?.credential_scopes?.[purpose] || []).includes(scope);
}
let directory = {items:[],next:null}, directorySearch = "";
let enrollment = null, registrationLocator = null, registrationReceipt = null, associations = [];

function say(message, error = false) {
  $("notice").hidden = !message;
  $("notice").dataset.kind = error ? "error" : "info";
  $("notice").textContent = message;
}
function node(tag, text, parent) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (parent) parent.append(item);
  return item;
}
function button(parent, text, click, primary = false, disabled = false) {
  const item = node("button", text, parent);
  item.type = "button"; item.disabled = disabled;
  if (primary) item.className = "primary";
  item.addEventListener("click", click);
  return item;
}
function input(parent, label, value = "", type = "text") {
  const wrap = node("label", label, parent);
  const field = node("input", undefined, wrap);
  field.type = type; field.value = value; field.autocomplete = "off";
  return field;
}
function select(parent, label, choices, value = "") {
  const field = node("select", undefined, node("label", label, parent));
  for (const [id, labelText] of choices) {
    const option = node("option", labelText, field); option.value = id;
  }
  field.value = value;
  return field;
}
function values(parent, rows) {
  const list = node("dl", undefined, parent);
  for (const [label, value] of rows) {
    node("dt", label, list); node("dd", value, list);
  }
}
function mask(value) { return value ? "••••" + value.slice(-2) : "—"; }
function version(value) { return value > 0 ? "v" + value : "None confirmed"; }
function validHandle(value) { return typeof value === "string" && /^[a-f0-9]{32}$/.test(value); }
function clearSecrets() { for (const field of document.querySelectorAll('input[type=password]')) field.value = ""; }
function signedOut(message) {
  ++authGeneration;
  clearSecrets(); csrf = ""; context = null; $("workspace").hidden = true;
  $("signin").hidden = false; $("logout").hidden = true;
  $("reauth").hidden = true; $("panel").replaceChildren(); $("detail").replaceChildren();
  say(message); $("login").elements.name.focus();
}
async function request(path, body, {key, etag} = {}) {
  const headers = {Accept:"application/json"};
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    headers["X-Trishul-CSRF"] = csrf;
  }
  if (key) headers["Idempotency-Key"] = key;
  if (etag) headers["If-Match"] = etag;
  const response = await fetch(path.startsWith("/workspace/") ? path : base + path, {
    method:body === undefined ? "GET" : "POST", headers, credentials:"same-origin",
    redirect:"error", cache:"no-store", body:body === undefined ? undefined : JSON.stringify(body)
  });
  return {status:response.status, data:response.status === 204 ? {} : await response.json()};
}
function report(result) {
  const {status, data} = result;
  if (status === 401 && (data.code === "authentication_required" || !data.code)) {
    signedOut(errors.authentication_required);
  } else if (status >= 400) {
    say(errors[data.code] || errors[data.result?.code] || "The server did not accept the request.", true);
    if (data.code === "reauthentication_required") {
      $("reauth").hidden = false; $("renew").elements.secret.focus();
    }
  }
}
function useAccount(data, step = 0) {
  context = data;
  activeStep = step;
  alias = data.alias;
  savedAlias = data.alias;
  configuration = data.current || null;
  associations = data.associations || [];
  credentials.clear(); rotations.clear(); verification = ""; audit = null; receipt = null;
  for (const binding of associations) {
    credentials.set(binding.handle,{purpose:binding.purpose,status:"Associated with desired version",
      version:binding.version});
  }
  createAttempted = !!configuration; checked = false; enrollment = null;
  profileConfirmed = true; directoryVisible = false; detailVisible = false;
}
async function openAccount(handle, step = 0) {
  const detail = await request("/workspace/accounts/" + handle);
  if (detail.status === 200) useAccount(detail.data, step);
  else report(detail);
}
async function searchAccounts(reset = true) {
  if (busy) return;
  busy = true;
  try {
    const result = await request("/workspace/directory",{
      search:directorySearch,after:reset ? null : directory.next,limit:20
    });
    if (result.status === 200) {
      directory = {items:reset ? result.data.items : directory.items.concat(result.data.items),next:result.data.next};
    } else report(result);
  } catch { say("Directory read unavailable. Try the read again.",true); }
  finally { busy = false; render(); }
}
function directoryPanel() {
  const panel = $("directory"); panel.replaceChildren();
  const heading = node("h2","Registered accounts",panel); heading.id = "directory-heading";
  node("p","Accounts appear here after the offline registry commits identity and ownership.",panel);
  const actions = node("div",undefined,panel); actions.className = "controls";
  button(actions,"New offline account",()=>{
    if (registrationLocator?.input) {
      enrollment = registrationLocator.input;
      activeStep = 1;
    } else if (registrationLocator) {
      say("Resolve or clear the manually entered receipt locator before starting an account.",true);
      return;
    } else {
      enrollment = {platform:"",broker:"fixture-broker",server:"fixture-server",account_type:"evaluation",
        alias:"",account_number:"",login_id:"",currency:"USD"};
      activeStep = 0;
    }
    detailVisible = false; directoryVisible = false; render(); $("step-title").focus();
  },true,busy || !canRegister);
  const form = node("form",undefined,panel);
  const query = input(form,"Search aliases",directorySearch); query.maxLength = 64;
  node("button","Search",form).disabled = busy;
  form.addEventListener("submit",event=> {event.preventDefault();directorySearch=query.value;searchAccounts();});
  const recovery = node("form",undefined,panel);
  const key = input(recovery,"Known registration request key",registrationLocator?.key || "");
  key.required=true;key.pattern="[a-f0-9\\-]{36}";key.readOnly=!!registrationLocator;
  node("button","Read original registration receipt",recovery).disabled=busy || !canRegister;
  recovery.addEventListener("submit",event=>{
    event.preventDefault();
    if(!registrationLocator) registrationLocator={key:key.value,principal,input:null};
    registerAccount(registrationLocator.input,true);
  });
  if(registrationLocator && !registrationLocator.input)
    button(panel,"Clear entered receipt locator",()=>{registrationLocator=null;render();},false,busy);
  if (!directory.items.length) node("p","No registered accounts match this view.",panel);
  for (const item of directory.items) {
    const row = node("div",undefined,panel); row.className = "controls";
    const open = button(row,item.alias,async()=>{
      if (busy) return;
      busy = true;
      try { await openAccount(item.handle); detailVisible = true; }
      catch { say("Could not open the account.",true); }
      finally { busy=false;render();$("detail-heading")?.focus(); }
    },false,busy);
    open.setAttribute("aria-label","Open account " + item.alias);
    node("span",item.account_type + " · Execution disabled",row);
  }
  if (directory.next) button(panel,"Load more accounts",()=>searchAccounts(false),false,busy);
}
function enrollmentPlatform(panel) {
  const fields = node("div",undefined,panel); fields.className = "fields";
  const choices = [["","Select a platform"],["fixture-terminal","Terminal fixture"],["fixture-api","API fixture"]];
  const platform = select(fields,"Platform",choices,enrollment.platform);
  input(fields,"Broker",enrollment.broker).readOnly = true;
  input(fields,"Server",enrollment.server).readOnly = true;
  const type = select(fields,"Account type",[]);
  const types = () => {
    const available = platform.value === "fixture-api" ? ["personal"] :
      platform.value === "fixture-terminal" ? ["evaluation","investor"] : [];
    type.replaceChildren();
    for (const option of available) node("option",option,type).value = option;
    if (available.includes(enrollment.account_type)) type.value = enrollment.account_type;
    type.disabled = !available.length;
  };
  types();
  platform.addEventListener("change",()=>{
    enrollment.platform=platform.value; enrollment.login_id=""; types(); next.disabled=!platform.value;
  });
  const next = button(panel,"Continue",()=>{
    enrollment.platform=platform.value; enrollment.account_type=type.value; move(1);
  },true,!platform.value);
}
async function registerAccount(input, recovering = false) {
  if (busy || (registrationLocator && !recovering)) return;
  const ticket = registrationLocator || {key:crypto.randomUUID(),input,principal};
  if (ticket.principal!==principal) return;
  registrationLocator = ticket;
  busy = true; render();
  try {
    const result = recovering
      ? await request("/workspace/registration/" + ticket.key)
      : await request("/workspace/registration",ticket.input,{key:ticket.key});
    if (result.status === 200 && result.data.registration === "registered") {
      registrationReceipt = result.data;
      await openAccount(result.data.account_handle,2);
      if (enrollment === null) registrationLocator = null;
      say("Offline account registered. Credentials and configuration drafts are separate.");
    } else {
      if (!recovering && result.status >= 400 && result.status < 500) registrationLocator = null;
      report(result);
    }
  } catch { say("Registration outcome is unknown. Find the original registration receipt.",true); }
  finally { busy=false;render(); }
}
function enrollmentIdentity(panel) {
  const form = node("form",undefined,panel);
  const name = input(form,"Account alias",enrollment.alias);
  name.required=true;name.pattern="[A-Za-z0-9][A-Za-z0-9_.:\\-]{0,127}";
  const number=input(form,"Account number",enrollment.account_number);
  number.required=true;number.pattern="[0-9]{1,32}";number.inputMode="numeric";
  const login=enrollment.platform==="fixture-terminal" ? input(form,"Login ID",enrollment.login_id) : null;
  if (login) { login.required=true; login.pattern=name.pattern; }
  const currency=input(form,"Account currency",enrollment.currency);
  currency.required=true;currency.pattern="[A-Z]{3}";
  for (const field of [name,number,login,currency].filter(Boolean)) field.readOnly=!!registrationLocator;
  node("p","The account number, platform and login cannot change after registration. Leading zeroes are preserved.",form);
  const submit=node("button","Register offline account",form);submit.className="primary";
  submit.disabled=busy || !!registrationLocator;
  form.addEventListener("submit",event=>{
    event.preventDefault();
    Object.assign(enrollment,{alias:name.value,account_number:number.value,login_id:login?.value || null,currency:currency.value});
    registerAccount({...enrollment});
  });
  if(registrationLocator) button(panel,"Find original registration receipt",
    ()=>registerAccount(registrationLocator.input,true),false,busy);
}
function locator(ticket) {
  return JSON.stringify([ticket.principal, ticket.account, ticket.path, ticket.kind, ticket.key || ticket.id]);
}
function pendingHere() {
  return Array.from(pending.values()).filter(ticket => ticket.account === context?.handle && ticket.principal === principal);
}
function hasPending() { return pendingHere().length !== 0; }
function keep(ticket) { pending.set(locator(ticket), ticket); }
function stash(record, ticket, complete) {
  const previous = pending.get(locator(ticket));
  const expected = previous?.id || ticket.id;
  if (ticket.principal !== principal || ticket.account !== context?.handle ||
      !validHandle(record.identifier) || (expected && record.identifier !== expected)) return;
  if (validHandle(record.identifier)) receipt = record;
  if (record.phase === "unknown" || record.phase === "dispatching") {
    keep({...ticket, id:record.identifier});
    say("Outcome unknown. Inspect the original request before continuing.");
  } else if (record.phase === "recorded") {
    if (previous) pending.delete(locator(ticket));
    complete(record.result || {});
  }
}
async function command(path, body, {kind, etag, complete, recovery = false}) {
  if (!context || busy || (hasPending() && !recovery)) return;
  const ticket = {key:crypto.randomUUID(), account:context.handle, principal, path, kind, complete};
  const generation = authGeneration;
  busy = true;
  render();
  try {
    const result = await request(path, body, {key:ticket.key, etag});
    if (generation !== authGeneration) return;
    if (result.status === 200 || result.status === 202 || result.data.phase === "recorded") {
      stash(result.data, ticket, complete);
      if (kind === "reconciliation-requests" && result.data.phase === "recorded" &&
          ["applied","application_failed"].includes(result.data.result?.state)) {
        const originalPath = path.replace(/reconciliation-requests$/, "application-requests");
        for (const original of pendingHere().filter(item =>
          item.kind === "application-requests" && item.path === originalPath)) {
          try {
            const confirmation = await request(receiptPath(original));
            if (generation === authGeneration && confirmation.status === 200) {
              stash(confirmation.data, original, original.complete);
            }
          } catch {
            // The original locator stays available for another read.
          }
        }
      }
    } else if (result.status >= 500 && result.data.code === "request_outcome_unknown") {
      keep(ticket);
      say("The service could not confirm the outcome. Use the original receipt lookup.", true);
    }
    report(result);
  } catch {
    if (generation === authGeneration) {
      keep(ticket);
      say("The response was interrupted. No automatic resubmission was attempted.", true);
    }
  } finally {
    busy = false;
    render();
  }
}
async function load(path, complete) {
  if (busy || !context) return;
  const generation = authGeneration;
  busy = true;
  try {
    const result = await request(path);
    if (generation !== authGeneration) return;
    if (result.status === 200) complete(result.data);
    else report(result);
  } catch {
    say("Could not read the current state. Try the read again.", true);
  } finally {
    busy = false;
    render();
  }
}
function receiptPath(ticket) {
  return validHandle(ticket.id) ? "/operations/" + ticket.id :
    "/request-receipts/" + ticket.key + "?account_handle=" + ticket.account + "&command_kind=" + ticket.kind;
}
function inspect(ticket) {
  if (!pendingHere().includes(ticket)) return;
  load(receiptPath(ticket), record => {
    stash(record, ticket, ticket.complete);
    if (!pending.has(locator(ticket))) say("Original receipt loaded.");
  });
}
async function recoverCredential(ticket) {
  if (!pendingHere().includes(ticket) || busy || !validHandle(ticket.id)) return;
  busy = true;
  const generation = authGeneration;
  try {
    const result = await request("/operations/" + ticket.id + "/recovery-inspections", {});
    if (generation !== authGeneration) return;
    if ([200,202].includes(result.status)) stash(result.data, ticket, ticket.complete);
    else report(result);
  } catch {
    say("Inspection was interrupted. The original request remains held.", true);
  } finally {
    busy = false;
    render();
  }
}
function recordCredential(result, purpose) {
  if (result.status === "success" && validHandle(result.handle)) {
    credentials.set(result.handle, {purpose, status:"Stored in synthetic provider"});
    say("Synthetic credential stored as a separate operation.");
  } else if (result.status) {
    say("Credential result: " + result.status, result.status !== "success");
  }
}
function move(index) {
  clearSecrets();
  say("");
  activeStep = index; render(); $("step-title").focus();
}
function platform(panel) {
  const current = context.configuration, catalog = context.catalog;
  const fields = node("div", undefined, panel); fields.className = "fields";
  const platform = select(fields, "Platform", [["","Select a platform"],
    ...catalog.platforms.map(value => [value, value === "fixture-api" ? "API fixture" : "Terminal fixture"])],
    profileConfirmed ? current.platform : "");
  const broker = select(fields, "Broker", []);
  const server = select(fields, "Server", []);
  const accountType = select(fields, "Account type", []);
  const reset = () => {
    const matching = platform.value === catalog.bound_platform;
    for (const [field,value,label] of [[broker,current.broker,"Broker"],[server,current.server,"Server"],
      [accountType,current.account_type,"Account type"]]) {
      field.replaceChildren();
      node("option", matching ? value : label + " unavailable for this platform", field).value = matching ? value : "";
      field.disabled = !matching;
    }
    return matching;
  };
  platform.addEventListener("change", () => {
    profileConfirmed = false; checked = false; verification = "";
    next.disabled = !reset(); say("");
  });
  const matching = reset();
  platform.disabled = !!configuration || hasPending();
  const next = button(panel, "Continue", () => { profileConfirmed = true; move(1); }, true, !matching);
}
function identity(panel) {
  const current = context.configuration;
  const fields = node("div", undefined, panel); fields.className = "fields";
  const name = input(fields, "Account alias", alias); name.required = true; name.maxLength = 128;
  name.readOnly = !!configuration || hasPending();
  name.pattern = "[A-Za-z0-9][A-Za-z0-9_.:\\-]{0,127}";
  node("p","Use letters, numbers, dots, hyphens, underscores or colons.",panel);
  name.addEventListener("input", () => { alias = name.value; name.setCustomValidity(""); });
  input(fields, "Account number", mask(current.account_number)).readOnly = true;
  if (context.catalog.requires_login) input(fields, "Login ID", mask(current.login_id)).readOnly = true;
  input(fields, "Account currency", current.currency).readOnly = true;
  node("p","The account number and login identity are bound to the server-owned fixture.",panel);
  button(panel, "Continue", () => {
    if (!name.value.trim()) name.setCustomValidity("Enter an account alias.");
    if (!name.reportValidity()) { name.focus(); return; }
    alias = name.value.trim(); checked = false; move(2);
  }, true);
}
function credentialForm(panel) {
  const allowed = context.catalog.purposes.filter(purpose => credentialAllows(purpose,"credential:write"));
  if (!allowed.length) { node("p","Credential entry is unavailable for this account scope.",panel); return; }
  const form = node("form", undefined, panel);
  const purpose = select(form,"Credential purpose",allowed.map(p => [p,purposes[p]]),allowed[0]);
  const value = input(form, purposes[purpose.value], "", "password"); value.required = true;
  value.maxLength = 4096;
  purpose.addEventListener("change", () => {
    const label = value.parentElement; label.firstChild.nodeValue = purposes[purpose.value];
    value.value = "";
  });
  const submit = node("button","Store synthetic credential",form);
  submit.className = "primary"; submit.disabled = busy || hasPending();
  form.addEventListener("submit", event => {
    event.preventDefault();
    const selected = purpose.value, secret = value.value; value.value = "";
    verification = "";
    command("/accounts/" + context.handle + "/credentials", {purpose:selected,secret}, {
      kind:"credentials", complete:result => recordCredential(result, selected)
    });
  });
}
function verificationPanel(panel) {
  node("p","This check reads the synthetic provider entry. Broker connectivity and execution permissions are unavailable.",panel);
  if (!credentials.size) node("p","Store a synthetic credential before verification.",panel);
  for (const [handle,meta] of credentials) {
    if (!credentialAllows(meta.purpose,"credential:verify")) continue;
    button(panel, "Verify " + purposes[meta.purpose], async () => {
      meta.etag = null;
      await load("/credentials/" + handle, current => {
        meta.etag = current.etag; meta.revoked = current.revoked;
        meta.version = current.version;
      });
      if (meta.etag && !meta.revoked) await command("/credentials/" + handle + "/verification-requests", {},
        {kind:"verification-requests", etag:meta.etag, complete:result => {
          verification = result.status === "success" ? "Synthetic provider entry verified" : "Verification unresolved";
          say(verification);
        }});
    }, false, busy || hasPending());
  }
  if (verification) node("p",verification,panel);
}
function updateConfig(result) {
  if (validHandle(result.handle) && result.state) {
    configuration = result;
    say(result.state === "draft" ? "Fixture configuration draft saved. Execution stays disabled."
      : (states[result.state] || "Configuration status updated."));
  }
}
function configPanel(panel) {
  if (!configuration) {
    node("p","Save a fixture configuration draft to start server validation.",panel);
    return;
  }
  const cards = node("div",undefined,panel); cards.className = "cards";
  for (const [label,value] of [["Desired version",version(configuration.desired_version)],
    ["Applied version",version(configuration.applied_version)]]) {
    const card = node("div",undefined,cards); card.className = "metric";
    node("span",label,card); node("strong",value,card);
  }
  node("p", states[configuration.state] || "Configuration state unavailable",panel);
  const path = "/configurations/" + configuration.handle;
  const actions = node("div",undefined,panel); actions.className = "controls";
  button(actions,"Refresh version",() => load(path, updateConfig),false,busy);
  if (registryMode && accountAllows("config:revise") && configuration.state === "applied") {
    const form = node("form",undefined,panel);
    const name = input(form,"Desired alias",savedAlias);
    name.required=true;name.pattern="[A-Za-z0-9][A-Za-z0-9_.:\\-]{0,127}";
    const group=input(form,"Operator group");group.pattern=name.pattern;
    node("button","Create desired revision",form).disabled=busy || hasPending();
    form.addEventListener("submit",event=>{
      event.preventDefault();const desiredAlias=name.value;
      command(path+"/revision-requests",{
        alias:desiredAlias,account_group:group.value||null,desired_version:configuration.desired_version
      },{kind:"revision-requests",etag:configuration.etag,complete:result=>{
        if(result.state){savedAlias=desiredAlias;alias=desiredAlias;associations=[];updateConfig(result);}
      }});
    });
  }
  if (registryMode && accountAllows("credential:associate") &&
      ["draft","superseded","validated"].includes(configuration.state)) {
    for (const [handle,meta] of credentials) {
      if (meta.revoked || associations.some(item=>item.purpose===meta.purpose)) continue;
      button(panel,"Associate " + purposes[meta.purpose],async()=>{
        meta.version=null;
        await load("/credentials/"+handle,data=>{meta.version=data.version;meta.revoked=data.revoked;});
        if(!meta.version || meta.revoked)return;
        command(path+"/credential-associations",{
          desired_version:configuration.desired_version,credential_handle:handle,
          credential_version:meta.version,purpose:meta.purpose
        },{kind:"credential-associations",etag:configuration.etag,complete:result=>{
          if(result.association==="recorded"){
            associations.push({handle,purpose:meta.purpose,version:result.credential_version});
            say("Credential association recorded for this desired version.");
          }
        }});
      },false,busy||hasPending());
    }
  }
  for (const [kind,label,decision] of stageActions[configuration.state] || []) {
    if (!accountAllows(actionScope[kind])) continue;
    button(actions,label,() => {
      const body = {desired_version:configuration.desired_version};
      if (decision) body.decision = decision;
      const recovery = kind === "reconciliation-requests";
      command(path + "/" + kind, body, {kind, etag:configuration.etag, recovery, complete:result => {
        if (recovery && !result.state) say("Original application evidence unavailable.",true);
        updateConfig(result);
      }});
    },kind !== "approvals" || decision !== "reject",busy || (hasPending() && kind !== "reconciliation-requests"));
  }
}
function receiptPanel(panel) {
  node("h3","Operation receipt",panel);
  if (receipt) {
    const status = receipt.phase === "recorded" ? "Recorded" : "Outcome unknown";
    values(panel,[["Receipt",receipt.identifier],["Status",status]]);
    button(panel,"Read receipt",() => load("/operations/" + receipt.identifier,
      record => { receipt = record; }),false,busy);
  }
  {
    const form = node("form",undefined,panel);
    const locator = input(form,"Known receipt identifier");
    locator.pattern = "[a-f0-9]{32}"; locator.required = true;
    node("button","Open scoped receipt",form).disabled = busy;
    form.addEventListener("submit",event => {
      event.preventDefault();
      if (!validHandle(locator.value)) return;
      load("/operations/" + locator.value,record => {
        receipt = record;
        if (record.phase === "unknown") {
          if (!pendingHere().some(ticket => ticket.id === record.identifier)) {
            keep({id:record.identifier,account:context.handle,principal,complete:() => {}});
          }
        }
      });
    });
  }
  for (const ticket of pendingHere()) {
    node("p","Outcome unknown · " + (ticket.kind || "Known receipt"),panel);
    button(panel,"Find original receipt",()=>inspect(ticket),false,busy);
    if (validHandle(ticket.id) && (!ticket.kind || /^(credentials|.*(rotation|replacement|revocation|handover)-requests)$/.test(ticket.kind))) {
      button(panel,"Inspect original credential outcome",()=>recoverCredential(ticket),false,busy);
    }
  }
  node("p","Receipt locators live in this tab. After a reload, an unknown request may need operator-assisted lookup. Server holds remain active.",panel);
}
function credentialDetail(panel) {
  node("h3","Credentials",panel);
  if (!credentials.size) node("p","No credential handle has been returned in this tab.",panel);
  for (const [handle,meta] of credentials) {
    const block = node("section",undefined,panel);
    node("h4",purposes[meta.purpose],block); node("p",meta.revoked ? "Revoked" : meta.status,block);
    const path = "/credentials/" + handle;
    button(block,"Read metadata",() => load(path, data => {
      meta.etag = data.etag; meta.revoked = data.revoked; meta.status = "Credential version " + data.version;
    }),false,busy);
    const staging = [["rotation-requests","Stage rotation","credential:rotate"],
      ["replacement-requests","Stage replacement","credential:replace"]]
      .filter(([, , scope])=>credentialAllows(meta.purpose,scope));
    if (meta.etag && !meta.revoked && !hasPending() && staging.length) {
      const form = node("form",undefined,block);
      const action = select(form,"Credential operation",staging,staging[0][0]);
      const value = input(form,"New credential value","","password"); value.required = true;
      node("button","Stage credential",form).disabled = busy;
      form.addEventListener("submit",event => {
        event.preventDefault(); const secret = value.value; value.value = ""; const kind = action.value;
        command(path + "/" + kind,{new_secret:secret},{kind,etag:meta.etag,complete:result => {
          if (result.status === "success" && validHandle(result.handle)) {
            rotations.set(result.handle,{purpose:meta.purpose}); say("Replacement staged. Original retained.");
          } else if (result.status) say("Credential result: " + result.status,true);
        }});
      });
    }
    if (meta.etag && !meta.revoked && !hasPending() && credentialAllows(meta.purpose,"credential:revoke")) {
      button(block,"Request protected revocation",() => command(path + "/revocation-requests",{},
        {kind:"revocation-requests",etag:meta.etag,complete:result => {
          if (result.status === "success") { meta.revoked = true; say("Credential revoked."); }
          else if (result.status) say("Credential result: " + result.status,true);
        }}),false,busy);
    }
  }
  for (const [handle,operation] of rotations) {
    const path = "/credential-operations/" + handle;
    node("p","Staged operation · " + (operation.status || purposes[operation.purpose]),panel);
    button(panel,"Read rotation status",() => load(path,data => {
      operation.etag = data.etag; operation.status = data.status;
    }),false,busy);
    if (operation.etag) {
      if (credentialAllows(operation.purpose,"credential:recover")) button(panel,"Inspect staged operation",() => command(path + "/recovery-inspections",{},
        {kind:"recovery-inspections",etag:operation.etag,recovery:true,complete:result => {
          if (result.status) operation.status = result.status;
        }}),false,busy || hasPending());
      if (credentialAllows(operation.purpose,"credential:handover")) button(panel,"Request verified handover",() => command(path + "/handover-requests",{},
        {kind:"handover-requests",etag:operation.etag,complete:result => {
          recordCredential(result,operation.purpose);
        }}),false,busy || hasPending());
    }
  }
}
let audit = null;
function detailPanel() {
  const panel = $("detail"); panel.replaceChildren();
  const heading = node("h2","Account detail",panel); heading.id = "detail-heading"; heading.tabIndex = -1;
  values(panel,[["Account alias",savedAlias || "Unavailable in current projection"],
    ["Account number",mask(context.configuration.account_number)],
    ["Execution","Disabled"],["Lifecycle",registryMode ? "Registered offline account" : "Preprovisioned fixture"]]);
  node("p",registryMode ? "Pause, resume, disable and archive require runtime authority."
    : "Directory, registration, alias revisions, pause, resume and archive are unavailable.",panel);
  node("h3","Configuration",panel);
  if (!configuration) {
    const form = node("form",undefined,panel);
    const locator = input(form,"Known account configuration handle");
    locator.pattern = "[a-f0-9]{32}"; locator.required = true;
    node("button","Open scoped configuration",form).disabled = busy;
    form.addEventListener("submit",event => {
      event.preventDefault();
      if (!validHandle(locator.value)) return;
      load("/configurations/" + locator.value,result => {
        if (result.kind !== "account" || result.module !== "shiva") {
          say("This handle is not an account configuration in the setup workspace.",true);
          return;
        }
        updateConfig(result);
      });
    });
  }
  configPanel(panel); receiptPanel(panel); credentialDetail(panel);
  node("h3","Rules and strategy",panel);
  node("p","No authoritative rule binding or strategy assignment is available.",panel);
  node("h3","Bounded configuration audit",panel);
  if (configuration) button(panel,"Read configuration audit",() => load(
    "/configurations/" + configuration.handle + "/audit", data => { audit = data.items; }),false,busy);
  if (Array.isArray(audit)) {
    const list = node("ul",undefined,panel); list.className = "audit";
    for (const event of audit.slice(0,50)) node("li",
      (states[event.state] || "State change") + " · " + event.at,list);
  }
  node("p","Historical payloads, account-wide audit and rollback are unavailable.",panel);
}
function render() {
  if (!context && (!registryMode || $("workspace").hidden)) return;
  $("show-directory").hidden=!registryMode;
  $("directory").hidden=!directoryVisible;
  $("setup").hidden=directoryVisible || detailVisible;
  $("detail").hidden=directoryVisible || !detailVisible;
  $("show-detail").disabled=!context || !!enrollment;
  $("show-wizard").disabled=!context && !enrollment;
  $("show-directory").setAttribute("aria-pressed",String(directoryVisible));
  $("show-wizard").setAttribute("aria-pressed",String(!directoryVisible && !detailVisible));
  $("show-detail").setAttribute("aria-pressed",String(!directoryVisible && detailVisible));
  if (directoryVisible) {directoryPanel();return;}
  const trail = $("steps"); trail.replaceChildren();
  steps.forEach((step,i) => {
    const row = node("li",undefined,trail);
    if (i === activeStep) row.setAttribute("aria-current","step");
    node("span",String(i+1),row).className = "number"; node("span",step,row);
  });
  $("setup").hidden = detailVisible; $("detail").hidden = !detailVisible;
  if (detailVisible) { detailPanel(); return; }
  const panel = $("panel"); panel.replaceChildren();
  node("p","Step " + (activeStep + 1) + " of 9",panel).className = "step-label";
  const heading = node("h2",steps[activeStep],panel); heading.id = "step-title"; heading.tabIndex = -1;
  if (enrollment) {
    if(activeStep===0) enrollmentPlatform(panel); else enrollmentIdentity(panel);
    if(activeStep===1 && !registrationLocator) button(panel,"Back",()=>move(0),false,busy);
    return;
  }
  if (activeStep === 0) platform(panel);
  if (activeStep === 1) identity(panel);
  if (activeStep === 2) {
    node("p","Credential entry is separate from saving the configuration draft.",panel);
    credentialForm(panel);
    if (credentials.size) node("p",credentials.size + " credential handle(s) returned.",panel);
  }
  if (activeStep === 3) {
    node("p","Check the assigned platform and alias before saving. Server validation runs on the saved version.",panel);
    button(panel,"Check draft fields",() => {
      checked = profileConfirmed && !!alias;
      say(checked ? "Local structural checks passed." : "Confirm the fixture platform and alias.",!checked);
      render();
    });
  }
  if (activeStep === 4) verificationPanel(panel);
  if (activeStep === 5) {
    const firm = select(panel,"Fixture policy preview",[["unassigned","No assignment"],
      ["evaluation","Evaluation example"],["personal","Personal account"]],firmMode);
    firm.addEventListener("change",()=>{firmMode=firm.value;overridePreview="";render();$("panel").querySelector("select").focus();});
    if (firmMode === "evaluation") {
      const preview = input(panel,"Account override proposal preview",overridePreview);
      preview.maxLength = 96; preview.addEventListener("input",() => {overridePreview=preview.value;});
    }
    if (firmMode === "evaluation" && context.rules.retain_manual_limits) {
      values(panel,[["Fixture rule mode",context.rules.mode],["Manual limits","Retained"]]);
    }
    node("p","Published rule binding and account override submission are unavailable. This preview does not change policy.",panel);
  }
  if (activeStep === 6) {
    node("p", context.compatibility.status === "unknown"
      ? "Compatibility unknown. No strategy revision is assigned to this fixture."
      : "Compatibility evidence is unavailable.",panel);
    node("p","Strategy assignment and authoritative compatibility checks are unavailable.",panel);
  }
  if (activeStep === 7) {
    values(panel,[["New execution","Disabled"],["Protective authority","Separate and unchanged"]]);
    node("p","A saved or applied configuration does not grant execution permission.",panel);
  }
  if (activeStep === 8) {
    values(panel,[["Alias",alias],["Account",mask(context.configuration.account_number)],
      ["Credential",verification || (credentials.size ? "Stored · Verification unresolved" : "None entered")],
      ["Policy","No authoritative binding"],["Execution","Disabled"]]);
    if (registryMode) {
      node("p","Account registered. Saving here creates a separate configuration draft.",panel);
      if(registrationReceipt?.account_handle===context.handle)
        values(panel,[["Registration receipt",registrationReceipt.identifier]]);
    }
    if (!configuration && accountAllows("config:create")) button(panel,"Save configuration draft",() => {
      const payload = {...context.configuration,alias,execution_enabled:false};
      command("/accounts/" + context.handle + "/configurations",{module:"shiva",payload},
        {kind:"configurations",complete:result => {
          updateConfig(result);
          if (result.handle) { createAttempted = true; savedAlias = payload.alias; }
        }});
    },true,busy || hasPending() || createAttempted || !checked);
    configPanel(panel); receiptPanel(panel);
  } else if (hasPending()) receiptPanel(panel);
  if (activeStep > 0) {
    const controls = node("div",undefined,panel); controls.className = "controls";
    button(controls,"Back",() => move(activeStep - 1),false,busy);
    if (activeStep >= 2 && activeStep < 8) {
      button(controls,"Continue",() => move(activeStep + 1),true,busy ||
        (activeStep === 2 && !credentials.size) || (activeStep === 3 && !checked));
    }
  }
}
function clearAccountState() {
  activeStep=0; alias=""; savedAlias=""; profileConfirmed=false; checked=false; verification="";
  configuration=null; receipt=null; pending.clear(); createAttempted=false;
  detailVisible=false; audit=null; firmMode="unassigned"; overridePreview="";
  registryMode=false;directoryVisible=false;canRegister=false;directory={items:[],next:null};directorySearch="";
  enrollment=null;registrationLocator=null;registrationReceipt=null;associations=[];
  credentials.clear(); rotations.clear();
}
$("login").addEventListener("submit",async event => {
  event.preventDefault(); if (busy) return;
  const form = event.currentTarget, name = form.elements.name.value, secret = form.elements.secret.value;
  form.elements.secret.value = ""; busy = true;
  try {
    const boot = await request("/bootstrap");
    if (boot.status !== 200) { report(boot); return; }
    csrf = boot.data.csrf_token;
    const login = await request("/sessions",{principal_name:name,login_secret:secret});
    if (login.status !== 201) { report(login); return; }
    csrf = login.data.csrf_token;
    const session = await request("/session");
    const bound = await request("/workspace/context");
    if (session.status !== 200 || bound.status !== 200) { report(bound.status !== 200 ? bound : session); return; }
    if (principal !== session.data.principal) clearAccountState();
    principal = session.data.principal; registryMode=!!bound.data.registry; canRegister=!!bound.data.can_register;
    context=registryMode ? null : bound.data; ++authGeneration;
    if(registryMode)directoryVisible=true;
    $("signin").hidden = true; $("workspace").hidden = false; $("logout").hidden = false;
    say(registryMode ? "Signed in to the offline account registry." : "Signed in to the assigned offline fixture.");
  } catch { say("Management sign-in is unavailable.",true); }
  finally { busy = false; render(); $("step-title")?.focus(); if(registryMode)searchAccounts(); }
});
$("logout").addEventListener("click",async () => {
  if (busy) return;
  try { await request("/session/logout",{}); signedOut("Signed out."); }
  catch { say("The logout response was interrupted. Check the session before continuing.",true); }
});
$("renew").addEventListener("submit",async event => {
  event.preventDefault(); if (busy) return;
  const field = event.currentTarget.elements.secret, secret = field.value; field.value = "";
  busy = true;
  try {
    const result = await request("/session/reauthenticate",{login_secret:secret});
    if (result.status === 200) {
      csrf = result.data.csrf_token; $("reauth").hidden = true;
      say("Session confirmed. Refresh the current detail before retrying the action.");
    } else report(result);
  } catch { say("Reauthentication response unavailable.",true); }
  finally { busy = false; }
});
$("cancel-renew").addEventListener("click",()=>{clearSecrets();$("reauth").hidden = true;});
$("show-wizard").addEventListener("click",()=>{clearSecrets();directoryVisible=false;detailVisible=false;render();$("step-title").focus();});
$("show-detail").addEventListener("click",()=>{clearSecrets();directoryVisible=false;detailVisible=true;render();$("detail-heading").focus();});
$("show-directory").addEventListener("click",()=>{clearSecrets();directoryVisible=true;detailVisible=false;searchAccounts();});
window.addEventListener("pagehide",clearSecrets);
"""
