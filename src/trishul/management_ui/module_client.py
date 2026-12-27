"""Module workspace browser controls installed by the offline composition."""

MODULE_JS = r"""
const moduleTab = button(document.querySelector(".tabs"), "Modules", openModules);
moduleTab.setAttribute("aria-pressed", "false");
const modulePanel = node("section", undefined, $("workspace"));
modulePanel.className = "card"; modulePanel.hidden = true;
let moduleGeneration = 0;
new MutationObserver(() => {
  if ($("workspace").hidden) {
    ++moduleGeneration; modulePanel.hidden = true; modulePanel.replaceChildren();
    moduleTab.setAttribute("aria-pressed", "false");
  }
}).observe($("workspace"), {attributes:true,attributeFilter:["hidden"]});
for (const id of ["show-directory", "show-detail", "show-wizard", "logout"]) {
  $(id).addEventListener("click", () => {
    ++moduleGeneration; modulePanel.hidden = true; moduleTab.setAttribute("aria-pressed", "false");
  });
}

async function openModules() {
  if (busy || $("workspace").hidden) return;
  if (!registryMode) { say("Module views require the offline registry workspace."); return; }
  clearSecrets();
  const generation = ++moduleGeneration;
  $("setup").hidden = $("detail").hidden = $("directory").hidden = true;
  for (const tab of document.querySelectorAll(".tabs button")) {
    tab.setAttribute("aria-pressed", String(tab === moduleTab));
  }
  modulePanel.hidden = false; modulePanel.replaceChildren();
  const heading = node("h2", "Module configuration", modulePanel);
  heading.tabIndex = -1; heading.focus();
  node("p", "Choose an authorized module and scope. Previews do not save settings.", modulePanel);
  try {
    const catalog = await request("/workspace/modules");
    const accounts = await request("/workspace/directory", {search:"",after:null,limit:50});
    if (generation !== moduleGeneration || $("workspace").hidden) return;
    if (catalog.status !== 200 || accounts.status !== 200) {
      report(catalog.status !== 200 ? catalog : accounts); return;
    }
    if (!catalog.data.modules.length) { node("p","No module views are authorized.",modulePanel); return; }
    const fields = node("div", undefined, modulePanel); fields.className = "fields";
    const modules = select(fields, "Module", catalog.data.modules.map(m => [m.id,m.title]), catalog.data.modules[0].id);
    const account = select(fields, "Account", [["","Choose an account"],
      ...accounts.data.items.map(item => [item.handle,item.alias])]);
    const scoped = node("p", "", modulePanel), detail = node("section", undefined, modulePanel);
    const refresh = async () => {
      const local = ++moduleGeneration;
      const selected = catalog.data.modules.find(item => item.id === modules.value);
      account.disabled = selected.scope === "system";
      scoped.textContent = selected.scope === "system" ? "System scope" : "Account scope · first 50 authorized accounts";
      detail.replaceChildren();
      if (selected.scope === "account" && !account.value) {
        node("p","Choose an account to see this module.",detail); return;
      }
      const path = "/workspace/modules/" + selected.id + "/" + (account.disabled ? "system" : account.value);
      try {
        const view = await request(path);
        if (local !== moduleGeneration || $("workspace").hidden) return;
        if (view.status === 200) showModule(detail, path, view.data, local);
        else { report(view); node("p","This scope is unavailable.",detail); }
      } catch { if (local === moduleGeneration) say("Could not read the module view.",true); }
    };
    modules.addEventListener("change", refresh); account.addEventListener("change", refresh);
    await refresh();
  } catch { if (generation === moduleGeneration) say("Could not read the module catalog.",true); }
}

function showModule(panel, path, view, generation) {
  node("h3",view.title,panel);
  const source = view.source_registration;
  node("p",source
    ? "Reviewed synthetic source registration stays disabled. Collection, scheduling, publication and budget changes are unavailable."
    : view.limitation,panel);
  const missing = source ? ["Capture freshness"] : view.observations;
  values(panel,[...Object.entries(view.summary),...missing.map(label => [label,"Unavailable"])]);
  if (source) {
    node("h3","Offline source registry",panel);
    values(panel,[["Desired source version",version(source.desired)],["Applied source version",version(source.applied)],
      ["Registry evidence",source.registry],["Registry revision",version(source.source_revision || 0)],
      ["Source execution","Disabled"],["Reconciliation",source.held ? "Required" : "No hold reported"]]);
  }
  node("h3","Version evidence",panel);
  const evidence = view.evidence;
  if (evidence) values(panel,[["Desired",version(evidence.desired)],["Applied",version(evidence.applied)],
    ["Account configuration state",states[evidence.state] || evidence.state],
    ["Reconciliation",evidence.hold ? "Required" : "No hold reported in configuration"]]);
  else if (!source) node("p","Desired and applied version projections are unavailable.",panel);
  node("h3","Audit",panel);
  const auditPanel = node("div",undefined,panel);
  if (view.audit) button(auditPanel,"Read bounded account audit",async () => {
    try {
      const result = await request(path + "/audit");
      if (generation !== moduleGeneration) return;
      if (result.status !== 200) { report(result); return; }
      const list = node("ol",undefined,auditPanel);
      for (const entry of result.data.items) node("li",entry.state + " · " + entry.at,list);
      auditPanel.firstChild.disabled = true;
    } catch { say("Audit is unavailable.",true); }
  });
  else node("p","No scoped audit projection is available.",auditPanel);
  node("p","Historical payloads, rollback, import and export are unavailable.",panel);
  if (view.schema) proposal(panel,path,view.schema,generation);
}

function proposal(panel, path, schema, generation) {
  node("h3","Proposal preview",panel);
  node("p","Validate these example values. Saving and applying module settings are unavailable.",panel);
  const form = node("form",undefined,panel), fields = new Map();
  for (const [name, spec] of Object.entries(schema.properties)) {
    if (name === "schema_version") continue;
    const shape = spec.anyOf?.find(item=>item.type !== "null") || spec;
    const nullable = spec.anyOf?.some(item=>item.type === "null");
    const enumeration = shape.enum || schema.$defs?.[shape.$ref?.split("/").pop()]?.enum;
    const label = (spec.title || name.replaceAll("_"," "))
      + (name.endsWith("_seconds") ? " (seconds)" : name.startsWith("quiet_hours") ? " (UTC hour)" : "");
    const field = enumeration
      ? select(form,label,[["","Choose a value"],...enumeration.map(value=>[value,value])],"")
      : input(form,label,"",shape.type === "integer" ? "number" : "text");
    field.required = !nullable;
    if (shape.type === "integer") {
      if (shape.minimum !== undefined) field.min = shape.minimum;
      if (shape.maximum !== undefined) field.max = shape.maximum;
      if (shape.exclusiveMinimum !== undefined) field.min = shape.exclusiveMinimum + 1;
    }
    fields.set(name,{field,shape,nullable});
    field.addEventListener("input",()=>{field.setCustomValidity("");field.removeAttribute("aria-invalid");});
  }
  const output = node("div",undefined,form); output.setAttribute("role","status");
  const submit = node("button","Validate preview",form); submit.className = "primary";
  form.addEventListener("submit",async event => {
    event.preventDefault();
    const payload = Object.fromEntries(Array.from(fields, ([name,{field,shape,nullable}]) =>
      [name, !field.value && nullable ? null : shape.type === "integer" ? Number(field.value) : field.value]));
    submit.disabled = true; output.replaceChildren();
    try {
      const result = await request(path + "/preview",payload);
      if (generation !== moduleGeneration) return;
      if (result.status === 200 && result.data.status === "preview_only") {
        node("p","Preview validated. No settings were saved.",output);
        values(output,Object.entries(result.data.values));
      } else if (result.status === 422) {
        node("p","Review the field values and their required combinations.",output);
        for (const name of result.data.fields || []) fields.get(name)?.field.setAttribute("aria-invalid","true");
        form.querySelector('[aria-invalid="true"]')?.focus();
      } else report(result);
    } catch { if (generation === moduleGeneration) node("p","Preview unavailable. Try validation again.",output); }
    finally { submit.disabled = false; }
  });
}
"""
