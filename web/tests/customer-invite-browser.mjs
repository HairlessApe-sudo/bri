// Offline Chromium + actual Next route + real Supabase SDK fixture.
// Run only in a fresh loopback-only namespace; never reads dotenv or hosted data.
// unshare -Urn sh -c 'ip link set lo up; node web/tests/customer-invite-browser.mjs'
import assert from 'node:assert/strict';
import {spawn, execFileSync} from 'node:child_process';
import {cpSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync, symlinkSync, existsSync} from 'node:fs';
import {networkInterfaces, homedir} from 'node:os';
import {resolve, join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';

for (const addresses of Object.values(networkInterfaces())) for (const address of addresses ?? []) assert.ok(address.internal, 'Run inside a fresh loopback-only namespace');
const web = resolve(fileURLToPath(new URL('..',import.meta.url)));
const scratch = mkdtempSync(join(process.env.TMPDIR ?? join(homedir(),'.hermes/cache/scratch'),'customer-invite-browser-'));
const copy = join(scratch,'web'); mkdirSync(copy,{mode:0o700});
for (const name of ['package.json','package-lock.json','tsconfig.json','next.config.ts']) cpSync(join(web,name),join(copy,name));
cpSync(join(web,'src'),join(copy,'src'),{recursive:true});
cpSync(join(web,'local-workspace'),join(copy,'local-workspace'),{recursive:true,filter:source=>!['node_modules','.next'].includes(source.split('/').at(-1)) && !source.split('/').at(-1).startsWith('.env')});
symlinkSync(join(web,'node_modules'),join(copy,'node_modules'),'dir');
const swc=join(scratch,'swc');mkdirSync(swc);
execFileSync('tar',['xzf',join(homedir(),'.cache/next-swc/swc-linux-x64-gnu-16.4.6.tgz'),'-C',swc,'package/next-swc.linux-x64-gnu.node']);
const stats=join(scratch,'fixture-counts.json');writeFileSync(stats,'[]');
const loader=join(scratch,'provider-fixture.mjs');
writeFileSync(loader, `import {writeFileSync} from 'node:fs';
const original = globalThis.fetch;
const provider = 'https://bwqdyibvuecgthtatrtv.supabase.co';
const calls = [];
const seen = new Set();
const user = {id:'a1111111-1111-4111-8111-111111111111',email:'blackravenstudios@outlook.com',email_confirmed_at:'2026-01-01T00:00:00Z'};
const bearer = Buffer.from('{}').toString('base64url')+'.'+Buffer.from(JSON.stringify({sub:user.id,exp:Math.floor(Date.now()/1000)+3600})).toString('base64url')+'.fixture';
globalThis.fetch = async (input,init) => {
 const req = new Request(input,init); const url = new URL(req.url);
 if(url.origin!==provider) {
  if(!['127.0.0.1','localhost','[::1]'].includes(url.hostname)) throw new Error('Offline fixture forbids external networking');
  return original(input,init);
 }
 calls.push(req.method+' '+url.pathname);writeFileSync(process.env.INVITE_FIXTURE_STATS,JSON.stringify(calls));
 if(url.pathname==='/auth/v1/verify' && req.method==='POST') {
  const body=await req.json();
  if(body.type!=='invite' || body.token_hash!=='b'.repeat(56) || seen.has(body.token_hash)) return Response.json({msg:'Fixture proof unavailable'},{status:400});
  seen.add(body.token_hash);
  return Response.json({access_token:bearer,refresh_token:'fixture-refresh',token_type:'bearer',expires_in:3600,user});
 }
 if(req.headers.get('authorization')!=='Bearer '+bearer) return Response.json({msg:'Fixture denied'},{status:403});
 if(url.pathname==='/auth/v1/logout' && url.search==='?scope=local') return new Response(null,{status:204});
 if(url.pathname==='/auth/v1/user' && ['GET','PUT'].includes(req.method)) return Response.json(user);
 return Response.json({msg:'Fixture denied'},{status:403});
};
`);
const port=3317;
const origin='http://localhost:'+port;
const env={HOME:homedir(),PATH:process.env.PATH,TMPDIR:scratch,NODE_ENV:'development',BRI_CUSTOMER_INVITE_SETUP:'qualified',NEXT_TELEMETRY_DISABLED:'1',npm_config_offline:'true',NEXT_TEST_NATIVE_DIR:join(swc,'package'),BRI_UI_AUTH_MODE:'supabase',BRI_WEB_ORIGIN:origin,NEXT_PUBLIC_SUPABASE_URL:'https://bwqdyibvuecgthtatrtv.supabase.co',NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY:'sb_publishable_fixture',INVITE_FIXTURE_STATS:stats};
const children=[];
let logs='';
const server=spawn(process.execPath,['--import',loader,join(web,'node_modules/next/dist/bin/next'),'dev','--webpack','--hostname','127.0.0.1','--port',String(port)],{cwd:copy,env,stdio:['ignore','pipe','pipe'],detached:true});
children.push(server);
server.stdout.on('data',chunk=>{logs+=chunk;});server.stderr.on('data',chunk=>{logs+=chunk;});
async function until(check,label,ms=90000) {
 const end=Date.now()+ms;
 while(Date.now()<end) {const result=await check();if(result)return result;await delay(100);}
 throw new Error('Timed out: '+label);
}
let socket;
try {
 await until(async()=>{if(server.exitCode!==null)throw new Error('Next exited before readiness');try{return (await fetch(origin+'/auth/invite',{signal:AbortSignal.timeout(2000)})).status===200;}catch{return false;}},'Next invitation shell');
 const profile=join(scratch,'browser');
 const chrome=spawn(join(homedir(),'.hermes/tools/chromium-1248/chrome-linux64/chrome'),['--headless=new','--no-sandbox','--disable-dev-shm-usage','--no-first-run','--disable-background-networking','--disable-breakpad','--no-proxy-server','--remote-debugging-address=127.0.0.1','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{env:{HOME:scratch,PATH:process.env.PATH,TMPDIR:process.env.TMPDIR ?? join(homedir(),'.hermes/cache/scratch'),XDG_CONFIG_HOME:scratch,XDG_CACHE_HOME:scratch},stdio:['ignore','pipe','pipe'],detached:true});
 let chromeLogs='';chrome.stdout.on('data',chunk=>{chromeLogs+=chunk;writeFileSync(join(scratch,'chromium.log'),chromeLogs);});chrome.stderr.on('data',chunk=>{chromeLogs+=chunk;writeFileSync(join(scratch,'chromium.log'),chromeLogs);});
 children.push(chrome);
 const debugPort=await until(()=>{if(chrome.exitCode!==null)throw new Error('Chromium exited; see private scratch log '+scratch);return existsSync(join(profile,'DevToolsActivePort'))?Number(readFileSync(join(profile,'DevToolsActivePort'),'utf8').split('\n')[0]):null;},'Chromium',20000);
 const tabs=await (await fetch('http://127.0.0.1:'+debugPort+'/json/list')).json();
 socket=new WebSocket(tabs.find(tab=>tab.type==='page').webSocketDebuggerUrl);
 await new Promise((ok,no)=>{socket.addEventListener('open',ok,{once:true});socket.addEventListener('error',no,{once:true});});
 let sequence=0;
 const waiting=new Map();const posts=[];let exceptions=0;let urlProofLeaks=0;let postCookies=0;
 socket.addEventListener('message',({data})=>{
  const message=JSON.parse(data);
  if(message.id) {const callback=waiting.get(message.id);if(callback){waiting.delete(message.id);callback(message);}}
  if(message.method==='Runtime.exceptionThrown')exceptions++;
  if(message.method==='Network.requestWillBeSent') {
   const request=message.params.request;
   if(request.url.includes('token_hash') || request.url.includes('b'.repeat(56)))urlProofLeaks++;
   if(request.method==='POST' && request.url===origin+'/auth/invite/complete') posts.push(message.params.requestId);
  }
  if(message.method==='Network.requestWillBeSentExtraInfo' && posts.includes(message.params.requestId)) {
   const headers=message.params.headers;
   if(Object.keys(headers).some(key=>key.toLowerCase()==='cookie'))postCookies++;
  }
 });
 const cdp=(method,params={})=>new Promise((ok,no)=>{const id=++sequence;const timer=setTimeout(()=>{waiting.delete(id);no(new Error('CDP timeout: '+method));},60000);waiting.set(id,message=>{clearTimeout(timer);message.error?no(new Error('CDP rejected '+method)):ok(message.result);});socket.send(JSON.stringify({id,method,params}));});
 const evaluate=async(expression)=>{const result=await cdp('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});assert.ok(!result.exceptionDetails,'Browser evaluation failed');return result.result.value;};
 await cdp('Page.enable');await cdp('Runtime.enable');await cdp('Network.enable');
 await cdp('Emulation.setDeviceMetricsOverride',{width:1200,height:1000,deviceScaleFactor:1,mobile:false});
 await cdp('Network.setCookie',{name:'ordinary-fixture',value:'not-an-auth-session',url:origin,httpOnly:true});
 await cdp('Page.navigate',{url:origin+'/auth/invite#token_hash='+'b'.repeat(56)+'&type=invite'});
 await until(()=>evaluate("document.querySelectorAll('input[type=password]').length===2"),'invitation form');
 assert.equal(await evaluate('location.hash'), '');
 assert.equal(await evaluate('location.search'), '');
 assert.deepEqual(JSON.parse(readFileSync(stats,'utf8')),[],'viewing invite must not consume proof');
 assert.equal(await evaluate('localStorage.length+sessionStorage.length'),0);
 const before=(await cdp('Page.captureScreenshot',{format:'png',captureBeyondViewport:false})).data;
 writeFileSync(join(scratch,'invitation-ready.png'),Buffer.from(before,'base64'));
 await evaluate(`(() => {const form=document.querySelector('form');form.querySelector('[name=initial-password]').value='Synthetic-browser-password-12345';form.querySelector('[name=initial-password-confirmation]').value='Synthetic-browser-password-12345';form.requestSubmit();form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));})()`);
 await until(()=>evaluate("document.body.innerText.includes('The provider acknowledged initial password setup') || document.body.innerText.includes('Setup could not be confirmed')"),'initial setup result');
 assert.equal(await evaluate("document.body.innerText.includes('The provider acknowledged initial password setup')"),true,'real Next ceremony must acknowledge fixture setup');
 assert.equal(posts.length,1);
 assert.equal(postCookies,0);
 assert.equal(await evaluate('localStorage.length+sessionStorage.length'),0);
 assert.deepEqual(JSON.parse(readFileSync(stats,'utf8')),['POST /auth/v1/verify','GET /auth/v1/user','PUT /auth/v1/user','GET /auth/v1/user','POST /auth/v1/logout']);
 assert.equal((await cdp('Network.getCookies',{urls:[origin]})).cookies.filter(cookie=>cookie.name!=='ordinary-fixture').length,0);
 const after=(await cdp('Page.captureScreenshot',{format:'png',captureBeyondViewport:false})).data;
 writeFileSync(join(scratch,'invitation-acknowledged.png'),Buffer.from(after,'base64'));
 // Same-document fragment changes are scrubbed and retire the old UI flow.
 await cdp('Page.navigate',{url:origin+'/auth/invite#token_hash='+'b'.repeat(56)+'&type=invite'});
 await until(()=>evaluate("location.hash==='' && document.body.innerText.includes('Invitation unavailable or invalid')"),'same-document proof retirement',5000);
 assert.equal(posts.length,1);
 // A consumed proof gets no success or automatic retry when opened afresh.
 await cdp('Page.navigate',{url:'about:blank'});
 await cdp('Page.navigate',{url:origin+'/auth/invite#token_hash='+'b'.repeat(56)+'&type=invite'});
 await until(()=>evaluate("document.querySelectorAll('input[type=password]').length===2"),'reopened form');
 await evaluate(`(() => {const form=document.querySelector('form');form.querySelector('[name=initial-password]').value='Synthetic-browser-password-12345';form.querySelector('[name=initial-password-confirmation]').value='Synthetic-browser-password-12345';form.requestSubmit();})()`);
 await until(()=>evaluate("document.body.innerText.includes('Setup could not be confirmed')"),'consumed-proof ambiguity');
 await delay(400);
 assert.equal(posts.length,2);
 assert.equal(await evaluate('document.querySelectorAll("form,input[type=password]").length'),0);
 assert.equal(JSON.parse(readFileSync(stats,'utf8')).filter(call=>call.startsWith('PUT')).length,1);
 await cdp('Page.navigate',{url:origin+'/auth/invite#token_hash='+'b'.repeat(56)+'&type=recovery'});
 await until(()=>evaluate("document.body.innerText.includes('Invitation unavailable or invalid')"),'wrong-type rejection');
 assert.equal(await evaluate('location.hash'),'');
 assert.equal(posts.length,2);
 assert.equal(urlProofLeaks,0);
 assert.equal(exceptions,0);
 assert.ok(!logs.includes('b'.repeat(56)) && !logs.includes('Synthetic-browser-password-12345'),'no sensitive sentinel in Next logs');
 writeFileSync(join(scratch,'next.log'),logs);
 console.log(JSON.stringify({outcome:'PASS',scope:'offline actual Next route, actual SDK, Chromium DOM submission; provider responses are fixtures only',posts:posts.length,passwordWrites:1,cookiesSentOnSetup:postCookies,proofLeaksInHttpURLs:urlProofLeaks,browserExceptions:exceptions,scratch},null,2));
} finally {
 socket?.close();
 writeFileSync(join(scratch,'next.log'),logs);
 for(const child of children.reverse()) {try{process.kill(-child.pid,'SIGTERM');}catch{}}
 await delay(300);
 for(const child of children) {if(child.exitCode===null){try{process.kill(-child.pid,'SIGKILL');}catch{}}}
}
