"""Self-contained terminal assets; no remote resources or runtime dependencies."""

CSS = """
:root{color-scheme:dark;--bg:#080d16;--panel:#0e1725;--line:#233349;--muted:#9aabc0;--text:#e4edf8;--cyan:#55d7db;--green:#77dfae;--amber:#ffc36a;--red:#ef9b96}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:13px/1.45 system-ui,-apple-system,'Segoe UI',sans-serif}a{color:inherit;text-decoration:none}[hidden]{display:none!important}
button,input,select{font:inherit;background:#0b1421;color:var(--text);border:1px solid #304156;border-radius:4px;padding:5px 8px}button,summary,select{cursor:pointer}button:hover,a:hover{color:var(--cyan)}button:disabled{opacity:.4;cursor:default}:focus-visible{outline:2px solid var(--cyan);outline-offset:2px}
.shell{display:grid;grid-template-columns:204px minmax(0,1fr);min-height:100vh}.sidebar{position:fixed;inset:0 auto 0 0;width:204px;background:#0a121e;border-right:1px solid var(--line);padding:20px 10px;overflow-y:auto}.brand{display:flex;justify-content:space-between;align-items:center;padding:0 10px 18px;font-size:18px;letter-spacing:.07em}.nav a{display:block;padding:8px 10px;margin:1px 0;border-radius:4px;color:#a9b9cc}.nav a.active{background:#183044;color:#d8fcfb}.nav a:hover{background:#142537}.nav-text{display:block}.workspace{grid-column:2;min-width:0}.topbar{position:sticky;top:0;z-index:5;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:9px;padding:11px 20px;background:#0b1320;border-bottom:1px solid var(--line)}.topbar h1{font-size:16px;font-weight:600;margin:0;white-space:nowrap}.top-actions,.toolbar,.heading{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.top-actions{gap:7px}.top-actions label{font-size:11px;color:var(--muted)}.top-actions select{max-width:185px}.environment{font-size:11px;color:var(--muted)}.environment.stale,.environment.unknown{color:var(--amber)}.header-options{font-size:11px;color:var(--muted)}.header-options>summary{padding:5px 0}.header-options[open] .options-body{position:absolute;right:20px;top:100%;width:320px;max-width:90vw;padding:12px;background:var(--panel);border:1px solid var(--line);box-shadow:0 6px 20px #0005;z-index:10}.options-body dl{margin:8px 0}.options-body dt{color:var(--muted)}.options-body dd{margin:0 0 7px;overflow-wrap:anywhere}.options-body .toolbar{margin:8px 0}.options-body time{white-space:normal}.close-nav{display:none}
main{padding:18px 20px 30px;max-width:1800px;margin:auto}.event-filters{margin-bottom:12px;display:flex;gap:7px;align-items:center;flex-wrap:wrap;color:var(--muted);font-size:11px}.event-filters input{font-size:11px;padding:4px 6px}.grid{display:grid;gap:12px}.grid>*{min-width:0}.kpis{grid-template-columns:repeat(4,minmax(0,1fr));margin-bottom:12px}.card,.panel{background:var(--panel);border:1px solid var(--line);border-radius:5px}.card{padding:12px 14px}.label{font-size:10px;color:var(--muted)}.metric{font-size:23px;line-height:1.2;font-weight:600;font-variant-numeric:tabular-nums;margin:5px 0 0;overflow-wrap:anywhere}.metric.negative{color:var(--red)}.sub,.muted{font-size:11px;color:var(--muted)}.panel{margin-bottom:12px;min-width:0;overflow:hidden}.panel-head{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;padding:10px 13px;border-bottom:1px solid var(--line)}.panel-head h3{font-size:12px;font-weight:600;margin:0}.panel-body{padding:12px 14px}.split{grid-template-columns:minmax(0,1.35fr) minmax(0,1fr)}.equal{grid-template-columns:repeat(2,minmax(0,1fr))}.table-wrap{max-width:100%;overflow-x:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;table-layout:auto}th,td{padding:9px 12px;text-align:left;border-bottom:1px solid #1b2b3b;vertical-align:top;overflow-wrap:anywhere}th{font-size:10px;color:var(--muted);font-weight:500;white-space:nowrap}th button{border:0;padding:0;background:transparent;text-align:left;font-size:inherit;color:inherit}td{font-size:12px}tbody tr:last-child td{border-bottom:0}tbody tr:hover{background:#122233}.evidence-cell{width:85px}.table-filter{width:180px;max-width:100%;font-size:11px;padding:5px 7px}.pagination{display:flex;align-items:center;justify-content:flex-end;gap:8px;padding:7px 12px;color:var(--muted);font-size:11px}.pagination button{padding:2px 8px}.status{display:inline-flex;align-items:center;gap:5px;white-space:nowrap}.status:before{content:'';width:5px;height:5px;flex-shrink:0;border-radius:50%;background:#8294a9}.status.healthy:before,.status.fresh:before,.status.completed:before{background:var(--green)}.status.stale:before,.status.hold:before,.status.degraded:before,.status.running:before{background:var(--amber)}.status.failed:before,.status.blocked:before{background:var(--red)}
details.evidence{font-size:11px;color:var(--muted);min-width:0}details.evidence>summary{color:#9dbcc8;overflow-wrap:anywhere}details.evidence p{margin:7px 0;overflow-wrap:anywhere}details.evidence dl{display:grid;grid-template-columns:minmax(70px,.7fr) minmax(0,1.3fr);gap:5px 10px;margin:9px 0;min-width:0}details.evidence dt{font-weight:500;color:var(--muted)}details.evidence dd{margin:0;color:var(--text);overflow-wrap:anywhere}.evidence-cell details[open]{min-width:150px;max-width:320px}.metric-evidence{margin-top:5px}.empty-state{padding:10px 13px;color:var(--muted);font-size:12px;display:flex;align-items:baseline;gap:12px;flex-wrap:wrap}.empty-state>span{font-size:12px}.empty-state details{flex:1;min-width:70px}.mono{font:11px ui-monospace,Consolas,monospace;overflow-wrap:anywhere}.gauges{grid-template-columns:repeat(auto-fit,minmax(185px,1fr));gap:10px}.gauge{padding:10px 12px;border:1px solid var(--line);border-radius:4px}.gauge .metric{font-size:18px}.bar{height:5px;background:#273648;border-radius:4px;overflow:hidden;margin:8px 0}.bar span{display:block;height:100%;background:var(--cyan)}.bar.breach span{background:var(--red)}.gauge-footer{display:flex;align-items:center;justify-content:space-between;gap:5px}.report{padding:10px 0;border-bottom:1px solid var(--line)}.report:last-child{border-bottom:0}.report-heading{display:flex;align-items:center;justify-content:space-between;gap:12px}.account-detail{padding:10px 13px;border-bottom:1px solid var(--line)}.account-detail:last-child{border-bottom:0}.account-detail>summary{font-size:12px;color:var(--text)}.chart{display:block;width:100%;height:155px}.chart text{fill:#9aabc0;font:11px 'Segoe UI',sans-serif}.chart .axis{stroke:var(--line);stroke-width:1}.chart-range{font-size:11px;color:var(--muted);display:block;margin-bottom:8px}.chart-range select{font-size:11px;padding:3px 6px}.series-label{display:flex;align-items:center;justify-content:space-between;gap:8px;color:var(--muted);font-size:11px}.history-details>summary{padding:10px 13px;color:var(--text);font-size:12px;font-weight:600}.history-details .panel{border:0;margin:0}.flow-grid{display:grid;gap:0}.flow-node{padding:10px 0;border-bottom:1px solid var(--line)}.flow-node:last-child{border-bottom:0}.flow-node strong{font-size:12px;font-weight:500;color:var(--text)}.flow-node span{display:block;font-size:11px;color:var(--muted);margin-top:3px}.flow-line{font-size:11px;color:var(--muted);padding:8px 0 0}.chart-caption{margin-top:8px}.collapsed .sidebar{display:none}.collapsed .shell{grid-template-columns:0 minmax(0,1fr)}.skip{position:fixed;top:-100px;left:220px;z-index:30;background:var(--panel);padding:8px}.skip:focus{top:0}
@media(max-width:1100px){.topbar{gap:8px}.environment{font-size:10px}.top-actions{font-size:11px}.top-actions select{max-width:155px}.split{grid-template-columns:1fr}.kpis{grid-template-columns:repeat(4,minmax(0,1fr))}.metric{font-size:20px}}
@media(max-width:700px){.shell,.collapsed .shell{grid-template-columns:0 minmax(0,1fr)}.sidebar{z-index:20;width:205px;box-shadow:4px 0 24px #0008}.close-nav{display:block;font-size:11px;letter-spacing:0}.brand{font-size:16px}.topbar{padding:10px 12px;position:static;gap:8px}.heading{justify-content:space-between;width:100%}.topbar h1{font-size:15px}.environment{font-size:10px;white-space:normal}.top-actions{width:100%;gap:6px}.top-actions select{max-width:145px}.header-options[open] .options-body{position:fixed;top:105px;right:12px;max-height:70vh;overflow:auto}.top-actions>label{display:none}main{padding:12px}.kpis{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.card{padding:10px 12px}.metric{font-size:20px}.equal{grid-template-columns:1fr}.panel-head{padding:9px 11px}.panel-body{padding:10px 11px}.table-filter{width:145px}table,tbody{display:block;width:100%}thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}tbody tr[data-row]{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));padding:7px 10px;border-bottom:1px solid var(--line);gap:8px 12px}tbody tr:last-child{border:0}td{display:block;padding:0;border:0;min-width:0;font-size:12px}td:before{content:attr(data-label);display:block;font-size:10px;color:var(--muted);margin-bottom:2px}.evidence-cell{width:auto;grid-column:1/-1}.evidence-cell:before{display:none}.evidence-cell details[open]{max-width:none}tr[data-no-match] td{padding:10px 12px}tr[data-no-match] td:before{display:none}.pagination{justify-content:space-between}.chart{height:160px}.chart text{font-size:16px}.skip{left:10px}.event-filters input{max-width:125px}}
.grid{align-items:start}.mobile-sort{display:none}@media(max-width:700px){.mobile-sort{display:flex;align-items:center;gap:8px;padding:8px 11px;border-bottom:1px solid var(--line);font-size:11px;color:var(--muted)}.mobile-sort select{font-size:11px;max-width:230px}}
"""

SCRIPT = """(() => {
const $ = s => document.querySelector(s);
const views = [...document.querySelectorAll('[data-view]')];
const links = [...document.querySelectorAll('[data-target]')];
let tablesReady=false;
function show(id) {
  if (!views.some(v => v.dataset.view === id)) id = 'overview';
  views.forEach(v => {v.hidden = v.dataset.view !== id;});
  links.forEach(a => {a.classList.toggle('active', a.dataset.target === id);a.setAttribute('aria-current', a.dataset.target === id ? 'page' : 'false');});
  $('#view-title').textContent = links.find(a => a.dataset.target === id).dataset.title;
  $('#event-filters').hidden=!['risk','shiva','journal','notifications','audit'].includes(id);
  $('#header-evidence').open=false;
  if(tablesReady)tables.forEach(update);
}
window.addEventListener('hashchange', () => show(location.hash.slice(1)));
show(location.hash.slice(1));
const store = {get(k,d){try{return sessionStorage.getItem(k) || d;}catch(_){return d;}},set(k,v){try{sessionStorage.setItem(k,v);}catch(_){}}};
$('#collapse-nav').addEventListener('click', () => {document.body.classList.toggle('collapsed');$('#collapse-nav').setAttribute('aria-expanded',String(!document.body.classList.contains('collapsed')));});
$('#close-nav').addEventListener('click',()=>$('#collapse-nav').click());
const compactNav=window.matchMedia('(max-width:700px)');
function responsiveNav(){document.body.classList.toggle('collapsed',compactNav.matches);$('#collapse-nav').setAttribute('aria-expanded',String(!compactNav.matches));}
compactNav.addEventListener('change',responsiveNav);responsiveNav();
const account = $('#account-select');
if ([...account.options].some(o => o.value === store.get('trishul-account','*'))) account.value = store.get('trishul-account','*');
const tables = [...document.querySelectorAll('[data-table]')];
document.querySelectorAll('[data-chart-range]').forEach(select=>select.addEventListener('change',()=>{
  select.closest('.panel-body').querySelectorAll('[data-points]').forEach(series=>{
    const all=JSON.parse(series.dataset.points);const end=all.at(-1)[0];const points=select.value==='all'?all:all.filter(p=>p[0]>=end-Number(select.value)*3600);
    const svg=series.querySelector('svg');const note=series.querySelector('[data-chart-note]');svg.hidden=points.length<2;note.textContent=points.length<2?'Insufficient observations in selected range':points.length+' observations in selected range';if(points.length<2)return;
    const numbers=points.map(p=>Number(p[1]));const low=Math.min(...numbers),high=Math.max(...numbers),extent=high-low||1;const duration=points.at(-1)[0]-points[0][0];
    svg.querySelector('polyline').setAttribute('points',points.map((p,i)=>(65+(p[0]-points[0][0])*620/duration).toFixed(2)+','+(170-(numbers[i]-low)*130/extent).toFixed(2)).join(' '));
    svg.querySelector('[data-high]').textContent=high.toLocaleString(undefined,{maximumFractionDigits:2});svg.querySelector('[data-low]').textContent=low.toLocaleString(undefined,{maximumFractionDigits:2});
    const time=t=>new Date(t*1000).toISOString().slice(5,16).replace('T',' ');svg.querySelector('[data-start]').textContent=time(points[0][0]);svg.querySelector('[data-end]').textContent=time(points.at(-1)[0])+' UTC';
  });
}));
tables.forEach(w => {
  w.state = {page:0,sort:-1,reverse:false};
  w.rows = [...w.querySelectorAll('tbody tr[data-row]')];
  w.querySelectorAll('th button').forEach((b,i) => b.addEventListener('click', () => {
    w.state.reverse = w.state.sort === i ? !w.state.reverse : false;w.state.sort=i;w.state.page=0;
    w.querySelectorAll('th').forEach((th,j)=>th.setAttribute('aria-sort',i===j?(w.state.reverse?'descending':'ascending'):'none'));
    w.rows.sort((a,b) => {let x=a.cells[i].dataset.sort ?? a.cells[i].textContent;let y=b.cells[i].dataset.sort ?? b.cells[i].textContent;const n=Number(x),m=Number(y);return ((x.trim()!==''&&y.trim()!==''&&Number.isFinite(n)&&Number.isFinite(m))?n-m:x.localeCompare(y))*(w.state.reverse?-1:1);});
    const body=w.querySelector('tbody');w.rows.forEach(r=>body.append(r));update(w);
    w.querySelector('[data-mobile-sort]').value=i+':'+(w.state.reverse?'desc':'asc');
  }));
  w.querySelector('[data-mobile-sort]').addEventListener('change',event=>{const choice=event.target.value;if(!choice)return;const [column,direction]=choice.split(':');const index=Number(column);w.state.sort=index;w.state.reverse=direction!=='desc';w.querySelectorAll('th button')[index].click();});
  w.querySelector('[data-prev]').addEventListener('click',()=>{w.state.page=Math.max(0,w.state.page-1);update(w);});
  w.querySelector('[data-next]').addEventListener('click',()=>{w.state.page++;update(w);});
});
tablesReady=true;
function inRange(row) {
  if($('#event-filters').hidden)return true;
  const from=$('#date-from').value,to=$('#date-to').value,at=row.dataset.at;
  if(!at)return !(from||to);
  return (!from||at>=from)&&(!to||at.slice(0,10)<=to);
}
function update(w) {
  const section=w.closest('[data-view]');
  const q=(section.querySelector('[data-filter]')?.value||'').toLocaleLowerCase().trim();
  const rows=w.rows.filter(r=>(account.value==='*'||r.dataset.account===account.value||r.dataset.account==='global')&&r.textContent.toLocaleLowerCase().includes(q)&&(!w.hasAttribute('data-dated')||inRange(r)));
  const pages=Math.max(1,Math.ceil(rows.length/10));w.state.page=Math.min(w.state.page,pages-1);
  w.querySelector('.pagination').hidden=pages<=1;
  w.querySelector('.mobile-sort').hidden=rows.length<2;
  w.rows.forEach(r=>{r.hidden=true;});rows.slice(w.state.page*10,w.state.page*10+10).forEach(r=>{r.hidden=false;});
  w.querySelector('[data-page]').textContent=rows.length+' rows · Page '+(w.state.page+1)+' / '+pages;
  w.querySelector('[data-prev]').disabled=w.state.page===0;w.querySelector('[data-next]').disabled=w.state.page>=pages-1;
  w.querySelector('[data-no-match]').hidden=rows.length>0;
}
function filterAll(){
  tables.forEach(w=>{w.state.page=0;update(w);});
  document.querySelectorAll('[data-account-card]').forEach(c=>{c.hidden=account.value!=='*'&&c.dataset.accountCard!==account.value;});
  document.querySelectorAll('[data-aggregate]').forEach(c=>{c.hidden=account.value!=='*';});
  document.querySelectorAll('[data-series]').forEach(c=>{c.hidden=account.value!=='*'&&c.dataset.series!==account.value;});
}
account.addEventListener('change',()=>{store.set('trishul-account',account.value);filterAll();});
document.querySelectorAll('[data-filter]').forEach(i=>i.addEventListener('input',filterAll));
$('#date-from').addEventListener('change',filterAll);$('#date-to').addEventListener('change',filterAll);filterAll();
const refresh=$('#refresh');let timer;let paused=store.get('trishul-paused','false')==='true';let navigating=false;let refreshFailed=false;
refresh.value=store.get('trishul-refresh','30');if(!['off','15','30','60'].includes(refresh.value))refresh.value='30';
async function reload(){if(navigating)return;navigating=true;clearTimeout(timer);$('#manual-refresh').disabled=true;$('#connection-state').textContent='Refreshing snapshot…';const controller=new AbortController();const deadline=setTimeout(()=>controller.abort(),5000);try{const response=await fetch('/',{credentials:'same-origin',cache:'no-store',signal:controller.signal});if(!response.ok)throw new Error('unavailable');const html=await response.text();clearInterval(clockTimer);clearTimeout(deadline);document.open();document.write(html);document.close();}catch(_){clearTimeout(deadline);navigating=false;refreshFailed=true;$('#manual-refresh').disabled=false;$('#connection-state').textContent='Refresh failed · retained snapshot is last-known evidence';schedule();}}
function schedule(){clearTimeout(timer);store.set('trishul-refresh',refresh.value);$('#pause-refresh').textContent=paused?'Resume':'Pause';$('#pause-refresh').setAttribute('aria-pressed',String(paused));if(!paused&&refresh.value!=='off'&&!document.hidden)timer=setTimeout(reload,Number(refresh.value)*1000);}
refresh.addEventListener('change',schedule);$('#pause-refresh').addEventListener('click',()=>{paused=!paused;store.set('trishul-paused',String(paused));schedule();});$('#manual-refresh').addEventListener('click',reload);document.addEventListener('visibilitychange',schedule);schedule();
const zone=$('#timezone');zone.value=store.get('trishul-zone','local');
function clock(){const utc=zone.value==='utc';document.querySelectorAll('time[datetime]').forEach(t=>{const d=new Date(t.dateTime);if(!Number.isNaN(d.valueOf()))t.textContent=new Intl.DateTimeFormat(undefined,{month:'short',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',timeZone:utc?'UTC':undefined,timeZoneName:'short'}).format(d);});$('#clock').textContent=new Intl.DateTimeFormat(undefined,{hour:'2-digit',minute:'2-digit',second:'2-digit',timeZone:utc?'UTC':undefined,timeZoneName:'short'}).format(new Date());const age=Math.max(0,Math.floor((Date.now()-new Date($('#snapshot-age').dataset.at))/1000));$('#snapshot-age').textContent=age+'s';if(age>=30&&!refreshFailed&&!navigating){$('#connection-state').textContent='stale snapshot · '+age+'s';$('#connection-state').closest('.environment').classList.add('stale');}}
zone.addEventListener('change',()=>{store.set('trishul-zone',zone.value);clock();});clock();const clockTimer=setInterval(clock,1000);
})();"""
