"""Same-origin controls for the explicitly inert offline Launcher profile."""

LAUNCHER_JS = r"""
const shellNav = $("shell-nav");
const shellPanel = $("shell-panel");
const managementView = $("workspace");
const launcherUrl = "/workspace/launcher";
let shellGeneration = 0;
let launcherPending = null;
let launcherInFlight = false;
function syncMonitorTheme() {
  // The sandbox has an opaque origin. Send only the public theme preference.
  shellPanel.querySelector("iframe")?.contentWindow.postMessage({trishulTheme:themePicker.value}, "*");
}
themePicker.addEventListener("change", syncMonitorTheme);
function selectShell(label) {
  for (const tab of shellNav.querySelectorAll("button")) {
    tab.setAttribute("aria-pressed", String(tab.textContent === label));
  }
  managementView.classList.toggle("shell-hide-management", label !== "Management");
  shellPanel.hidden = label === "Management";
  shellPanel.replaceChildren();
  return ++shellGeneration;
}
button(shellNav, "Management", () => selectShell("Management"));
button(shellNav, "Monitoring", () => {
  selectShell("Monitoring");
  const frame = node("iframe", undefined, shellPanel);
  frame.title = "Read-only Dashboard";
  frame.setAttribute("sandbox", "allow-scripts");
  frame.addEventListener("load", syncMonitorTheme);
  frame.src = "/workspace/monitor";
});
button(shellNav, "Launcher", openLauncher);
selectShell("Management");
new MutationObserver(() => {
  shellNav.hidden = managementView.hidden;
  if (managementView.hidden) {
    launcherPending = null;
    selectShell("Management");
  }
}).observe(managementView, {attributes:true,attributeFilter:["hidden"]});

async function openLauncher() {
  const generation = selectShell("Launcher");
  node("h2", "System Launcher", shellPanel);
  try {
    const view = await request(launcherUrl);
    if (generation !== shellGeneration) return;
    if (view.status !== 200) { report(view); return; }
    const current = view.data;
    values(shellPanel,[["Profile","Inert offline fixture"],["Instance",current.state],
      ["Generation",current.generation],["Execution","Disabled"],
      ["Observed",current.observed_at]]);
    node("p","Operational controls require independently qualified execution and protection authorities.",shellPanel);
    const output = node("div",undefined,shellPanel); output.setAttribute("role","status");
    const show = (data) => {
      values(output,Object.entries(data).map(([key,value]) => [key,JSON.stringify(value)]));
    };
    if (current.can_diagnose) button(shellPanel,"Run diagnostics",async () => {
      const result = await request(launcherUrl + "/diagnostics");
      if (generation !== shellGeneration) return;
      if (result.status === 200) { output.replaceChildren(); show(result.data); }
      else report(result);
    });
    const send = async (action) => {
      if (launcherInFlight || launcherPending) return;
      launcherInFlight = true;
      launcherPending = {action,key:crypto.randomUUID()};
      try {
        const result = await request(launcherUrl + "/" + action,
          {generation:current.generation},{key:launcherPending.key});
        if (result.status === 200) launcherPending = null;
        else if (result.status >= 400 && result.status < 500 && result.data.code !== "operation_held") {
          launcherPending = null;
          if (generation === shellGeneration) report(result);
        }
        if (generation === shellGeneration && result.status < 400) {
          await openLauncher();
          say(result.data.result?.code || "Original operation needs inspection.");
        }
      } catch {
        if (generation === shellGeneration) {
          output.textContent = "Response unavailable. Inspect the original request.";
        }
      } finally {
        launcherInFlight = false;
        if (launcherPending && generation === shellGeneration) await openLauncher();
      }
    };
    if (current.can_start && !launcherPending) button(shellPanel,"Start inert fixture",() => send("start"));
    if (current.can_stop && !launcherPending) button(shellPanel,"Stop inert fixture",() => send("stop"));
    const locator = launcherPending;
    if (locator) button(shellPanel,"Inspect original request",async () => {
      try {
        const result = await request(launcherUrl + "/receipts/" + locator.action + "/" + locator.key);
        if (generation !== shellGeneration || launcherPending !== locator) return;
        if (result.status === 200) { launcherPending = null; await openLauncher(); return; }
        if (result.status === 202 && current.can_recover) {
          const recovered = await request(launcherUrl + "/recovery",{operation:result.data.identifier});
          if (generation !== shellGeneration || launcherPending !== locator) return;
          if (recovered.status === 200) { launcherPending = null; await openLauncher(); return; }
          if (recovered.status >= 400) { report(recovered); return; }
        }
        if (result.status >= 400) report(result);
        output.textContent = "The original outcome remains unresolved.";
      } catch { if (generation === shellGeneration) output.textContent = "Original receipt unavailable."; }
    });
    if (!locator && current.held && current.can_recover) {
      button(shellPanel,"Inspect pending receipt",async () => {
        try {
          const original = await request(launcherUrl + "/original");
          if (generation !== shellGeneration) return;
          if (original.status !== 202) { report(original); return; }
          const result = await request(launcherUrl + "/recovery",{operation:original.data.identifier});
          if (generation !== shellGeneration) return;
          if (result.status === 200) await openLauncher();
          else if (result.status >= 400) report(result);
          else output.textContent = "The original outcome remains unresolved.";
        } catch { if (generation === shellGeneration) output.textContent = "Original receipt unavailable."; }
      });
    }
  } catch { if (generation === shellGeneration) say("Launcher status is unavailable.",true); }
  finally { shellNav.hidden = managementView.hidden; }
}
selectShell("Management");
"""
