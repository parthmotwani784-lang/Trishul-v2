/* Optional review tooling: uses an already installed Playwright Core and browser.
 * Does not install packages or access non-loopback services. */
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');

async function main() {
  const [target, output, library, operation] = process.argv.slice(2);
  if (!target || !output || !library) throw Error('Usage: node dashboard_v2_browser.cjs URL_OR_HTML OUTPUT PLAYWRIGHT_CORE_PATH');
  const { chromium } = require(path.resolve(library));
  const url = target.startsWith('http://127.0.0.1:') ? target : pathToFileURL(path.resolve(target)).href;
  if (!url.startsWith('file:') && !url.startsWith('http://127.0.0.1:')) throw Error('Loopback or local HTML only');
  fs.mkdirSync(output, { recursive: true });
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ httpCredentials: {username: 'local-reviewer', password: process.env.TRISHUL_DASHBOARD_TOKEN || ''} });
  if (operation === '--benchmark') {
    if(!url.startsWith('http://127.0.0.1:')) throw Error('Benchmark requires loopback review service');
    const samples = [];
    for(let index=0;index<210;index++) {
      const endpoint = index % 2 ? 'api/v1/snapshot' : '';
      const started = performance.now();
      const response = await context.request.get(url + endpoint);
      const body = await response.body();
      if(response.status() !== 200) throw Error('Benchmark response ' + response.status());
      if(index >= 10) samples.push({endpoint:endpoint||'html',ms:performance.now()-started,bytes:body.length});
      await response.dispose();
    }
    const summary = Object.fromEntries(['html','api/v1/snapshot'].map(endpoint => {
      const rows = samples.filter(row => row.endpoint === endpoint).sort((a,b)=>a.ms-b.ms);
      return [endpoint,{count:rows.length,p50_ms:rows[Math.ceil(rows.length*.5)-1].ms,p95_ms:rows[Math.ceil(rows.length*.95)-1].ms,p99_ms:rows[Math.ceil(rows.length*.99)-1].ms,max_ms:rows.at(-1).ms,max_bytes:Math.max(...rows.map(r=>r.bytes))}];
    }));
    fs.writeFileSync(path.join(output,'performance.json'),JSON.stringify({workload:'10 warmups, 200 alternating sequential HTML/API GETs, one reviewer; cached immutable snapshot; no execution writer load',summary,samples},null,2));
    console.log(JSON.stringify(summary,null,2));
    await browser.close();
    return;
  }
  const results = [];
  const errors = [];
  const external = [];
  const page = await context.newPage();
  let expectedFailure = false;
  await context.addInitScript(() => { try { sessionStorage.setItem('trishul-paused','true'); } catch(_) {} });
  page.on('pageerror', e => errors.push(e.message));
  page.on('console', e => { if(e.type() === 'error' && !(expectedFailure && e.text().includes('503'))) errors.push(e.text()); });
  await context.route('**/*', route => {
    const requested = route.request().url();
    if (!requested.startsWith('file:') && !requested.startsWith('http://127.0.0.1:')) {
      external.push(requested); return route.abort();
    }
    return route.continue();
  });
  await page.goto(url);
  const pages = await page.locator('[data-target]').evaluateAll(nodes => nodes.map(n => n.dataset.target));
  const viewports = [[1920,1080],[1440,900],[1366,768],[390,844]];
  for (const [width,height] of viewports) {
    await page.setViewportSize({width,height});
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    for(const id of pages) {
      await page.goto(url + '#' + id);
      await page.waitForTimeout(60);
      const visible = await page.locator(`[data-view='${id}']`).isVisible();
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
      if(await page.locator('#header-evidence').count()) {
        const dates = await page.locator('#event-filters').isVisible();
        results.push({check:`contextual-dates-${id}-${width}`,passed:dates===['risk','shiva','journal','notifications','audit'].includes(id)});
        results.push({check:`compact-shell-${id}-${width}`,passed:await page.locator('header:visible').count()===1 && await page.locator('.environment:visible').count()===1 && await page.locator('.intro,.notice,.badge,.eyebrow').count()===0});
        results.push({check:`compact-tables-${id}-${width}`,passed:await page.locator(`[data-view='${id}'] [data-table] .table-wrap`).evaluateAll(nodes=>nodes.every(n=>n.scrollWidth<=n.clientWidth+2))});
      }
      await page.screenshot({path: path.join(output, `${id}-${width}.png`), fullPage: true, animations:'disabled'});
      results.push({page:id,width,height,visible,overflow});
    }
  }
  if(await page.locator('#header-evidence').count()) {
    await page.setViewportSize({width:390,height:844});
    await page.goto(url+'#accounts');
    results.push({check:'mobile-sidebar-closed-by-default',passed:!(await page.locator('.sidebar').isVisible())});
    await page.locator('#collapse-nav').click();
    results.push({check:'mobile-sidebar-all-pages-accessible',passed:await page.locator('.sidebar').isVisible() && await page.locator('.sidebar [data-target]').count()===15});
    await page.locator('#close-nav').click();
    results.push({check:'mobile-sidebar-can-close',passed:!(await page.locator('.sidebar').isVisible())});
    const mobileTable=page.locator("[data-view='accounts'] [data-table]").first();
    if(await mobileTable.locator('[data-row]').count()>1) {
      const mobileHeaders=await mobileTable.locator('th').allTextContents();
      const balance=mobileHeaders.findIndex(text=>text.trim()==='Balance');
      await mobileTable.locator('[data-mobile-sort]').selectOption(balance+':desc');
      const descending=await mobileTable.locator('[data-row]:visible').evaluateAll((rows,column)=>rows.map(row=>Number(row.cells[column].dataset.sort)),balance);
      results.push({check:'mobile-financial-sort-descending',passed:descending.every((number,index)=>Number.isFinite(number)&&(index===0||number<=descending[index-1]))});
      await mobileTable.locator('[data-mobile-sort]').selectOption(balance+':asc');
      results.push({check:'mobile-sort-direction-accessible',passed:await mobileTable.locator('th').nth(balance).getAttribute('aria-sort')==='ascending'});
    }
    const accountDetails=page.locator("[data-view='accounts'] .account-detail").first();
    if(await accountDetails.count()) {
      await accountDetails.locator(':scope > summary').click();
      results.push({check:'mobile-account-evidence-expands',passed:await accountDetails.getAttribute('open')!==null});
      results.push({check:'mobile-expanded-evidence-no-overflow',passed:await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)});
    }
  }
  await page.goto(url + '#accounts');
  const search = page.locator("[data-view='accounts'] [data-filter]").first();
  if(await search.count()) {
    await search.fill('no-match-unique-review');
    results.push({check:'search-hides-unmatched-rows',passed: await page.locator("[data-view='accounts'] [data-row]:visible").count() === 0});
    await search.fill('');
  }
  await page.keyboard.press('Tab');
  results.push({check:'keyboard-focus',passed: await page.evaluate(() => document.activeElement !== document.body)});
  if(await page.locator('#account-select').count()) {
    await page.setViewportSize({width:1440,height:900});
    await page.goto(url + '#accounts');
    const aliases = await page.locator('#account-select option').evaluateAll(nodes=>nodes.map(n=>n.value).filter(v=>v!=='*'));
    if(aliases.length) {
      await page.locator('#account-select').selectOption(aliases[0]);
      results.push({check:'account-selector-cards-isolated',passed:await page.locator('[data-account-card]:visible').evaluateAll((nodes,alias)=>nodes.every(n=>n.dataset.accountCard===alias),aliases[0])});
      results.push({check:'account-selector-hides-global-aggregates',passed:await page.locator('[data-aggregate]:visible').count()===0});
      await page.locator('#account-select').selectOption('*');
    }
    const wrap = page.locator("[data-view='accounts'] [data-table]").first();
    if(await wrap.locator('tbody tr[data-row]').count()) {
      if(await page.locator('#header-evidence').count()) results.push({check:'single-page-pagination-hidden',passed:!(await wrap.locator('.pagination').isVisible())});
      const head = wrap.locator('th button').first();
      await head.click();
      results.push({check:'sortable-column',passed:await wrap.locator('th').first().getAttribute('aria-sort')==='ascending'});
      const balanceIndex = await wrap.locator('th').evaluateAll(nodes=>nodes.findIndex(n=>n.textContent.trim().startsWith('Balance')));
      if(balanceIndex>=0) {
        await wrap.locator('th button').nth(balanceIndex).click();
        const cells = await wrap.locator('tbody tr[data-row]:visible').evaluateAll((rows,i)=>rows.map(row=>({raw:row.cells[i].dataset.sort,text:row.cells[i].textContent.trim()})),balanceIndex);
        const values = cells.filter(cell=>cell.text!=='Unknown').map(cell=>Number(cell.raw));
        results.push({check:'financial-sort-uses-numeric-values',passed:values.every((n,i)=>Number.isFinite(n)&&(i===0||n>=values[i-1]))});
        results.push({check:'financial-sort-preserves-unknown-values',passed:cells.filter(cell=>cell.text==='Unknown').every(cell=>cell.raw!=='0')});
      }
      // Browser-only synthetic rows exercise pagination without altering source evidence.
      await wrap.evaluate(w=>{const source=w.rows[0];for(let i=0;i<24;i++){const copy=source.cloneNode(true);copy.cells[0].textContent='Browser synthetic row '+i;w.querySelector('tbody').append(copy);w.rows.push(copy);}});
      const filter = page.locator("[data-view='accounts'] [data-filter]").first();
      await filter.fill('Browser synthetic row');
      results.push({check:'pagination-page-size',passed:await wrap.locator('tbody tr[data-row]:visible').count()===10});
      await wrap.locator('[data-next]').click();
      results.push({check:'pagination-next-page',passed:(await wrap.locator('[data-page]').innerText()).includes('Page 2 / 3')});
      await wrap.locator('[data-prev]').click();
      results.push({check:'pagination-previous-page',passed:(await wrap.locator('[data-page]').innerText()).includes('Page 1 / 3')});
      await filter.fill('');
      if(await page.locator('#header-evidence').count()) {
        await filter.fill('no-match-unique-review');
        results.push({check:'filtered-single-page-pagination-hidden',passed:!(await wrap.locator('.pagination').isVisible())});
        await filter.fill('');
      }
    }
    await page.goto(url + '#notifications');
    await page.locator('#date-from').fill('2099-01-01');
    await page.locator('#date-from').dispatchEvent('change');
    results.push({check:'date-range-hides-outside-events',passed:await page.locator("[data-view='notifications'] [data-dated] tbody tr[data-row]:visible").count()===0});
    if(await page.locator('#header-evidence').count()) {
      await page.goto(url+'#overview');
      results.push({check:'hidden-dates-do-not-filter-overview',passed:!(await page.locator('#event-filters').isVisible()) && await page.locator("[data-view='overview'] [data-dated] [data-row]:visible").count()>0});
      await page.goto(url+'#notifications');
    }
    await page.locator('#date-from').fill('');
    await page.locator('#date-from').dispatchEvent('change');
    if(await page.locator('#header-evidence').count()) await page.locator('#header-evidence').evaluate(node=>{node.open=true;});
    await page.locator('#timezone').selectOption('utc');
    results.push({check:'utc-time-option',passed:(await page.locator('#clock').innerText()).includes('UTC')});
    if(await page.locator('#header-evidence').count()) await page.locator('#header-evidence').evaluate(node=>{node.open=false;});
    await page.locator('#pause-refresh').click();
    results.push({check:'resume-auto-refresh',passed:await page.locator('#pause-refresh').getAttribute('aria-pressed')==='false'});
    await page.locator('#pause-refresh').click();
    results.push({check:'pause-auto-refresh',passed:await page.locator('#pause-refresh').getAttribute('aria-pressed')==='true'});
    await page.locator('#collapse-nav').click();
    results.push({check:'collapse-navigation',passed:await page.locator('body').evaluate(b=>b.classList.contains('collapsed'))});
    await page.locator('#collapse-nav').click();
    await page.goto(url + '#night');
    const details = page.locator("[data-view='night'] details.evidence").first();
    if(await details.count()) {
      await details.locator(':scope > summary').click();
      results.push({check:'expand-evidence-details',passed:await details.getAttribute('open')!==null});
    }
    if(url.startsWith('http://127.0.0.1:') && await page.locator('#header-evidence').count()) {
      const response=await context.request.get(url+'api/v1/snapshot');
      const snapshot=await response.json();await response.dispose();
      const full=snapshot.research_jobs.find(job=>job.morning_report_digest)?.morning_report_digest;
      if(full) {
        const reference=page.locator("[data-view='night'] .mono").filter({hasText:full}).first();
        await reference.evaluate(node=>{for(let parent=node.parentElement;parent;parent=parent.parentElement)if(parent.tagName==='DETAILS')parent.open=true;});
        results.push({check:'complete-report-hash-accessible',passed:await reference.isVisible() && (await reference.innerText())===full});
      }
    }
    await page.locator('#manual-refresh').click();
    await page.waitForFunction(()=>!document.querySelector('#manual-refresh')?.disabled);
    results.push({check:'manual-refresh-preserves-page',passed:await page.locator("[data-view='night']").isVisible()});
    await page.goto(url + '#accounts');
    const range = page.locator("[data-view='accounts'] [data-chart-range]").first();
    if(await range.count()) {
      const chart = page.locator("[data-view='accounts'] [data-series] polyline").first();
      const before = await chart.getAttribute('points');
      await range.selectOption('6');
      const after = await chart.getAttribute('points');
      results.push({check:'chart-time-range-redraw',passed:before!==after});
      await range.selectOption('all');
    }
    if(url.startsWith('http://127.0.0.1:')) {
      expectedFailure=true;
      await page.route(url,route=>route.fulfill({status:503,contentType:'text/plain',body:'Deliberate synthetic review failure'}));
      await page.locator('#manual-refresh').click();
      await page.waitForFunction(()=>document.querySelector('#connection-state')?.textContent.includes('Refresh failed'));
      await page.waitForTimeout(1100);
      results.push({check:'refresh-failure-retains-snapshot-and-status',passed:(await page.locator('#connection-state').innerText()).includes('Refresh failed') && await page.locator("[data-view='accounts']").isVisible()});
      await page.unroute(url);
      expectedFailure=false;
      await page.locator('#manual-refresh').click();
      await page.waitForFunction(()=>!document.querySelector('#manual-refresh')?.disabled && !document.querySelector('#connection-state')?.textContent.includes('Refresh failed'));
      results.push({check:'refresh-recovers-after-source-failure',passed:await page.locator("[data-view='accounts']").isVisible()});
    }
  }
  if(url.startsWith('http://127.0.0.1:')) {
    const unauthenticated = await browser.newContext();
    const denied = await unauthenticated.request.get(url + 'api/v1/snapshot');
    results.push({check:'unauthenticated-denied',passed:denied.status() === 401});
    await unauthenticated.close();
    for (const method of ['POST','PUT','PATCH','DELETE']) {
      const response = await context.request.fetch(url,{method,data:'{}'});
      results.push({check:`read-only-${method}`,passed:response.status() === 405});
      await response.dispose();
    }
    const invalid = await context.request.get(url + 'api/v1/snapshot?account=unauthorized');
    results.push({check:'query-scope-expansion-denied',passed:invalid.status() === 404});
    await invalid.dispose();
    const response = await context.request.get(url);
    results.push({check:'no-store-and-csp',passed:response.headers()['cache-control'] === 'no-store' && response.headers()['content-security-policy'].includes("default-src 'none'")});
    await response.dispose();
  }
  fs.writeFileSync(path.join(output,'browser-results.json'),JSON.stringify({url,pages,results,errors,external},null,2));
  console.log(JSON.stringify({pages:pages.length,viewportChecks:pages.length*viewports.length,errors,external,failures:results.filter(r=>r.visible===false||r.overflow===true||r.passed===false)},null,2));
  await browser.close();
  if(errors.length||external.length||results.some(r=>r.visible===false||r.overflow===true||r.passed===false)) process.exitCode=1;
}
main().catch(error => {console.error(error);process.exitCode=1;});
