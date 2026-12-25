/* Hosted-only synthetic browser proof. No user workspace data is read. */
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const {spawn, execFileSync} = require('child_process');
const {chromium} = require(process.env.PROOF_PLAYWRIGHT);

const out = process.env.PROOF_OUT;
const candidate = process.env.CANDIDATE_DIR;
const installed = process.env.INSTALLED_DIR;
const zip = process.env.PACKAGE_ZIP;
const expectedSha = 'add89186119cc46cd978712b65899f85f5288adb';
const marker = 'X'.repeat(200);
const longTitle = 'Prepare the fictional release workbench for a detailed review of long content and supported verification states';
const duplicate = 'Organise fictional release archive';
const receipt = {candidate: expectedSha, status:'in_progress', source:'fictional only', widths:{}, screenshots:[], zoom:{status:'not_run'}, external_requests:[]};
let server, chrome, browser, page;
function save() { fs.writeFileSync(path.join(out,'receipt.json'),JSON.stringify(receipt,null,2)+'\n'); }
function ensure(value, message) { if (!value) throw new Error(message); }
function xdo(...args) { return execFileSync('xdotool', args, {encoding:'utf8',timeout:10000}).trim(); }
async function until(fn, timeout=15000) { const end=Date.now()+timeout; while(Date.now()<end) { const x=await fn(); if(x) return x; await new Promise(r=>setTimeout(r,100)); } throw new Error('Timed out waiting for hosted browser'); }
async function shot(page, name) { await page.screenshot({path:path.join(out,name),fullPage:true});receipt.screenshots.push(name);save(); }
function assertLoopback(origin) {
  const port=Number(new URL(origin).port).toString(16).toUpperCase().padStart(4,'0');
  const listeners=[];
  for(const file of ['/proc/net/tcp','/proc/net/tcp6']) {
    for(const line of fs.readFileSync(file,'utf8').trim().split('\n').slice(1)) {
      const fields=line.trim().split(/\s+/);
      if(fields[3]==='0A' && fields[1].endsWith(`:${port}`))listeners.push({file,address:fields[1]});
    }
  }
  ensure(listeners.length===1 && listeners[0].file==='/proc/net/tcp' && listeners[0].address===`0100007F:${port}`,'Dashboard listener was not exclusively IPv4 loopback');
}
async function dimensions(page) { return page.evaluate(() => ({innerWidth:innerWidth, clientWidth:document.documentElement.clientWidth, scrollWidth:document.documentElement.scrollWidth, dpr:devicePixelRatio, visualScale:visualViewport.scale})); }
async function noOverflow(page, label) { const d=await dimensions(page);ensure(d.scrollWidth<=d.clientWidth,`${label}: document horizontal overflow ${JSON.stringify(d)}`);return d; }
async function noAncestorClip(locator, label) {
  const clipped=await locator.evaluate(el=>{
    const box=el.getBoundingClientRect();
    for(let parent=el.parentElement;parent;parent=parent.parentElement){
      const s=getComputedStyle(parent), bounds=parent.getBoundingClientRect();
      if(['hidden','clip'].includes(s.overflowX) && (box.left<bounds.left-1 || box.right>bounds.right+1))return true;
      if(['hidden','clip'].includes(s.overflowY) && (box.top<bounds.top-1 || box.bottom>bounds.bottom+1))return true;
    }
    return false;
  });
  ensure(!clipped,`${label}: an ancestor clips the element`);
}
async function resize(page, windowId, width) {
  xdo('windowsize','--sync',windowId,String(width), '1000');
  await until(async()=>{const d=await dimensions(page);return Math.abs(d.innerWidth-width)<30;});
  for(let i=0;i<3;i++) { const d=await dimensions(page);if(d.innerWidth===width) return d; xdo('windowsize','--sync',windowId,String(width+(width-d.innerWidth)),'1000');await page.waitForTimeout(200); }
  const d=await dimensions(page);ensure(d.innerWidth===width,`Could not set physical viewport ${width}: ${JSON.stringify(d)}`);return d;
}
async function taskList(page) {
  const back=page.getByRole('button',{name:'All tasks'});
  if(await back.isVisible()) await back.click();
  await page.getByRole('textbox',{name:'Search tasks or status'}).waitFor({state:'visible'});
}
async function exercise(page,width,label=`width-${width}`) {
  await page.reload({waitUntil:'networkidle'});
  await page.getByRole('heading',{name:longTitle,exact:true}).waitFor({state:'visible'});
  await noOverflow(page,`${width} initial detail`);
  const titleFit=await page.getByRole('heading',{name:longTitle,exact:true}).evaluate(el=>({client:el.clientWidth,scroll:el.scrollWidth}));
  ensure(titleFit.scroll<=titleFit.client,`${width}: long title clipped`);
  await noAncestorClip(page.getByRole('heading',{name:longTitle,exact:true}),`${label} title`);
  const revision=page.getByText('a'.repeat(40),{exact:true});await revision.waitFor({state:'visible'});
  const revisionFit=await revision.evaluate(el=>({client:el.clientWidth,scroll:el.scrollWidth}));
  ensure(revisionFit.scroll<=revisionFit.client,`${width}: revision clipped`);
  await noAncestorClip(revision,`${label} revision`);
  const long=page.getByText(marker,{exact:false}).last();
  await long.waitFor({state:'visible'});
  const text=await long.textContent();ensure(text.includes(marker),`${width}: long marker missing`);
  const wrap=await long.evaluate(el=>{const r=document.createRange();r.selectNodeContents(el);return {rects:r.getClientRects().length,client:el.clientWidth,scroll:el.scrollWidth};});
  ensure(wrap.scroll<=wrap.client,`${width}: marker element clipped`);
  await noAncestorClip(long,`${label} marker`);
  if(width<=768) ensure(wrap.rects>=2,`${width}: long marker did not wrap`);
  ensure(await page.getByText('Independent evidence unavailable in this view').first().isVisible(),`${width}: evidence unavailable label missing`);
  await shot(page,`${label}-detail.png`);
  await taskList(page);
  const search=page.getByRole('textbox',{name:'Search tasks or status'});
  await search.fill(duplicate);
  const matches=page.getByRole('button',{name:new RegExp(duplicate)});
  ensure(await matches.count()===2,`${width}: duplicate title search did not return two tasks`);
  const names=await matches.allTextContents();ensure(names[0]!==names[1],`${width}: duplicate names have no distinct metadata`);
  await noOverflow(page,`${width} filtered list`);
  await shot(page,`${label}-filtered.png`);
  await search.fill('');
  const status=page.getByRole('combobox',{name:'Filter by status'});
  await status.click();await page.getByRole('option',{name:'Unavailable',exact:true}).click();
  ensure(await page.getByRole('button',{name:/Task name hidden/}).count()===1,`${label}: unavailable filter omitted hidden task`);
  ensure(await page.getByRole('button',{name:new RegExp(duplicate)}).count()===0,`${label}: unavailable filter retained other tasks`);
  await noOverflow(page,`${label} status-filtered list`);
  await status.click();await page.getByRole('option',{name:'All statuses',exact:true}).click();
  await search.fill('not-a-fictional-match-zz');
  ensure(await page.getByText('No tasks match this search or filter.',{exact:false}).isVisible(),`${width}: empty search state missing`);
  if(width>=1024) {
    ensure(await page.getByRole('heading',{name:'No matching tasks'}).isVisible(),`${label}: stale detail after empty search`);
    ensure(!(await page.getByRole('heading',{name:longTitle,exact:true}).isVisible()),`${label}: old detail still visible`);
  }
  await search.fill('');
  ensure(await page.getByRole('button',{name:/Untitled task/}).count()===1,`${width}: untitled task missing`);
  ensure(await page.getByRole('button',{name:/Task name hidden/}).count()===1,`${width}: unsafe name not hidden`);
  await search.fill(longTitle);await search.focus();
  let navigated=false;
  for(let i=0;i<12;i++) { await page.keyboard.press('Tab');const hit=await page.evaluate(t=>{const e=document.activeElement;return e?.tagName==='BUTTON' && e.textContent.includes(t) && e.matches(':focus-visible');},longTitle);if(hit){navigated=true;break;} }
  ensure(navigated,`${width}: keyboard did not focus long-title task visibly`);
  const focusStyle=await page.evaluate(()=>{const s=getComputedStyle(document.activeElement);return {style:s.outlineStyle,width:parseFloat(s.outlineWidth),color:s.outlineColor,shadow:s.boxShadow};});
  ensure((focusStyle.style!=='none' && focusStyle.width>0 && focusStyle.color!=='rgba(0, 0, 0, 0)') || focusStyle.shadow!=='none',`${label}: no visible focus indicator`);
  if(process.env.PROOF_DIAGNOSTIC==='1' && width===768) {
    await page.evaluate(title=>{ window.__vinceEvents=[]; for(const type of ['keydown','keyup','click','focusin','focusout']) document.addEventListener(type,e=>{if((type==='keydown'||type==='keyup') && e.key!=='Enter')return;window.__vinceEvents.push({type,key:e.key||null,tag:e.target?.tagName,expected:!!e.target?.textContent?.includes(title),trusted:e.isTrusted});},true); },longTitle);
    const snapshot=()=>page.evaluate(title=>({tag:document.activeElement?.tagName,expected:!!document.activeElement?.textContent?.includes(title),focusVisible:!!document.activeElement?.matches(':focus-visible'),hasFocus:document.hasFocus(),detail:[...document.querySelectorAll('h1,h2,h3,h4')].some(e=>e.textContent===title && e.getClientRects().length>0),events:window.__vinceEvents.slice()}),longTitle);
    const before=await snapshot();
    await page.screenshot({path:path.join(out,`${label}-focus.png`),fullPage:label==='diagnostic-full-page'});
    const afterScreenshot=await snapshot();
    await page.keyboard.press('Enter');await page.waitForTimeout(600);
    const afterEnter=await snapshot();
    await page.waitForTimeout(3000);const settled=await snapshot();
    receipt.diagnostic=receipt.diagnostic||{};receipt.diagnostic[label]={before,afterScreenshot,afterEnter,settled};save();
    return;
  }
  await shot(page,`${label}-keyboard-focus.png`);
  await page.keyboard.press('Enter');
  await page.getByRole('heading',{name:longTitle,exact:true}).waitFor({state:'visible'});
  await noOverflow(page,`${width} keyboard-selected detail`);
  if(width<1024) {
    const all=page.getByRole('button',{name:'All tasks'});const box=await all.boundingBox();ensure(box && box.height>=44,`${width}: mobile return target too small`);
    await all.focus();await page.keyboard.press('Enter');
    ensure(await search.evaluate(el=>document.activeElement===el),`${width}: return did not focus search`);
  }
  receipt.widths[label]={status:'passed',markerLength:200,markerRects:wrap.rects,duplicateCount:2,keyboard:true,focusStyle,noOverflow:true};save();
}
(async()=>{
  fs.mkdirSync(out,{recursive:true});save();
  try {
    const head=execFileSync('git',['-C',candidate,'rev-parse','HEAD'],{encoding:'utf8'}).trim();ensure(head===expectedSha,`Candidate revision mismatch: ${head}`);
    receipt.package_sha256=crypto.createHash('sha256').update(fs.readFileSync(zip)).digest('hex');
    const temp=fs.mkdtempSync(path.join(os.tmpdir(),'vince-fictional-proof-'));const workspace=path.join(temp,'workspace');
    const active=path.join(workspace,'.vince','tasks','active');fs.mkdirSync(active,{recursive:true});
    const add=(dir,text)=>{const root=path.join(active,dir);fs.mkdirSync(root,{recursive:true});fs.writeFileSync(path.join(root,'verification-ledger.md'),text);};
    add('00-long',fs.readFileSync(path.join(candidate,'templates/dashboard-fictional-long-ledger.md')));
    const ledger=(title,status='RED')=>`${title===null?'':`Title: ${title}\n`}Repo(s): fictional/demo\nProfile: fictional\nReviewer verdict: FAIL\n## Contract\n| AC-1 | Check a fictional item | synthetic | ${status} |\n| DOD-1 | Record a fictional outcome | synthetic | BLOCKED |\n## Resume\nExample only\nBaseline\n`;
    add('01-duplicate',ledger(duplicate));add('02-duplicate',ledger(duplicate));add('03-untitled',ledger(null));add('04-hidden',ledger('<script>fictional</script>'));
    const second=path.join(temp,'second-workspace');const secondTask=path.join(second,'.vince','tasks','active','example');fs.mkdirSync(secondTask,{recursive:true});fs.writeFileSync(path.join(secondTask,'verification-ledger.md'),ledger('Second fictional workspace task'));
    const startServer=async(extra)=>{
      server=spawn('python3',[path.join(installed,'scripts/vince.py'),'dashboard','--workspace',workspace,'--workspace',second,'--workspace-label','Fictional workspace','--workspace-label','Second fictional workspace',...extra,'--port','0'],{env:{...process.env,XDG_STATE_HOME:path.join(temp,'state')},stdio:['ignore','pipe','pipe']});
      let output='';server.stdout.on('data',d=>{output+=d.toString();});
      return until(()=>{const match=output.match(/http:\/\/127\.0\.0\.1:(\d+)\//);return match?`http://127.0.0.1:${match[1]}`:null;});
    };
    const readStatus=async(origin)=>{const choices=await (await fetch(`${origin}/api/workspaces`)).json();ensure(choices.workspaces.length===2,'workspace selection missing');return Promise.all(choices.workspaces.map(async w=>(await (await fetch(`${origin}/api/status?workspace=${w.id}`)).json())));};
    const redactedOrigin=await startServer([]);assertLoopback(redactedOrigin);const redacted=await readStatus(redactedOrigin);
    ensure(redacted.every(r=>!JSON.stringify(r).includes('display_detail') && !JSON.stringify(r).includes('fixture_detail') && !JSON.stringify(r).includes('fictional release workbench') && !JSON.stringify(r).includes('Second fictional workspace task')),'default response leaked fictional task text');
    const stopped=new Promise(resolve=>server.once('exit',resolve));server.kill('SIGTERM');await stopped;server=null;
    const origin=await startServer(['--readable-workspace',workspace,'--fixture-detail-workspace',workspace]);assertLoopback(origin);const scoped=await readStatus(origin);
    ensure(JSON.stringify(scoped[0]).includes(longTitle),'selected fictional workspace detail unavailable');
    ensure(!JSON.stringify(scoped[1]).includes('Second fictional workspace task') && !JSON.stringify(scoped[1]).includes('display_detail') && !JSON.stringify(scoped[1]).includes('fixture_detail'),'unselected workspace not redacted');
    receipt.redaction={defaultBoth:'passed',selectedOnly:'passed',workspaceCount:2,listener:'ipv4_loopback'};save();
    const profile=path.join(temp,'chrome-profile');fs.mkdirSync(profile);
    chrome=spawn(chromium.executablePath(),['--no-sandbox','--disable-dev-shm-usage','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--disable-component-update','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost',`--user-data-dir=${profile}`,'--remote-debugging-port=0','--window-size=1280,1000','about:blank'],{stdio:'ignore'});
    const devPort=await until(()=>{try{return fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0];}catch{return null;}});
    browser=await chromium.connectOverCDP(`http://127.0.0.1:${devPort}`);receipt.chromium=browser.version();
    const context=browser.contexts()[0];
    await context.route('**/*',route=>{const u=new URL(route.request().url());if(u.origin===origin)return route.continue();receipt.external_requests.push(u.origin);return route.abort();});
    page=await context.newPage();await page.goto(origin,{waitUntil:'networkidle'});await page.getByRole('heading',{name:longTitle,exact:true}).waitFor({state:'visible'});await page.bringToFront();
    await page.getByRole('combobox',{name:'Selected workspace: Fictional workspace'}).click();
    await page.getByRole('option',{name:'Second fictional workspace',exact:true}).click();
    await page.getByText('Task text redacted',{exact:true}).waitFor({state:'visible'});
    await page.getByRole('heading',{name:'Task name hidden',exact:true}).waitFor({state:'visible'});
    ensure(await page.getByText('Second fictional workspace task',{exact:true}).count()===0,'workspace selector exposed unselected text');
    await page.getByRole('combobox',{name:'Selected workspace: Second fictional workspace'}).click();
    await page.getByRole('option',{name:'Fictional workspace',exact:true}).click();
    await page.getByRole('heading',{name:longTitle,exact:true}).waitFor({state:'visible'});
    receipt.redaction.selector='passed';save();
    const ids=xdo('search','--onlyvisible','--name','Verification').split('\n').filter(Boolean);ensure(ids.length>0,'Chromium X11 window not found');const windowId=ids[ids.length-1];xdo('windowfocus','--sync',windowId);
    if(process.env.PROOF_DIAGNOSTIC==='1') {
      for(const width of [1920,1280]) { await resize(page,windowId,width);await exercise(page,width); }
      await resize(page,windowId,768);
      await exercise(page,768,'diagnostic-full-page');
      await exercise(page,768,'diagnostic-viewport');
      ensure(receipt.external_requests.length===0,'External page request attempted');
      receipt.status='diagnosis_complete';
      return;
    }
    for(const width of [1920,1280,768,375,320]) { await resize(page,windowId,width);await exercise(page,width); }
    await resize(page,windowId,1280);await page.reload({waitUntil:'networkidle'});await page.getByRole('heading',{name:longTitle,exact:true}).waitFor({state:'visible'});await page.bringToFront();xdo('windowfocus','--sync',windowId);
    const before=await dimensions(page);ensure(before.innerWidth===1280 && Math.abs(before.visualScale-1)<0.01,'Zoom baseline is not 1280 CSS px at page scale 1');
    let after=before;for(let i=0;i<10 && after.dpr/before.dpr<3.99;i++){xdo('key','--clearmodifiers','ctrl+plus');await page.waitForTimeout(250);after=await dimensions(page);}
    receipt.zoom={status:'measured',before,after,method:'X11 browser Ctrl+plus'};save();
    ensure(Math.abs(after.dpr/before.dpr-4)<0.04 && Math.abs(after.innerWidth-320)<=2 && Math.abs(after.visualScale-1)<0.01,'Actual browser 400% zoom was not observed');
    await exercise(page,320,'actual-zoom-400');
    const afterExercise=await dimensions(page);
    ensure(Math.abs(afterExercise.dpr/before.dpr-4)<0.04 && Math.abs(afterExercise.innerWidth-320)<=2 && Math.abs(afterExercise.visualScale-1)<0.01,'Browser zoom changed during the 400% flow');
    ensure(receipt.external_requests.length===0,'External page request attempted');receipt.zoom.status='passed';receipt.status='passed';
  } catch(e) {receipt.status='failed';receipt.error=String(e.message||e);process.exitCode=1;if(page){try{await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});receipt.screenshots.push('failure.png');}catch{}}}
  finally {save();if(browser)await browser.close().catch(()=>{});if(chrome)chrome.kill('SIGTERM');if(server)server.kill('SIGTERM');}
})();
