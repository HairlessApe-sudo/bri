import test from 'node:test';
import assert from 'node:assert/strict';
import * as proxy from '../src/lib/backend-proxy.mjs';
const env={BRI_UI_AUTH_MODE:'supabase',BRI_API_ORIGIN:'https://approved-backend.example.test'};
test('server readiness reads only generic health status without a bearer or response data',async()=>{
 let observed;
 const result=await proxy.readBackendReadiness(env,async(url,options)=>{observed={url,options};return new Response('{"private":"must not propagate"}',{status:200});});
 assert.deepEqual(result,{status:'ready'});assert.equal(observed.url,'https://approved-backend.example.test/ready');
 assert.equal(observed.options.headers,undefined);assert.equal(observed.options.redirect,'error');assert.equal(observed.options.cache,'no-store');
});
test('configuration, HTTP failure and dependency errors do not fabricate readiness',async()=>{
 for(const fn of [async()=>new Response('private',{status:503}),async()=>{throw new Error('private connection diagnostics');}])assert.deepEqual(await proxy.readBackendReadiness(env,fn),{status:'unavailable'});
 let calls=0;assert.deepEqual(await proxy.readBackendReadiness({...env,BRI_API_ORIGIN:'http://remote.test'},async()=>{calls++;return new Response();}),{status:'unavailable'});assert.equal(calls,0);
});
