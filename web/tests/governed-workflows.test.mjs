import test from 'node:test';
import assert from 'node:assert/strict';
import { boundedBytes, governedResponse } from '../src/lib/governed-workflows.mjs';
import { prepareProxyRequest } from '../src/lib/backend-proxy.mjs';

const env = { NODE_ENV:'development', BRI_UI_AUTH_MODE: 'supabase', BRI_API_ORIGIN: 'http://127.0.0.1:8000', BRI_UI_GOVERNED_WORKFLOWS: 'qualified' };
const origin = 'https://ui.example.test';
const path = '/v1/knowledge-metadata/catalogue/admin';
test('qualified native catalogue read forwards only the verified cookie token', async () => {
 let lookup;
 const result = await prepareProxyRequest(new Request(`${origin}/api/bri${path}`), path, env, async required => { lookup = required; return 'cookie.token'; });
 assert.equal(result.url, `${env.BRI_API_ORIGIN}${path}`);
 assert.equal(lookup, true);
 assert.equal(result.headers.get('authorization'), 'Bearer cookie.token');
});
test('native workflows default off and never resolve identity when unavailable', async () => {
 let calls = 0;
 await assert.rejects(prepareProxyRequest(new Request(`${origin}/api/bri${path}`), path, {...env, BRI_UI_GOVERNED_WORKFLOWS: ''}, async () => {calls++;}), { status: 404 });
 assert.equal(calls, 0);
});
test('canonical workflow request spelling rejects raw empty and encoded query aliases before identity lookup', async () => {
 let calls=0;
 for(const query of ['?', '?%73tatus=proposed','?status=proposed&']) {
  const path='/v1/knowledge/proposals/csv';
  await assert.rejects(prepareProxyRequest(new Request(`${origin}/api/bri${path}${query}`),path,env,async ()=>{calls++;return 'cookie.token';}),{status:400});
 }
 assert.equal(calls,0);
});
test('classified CSV upload forwards bounded exact bytes and selected unit, never browser authority', async () => {
 const path='/v1/knowledge-metadata/csv/uploads';
 const metadata={version:1,title:'Source',description:null,primary_classification_id:'policy',additional_classification_ids:[],effective_date:null,review_date:null,expiry_date:null};
 const headers={origin,'content-type':'text/csv','x-node-id':'exact-unit','idempotency-key':'11111111-1111-4111-8111-111111111111','x-bri-metadata':Buffer.from(JSON.stringify(metadata)).toString('base64url')};
 let calls=0;
 const prepare=(extra={},body='title\nrow',url=`${origin}/api/bri${path}`)=>prepareProxyRequest(new Request(url,{method:'POST',headers:{...headers,...extra},body}),path,env,async()=>{calls++;return 'cookie.token';});
 const result=await prepare();
 assert.equal(new TextDecoder().decode(result.body),'title\nrow');
 assert.equal(result.headers.get('x-node-id'),'exact-unit');
 assert.equal(result.headers.get('authorization'),'Bearer cookie.token');
 for(const extra of [{'x-tenant-id':'other'},{authorization:'Bearer browser'},{'x-role':'admin'},{'content-type':'text/plain'},{'x-bri-metadata':'invalid'},{'content-length':'5000001'},{origin:'https://outside.test'}]) await assert.rejects(prepare(extra));
 assert.equal(calls,1);
 const response=await governedResponse(Response.json({id:'11111111-1111-4111-8111-111111111111',state:'ready'},{status:202}),result.governed);
 assert.equal(response.status,202);
 await assert.rejects(governedResponse(Response.json({id:'invalid',state:'ready'},{status:202}),result.governed),{status:502});
 const denied=await governedResponse(Response.json({secret:'must not disclose'},{status:403}),result.governed);
 assert.equal(denied.status,403);assert.doesNotMatch(await denied.text(),/secret|disclose/);
});
test('held publication, synthetic writes, encoded paths and neighbour operations remain unavailable', async () => {
 for(const [path,method] of [['/v1/knowledge-metadata/csv/publish','POST'],['/v1/knowledge/proposals/csv/anything/decision','POST'],['/v1/knowledge-metadata/catalogue/admin/unknown','POST']]) await assert.rejects(prepareProxyRequest(new Request(`${origin}/api/bri${path}`,{method,headers:{origin}}),path,env,async()=>{throw Error('must not resolve');}),{status:404});
 const path='/v1/knowledge-metadata/catalogue/admin';
 await assert.rejects(prepareProxyRequest(new Request(`${origin}/api/bri/v1/knowledge-metadata/catalogue/%61dmin`),path,env,async()=>{throw Error('must not resolve');}),{status:404});
 await assert.rejects(prepareProxyRequest(new Request(`${origin}/api/bri${path}`),path,{...env,BRI_UI_AUTH_MODE:'synthetic'},async()=>{throw Error('must not resolve');}),{status:404});
});
test('a stalled workflow body is cancelled within a bounded read deadline', async () => {
 let cancelled=false;
 const stream=new ReadableStream({cancel(){cancelled=true;}});
 await assert.rejects(boundedBytes(stream,8192,5),{status:408});
 assert.equal(cancelled,true);
});
test('a configured UI flag cannot enable unqualified hosted workflow routes', async () => {
 for(const extra of [{NODE_ENV:'production'},{VERCEL:'1'},{BRI_API_ORIGIN:'https://hosted.example.test'}]) {
  await assert.rejects(prepareProxyRequest(new Request(`${origin}/api/bri${path}`),path,{...env,...extra},async()=>{throw Error('must not resolve');}),{status:404});
 }
});
test('native review queue read retains accepted decoder and exact query rules', async () => {
 const path='/v1/knowledge/proposals/csv';
 const result=await prepareProxyRequest(new Request(`${origin}/api/bri${path}?status=proposed&limit=50`),path,env,async ()=>'cookie.token');
 assert.equal(result.url,`${env.BRI_API_ORIGIN}${path}?status=proposed&limit=50`);
 const response=await governedResponse(Response.json({items:[],next_cursor:null}),result.governed);
 assert.deepEqual(await response.json(),{items:[],next_cursor:null});
 for(const query of ['status=unknown','limit=51','status=proposed&status=approved','scope=parent'])
  await assert.rejects(prepareProxyRequest(new Request(`${origin}/api/bri${path}?${query}`),path,env,async ()=>{throw Error('must not resolve');}),{status:400});
});
