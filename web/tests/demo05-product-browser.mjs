// Isolated browser driver. No server, provider seam, cookies, tokens, API stubs,
// fixture administrators or SQL writes are installed here. Sign in normally in
// the existing private fixture browser before each account-specific step.
import assert from 'node:assert/strict';
import {once} from 'node:events';
import {readFileSync, mkdirSync, existsSync} from 'node:fs';
import {resolve, join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';

export function validateJourney(input) {
 const o={...input};
 const url=new URL(o.baseUrl);
 assert(url.protocol==='http:'&&['localhost','127.0.0.1','[::1]'].includes(url.hostname)&&!url.username&&!url.password&&url.pathname==='/'&&!url.search&&!url.hash,'private loopback baseUrl required');
 o.baseUrl=url.origin;
 assert(Number.isInteger(o.cdpPort)&&o.cdpPort>0&&o.cdpPort<65536,'loopback cdpPort required');
 assert(['organization','submission','status','review','classification','knowledge','intelligence'].includes(o.step),'unknown step');
 assert(typeof o.node==='string'&&o.node.length>0,'exact node required');
 if(['submission','review'].includes(o.step))assert(o.allowMutation===true,'allowMutation must explicitly authorize this synthetic fixture action');
 if(['status','review'].includes(o.step)){
  assert(['csv','xlsx'].includes(o.format),'exact format required');
  assert(/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(o.job),'exact job UUID required');
 }
 if(['knowledge','intelligence'].includes(o.step)){
  assert(typeof o.record==='string'&&o.record.length>0,'expected accepted record required');
  assert(typeof o.question==='string'&&o.question.trim()&&o.question.length<=512,'question required');
 }
 if(o.step==='submission')assert(['csv','xlsx'].includes(o.format)&&o.file&&o.title&&o.classification,'format, synthetic file, title and classification required');
 if(o.step==='intelligence')assert(o.outputDir,'private outputDir required');
 return o;
}

export async function runJourney(input) {
 const o=validateJourney(input), q=JSON.stringify;
 const endpoint=`http://127.0.0.1:${o.cdpPort}`;
 const tabs=await (await fetch(`${endpoint}/json/list`,{signal:AbortSignal.timeout(5000)})).json();
 const tab=tabs.find(t=>t.type==='page'&&t.url.startsWith(o.baseUrl+'/'));
 assert(tab,'Open the private product tab and sign in using its normal fixture account UI first');
 const socketUrl=new URL(tab.webSocketDebuggerUrl);
 assert.equal(socketUrl.origin,`ws://127.0.0.1:${o.cdpPort}`);
 const ws=new WebSocket(socketUrl);await once(ws,'open');
 let seq=0;const pending=new Map(), loaded=new Set(), errors=[], responses=[];
 ws.addEventListener('message',({data})=>{
  const m=JSON.parse(data);if(m.id)pending.get(m.id)?.(m);
  if(m.method==='Page.lifecycleEvent'&&m.params.name==='load')loaded.add(m.params.loaderId);
  if(m.method==='Runtime.exceptionThrown')errors.push('uncaught browser exception');
  if(m.method==='Network.responseReceived'&&m.params.response.url.startsWith(o.baseUrl+'/api/bri/'))responses.push({path:new URL(m.params.response.url).pathname,status:m.params.response.status});
 });
 async function call(method,params={}){
  const id=++seq;const {promise,resolve:done}=Promise.withResolvers();pending.set(id,done);
  const timer=setTimeout(()=>done({error:true}),15000);
  try{ws.send(q({id,method,params}));const m=await promise;assert(!m.error,`CDP ${method} failed`);return m.result;}
  finally{clearTimeout(timer);pending.delete(id);}
 }
 async function evaluate(expression){const r=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});assert(!r.exceptionDetails,'browser expression failed');return r.result?.value;}
 async function until(expression,label){const end=Date.now()+45000;do{if(await evaluate(expression))return;await delay(100);}while(Date.now()<end);throw Error(`Timed out: ${label}. Check login, native availability, format contract and exact permissions; no success inferred.`);}
 async function page(path){const nav=await call('Page.navigate',{url:o.baseUrl+path});assert(!nav.errorText,'navigation failed');const end=Date.now()+45000;while(nav.loaderId&&!loaded.has(nav.loaderId)&&Date.now()<end)await delay(100);assert(!nav.loaderId||loaded.has(nav.loaderId),'page load timed out');await until(`document.readyState==='complete'&&!!document.querySelector('h1')`,'page load');assert(!(await evaluate(`location.pathname.startsWith('/auth/')||location.pathname==='/login'||location.pathname.startsWith('/preview')`)),'Normal authenticated fixture session required; preview is not acceptance');}
 async function set(selector,value){await until(`!!document.querySelector(${q(selector)})`,selector);await evaluate(`(()=>{const e=document.querySelector(${q(selector)});Object.getOwnPropertyDescriptor(e instanceof HTMLSelectElement?HTMLSelectElement.prototype:e instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value').set.call(e,${q(value)});e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));})()`);}
 async function click(label){const expr=`[...document.querySelectorAll('button')].find(e=>e.textContent===${q(label)})`;await until(`!!(${expr})&&!(${expr}).disabled&&Object.keys(${expr}).some(k=>k.startsWith('__reactProps$'))`,label);await evaluate(`${expr}.click()`);}
 const body=text=>`document.body.innerText.includes(${q(text)})`;
 try {
  await call('Page.enable');await call('Page.setLifecycleEventsEnabled',{enabled:true});await call('Runtime.enable');await call('Network.enable');
  await call('Network.setCacheDisabled',{cacheDisabled:true});
  if(o.step==='organization'){
   await page('/organization');
   await until(`!![...document.querySelectorAll('button.org-name')].find(e=>e.textContent===${q(o.nodeLabel??o.node)})`,'exact returned organization node');
   await evaluate(`[...document.querySelectorAll('button.org-name')].find(e=>e.textContent===${q(o.nodeLabel??o.node)}).click()`);
   await until(`!!document.querySelector('[aria-label="Selected organisational node"] h2')`,'protected exact node detail');
  }
  if(o.step==='submission'){
   await page('/knowledge?view=submit');
   await set('select',o.format);await set('section.content-panel label:nth-of-type(2) select',o.node);
   await set('[name="title"]',o.title);await set('[name="primary"]',o.classification);
   const {root}=await call('DOM.getDocument');const {nodeId}=await call('DOM.querySelector',{nodeId:root.nodeId,selector:'input[type="file"]'});
   await call('DOM.setFileInputFiles',{nodeId,files:[resolve(o.file)]});
   await click('Review submission details');await click('Confirm upload');
   await until(body('Submission acknowledged:'),'native accepted upload receipt');
   await click('Read current submission status');
   await until(`document.querySelectorAll('[role="status"] code').length>=2`,'fresh native submission status');
   o.job=await evaluate(`document.querySelector('[role="status"] code').textContent`);
  }
  if(o.step==='status'){
   await page('/knowledge?view=submit');await set('select[name="format"]',o.format);await set('[name="job"]',o.job);await click('Check submission status');
   await until(`!![...document.querySelectorAll('[role="status"] code')].find(e=>e.textContent===${q(o.job)})`,'exact native status');
  }
  if(o.step==='classification'){
   await page('/knowledge?view=classification');await until(body(o.classificationLabel??'Classification catalogue'),'native classification');
   assert(responses.some(r=>r.path==='/api/bri/v1/knowledge-metadata/catalogue/admin'&&r.status===200),'native catalogue read required');
  }
  if(o.step==='review'){
   await page(`/knowledge?view=reviews&format=${o.format}&job=${o.job}`);
   await until(`!!document.querySelector('[aria-label="Proposed classification"]')`,'protected proposal metadata');
   await click('Approve as proposed…');await click('Confirm approval');
   await until(`${body('approved')}&&!document.querySelector('[aria-label="Review decision"]')`,'fresh approved review state');
   assert(responses.some(r=>r.path.endsWith(`/review/${o.job}/decision`)&&r.status===200),'native decision acknowledgement required');
  }
  if(o.step==='knowledge'){
   await page('/knowledge');await set('#protected-knowledge-query',o.question);await click('Search →');
   await until(`!!document.querySelector('.search-results a[href=${q('/knowledge/'+encodeURIComponent(o.record))}]')`,'accepted record citation in real legacy search');
   await page('/knowledge/'+encodeURIComponent(o.record));await until(body(o.expectedTitle??o.record),'exact protected record');
   await page('/sources/'+encodeURIComponent(o.record));await until(body('SHA-256'),'protected source provenance');
  }
  if(o.step==='intelligence'){
   const out=resolve(o.outputDir);mkdirSync(out,{recursive:true});
   await call('Page.setDownloadBehavior',{behavior:'allow',downloadPath:out});
   for(const profile of ['decision-support','software-portfolio','strategic-planning']){
    await page('/intelligence');await set('select',profile);await set('form select',o.node);await set('#intelligence-question',o.question);await click('Compose evidence brief →');
    await until(`!!document.querySelector('a[href=${q('/knowledge/'+encodeURIComponent(o.record))}]')`,'real approved brief evidence');
    for(const [label,ext] of [['JSON','json'],['Markdown','md']]){
     const path=join(out,`${profile}-evidence-brief.${ext}`);assert(!existsSync(path),'use a fresh private output directory');
     await click(`Revalidate and export ${ext==='json'?'structured brief (JSON)':'readable brief (Markdown)'}`);
     const end=Date.now()+45000;while(!existsSync(path)&&Date.now()<end)await delay(100);assert(existsSync(path),`${label} download missing`);
     const text=readFileSync(path,'utf8');if(ext==='json'){const brief=JSON.parse(text);assert.equal(brief.profile.id,profile);assert(brief.evidence.some(e=>e.record_id===o.record));}else assert(text.includes(o.record),'Markdown must contain captured provenance');
     await until(body('Revalidate and export structured brief (JSON)'),'brief restored after revalidation');
    }
   }
  }
  assert.equal(errors.length,0,'uncaught browser exception');
  return {step:o.step,...(o.job?{job:o.job}:{}),browserAssertions:'passed',responses,qualification:'Browser assertions only. Parent must independently prove SQL writes, reviewer independence, publication/access and native auth. No hosted qualification.'};
 } finally {ws.close();}
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 try{const options=JSON.parse(readFileSync(process.argv[2],'utf8'));console.log(JSON.stringify(await runJourney(options),null,2));}
 catch(error){console.error(error.message);process.exitCode=1;}
}
