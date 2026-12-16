import test from 'node:test';
import assert from 'node:assert/strict';
import { readWorkspaceContext } from '../src/lib/backend-proxy.mjs';
import { availableWorkspaces, parseWorkspaceContext, workspaceForPath } from '../src/lib/workspace-registry.mjs';
const platform={workspace:'platform',noordlicht:{activation:'not-activated',eligibility:'below-floor'},authorization:{platform_administrator:true,customers:[]}};
test('workspace context keeps fixed HTTPS target, exact bearer and no-store; denied or invalid success is not admission',async()=>{
 const env={BRI_UI_AUTH_MODE:'supabase',BRI_API_ORIGIN:'https://api.example.test'};
 const result=await readWorkspaceContext('signed.fixture',env,async(url,options)=>{
  assert.equal(url,'https://api.example.test/v1/me/workspaces');
  assert.deepEqual(options.headers,{authorization:'Bearer signed.fixture'});
  assert.equal(options.cache,'no-store');assert.equal(options.redirect,'manual');
  return Response.json(platform);
 });
 assert.equal(result.authorization.platform_administrator,true);
 assert.equal((await readWorkspaceContext('signed.fixture',env,async()=>Response.json({...platform,extra:'data'}))).reason,'auth-unavailable');
 assert.equal((await readWorkspaceContext('signed.fixture',env,async()=>new Response(null,{status:401,headers:{'x-bri-auth-outcome':'session-inactive'}}))).reason,'session-inactive');
});
test('native platform authority yields administration but no customer knowledge modules',()=>{
 const list=availableWorkspaces(parseWorkspaceContext(platform));
 assert.deepEqual(list.map(x=>x.id),['platform','platform-administration']);
 assert.deepEqual(list[0].navigation.map(x=>x.id),['overview']);
 assert.equal(list.flatMap(x=>x.navigation).some(x=>/financial|billing|knowledge/i.test(x.id)),false);
 assert.equal(workspaceForPath('/platform-administration',list,'platform'),'platform-administration');
 assert.equal(workspaceForPath('/account',list,'platform-administration'),'platform-administration');
});
test('operational modules require explicit own usable-customer permissions; future modules remain hidden',()=>{
 const value={workspace:'customer',authorization:{platform_administrator:false,customers:[{tenant_id:'tenant-a',administrator:false,permissions:['knowledge:read','organisation:read','ai_question:ask']}]}};
 const list=availableWorkspaces(parseWorkspaceContext(value));
 assert.deepEqual(list.map(x=>x.id),['platform']);
 assert.deepEqual(list[0].navigation.map(x=>x.id),['overview','organisation','knowledge']);
 assert.equal(list[0].name,'My Workspace');
 assert.equal(list[0].navigation.find(x=>x.id==='knowledge').label,'Knowledge Base');
 assert.equal(list.flatMap(x=>x.navigation).some(x=>['process-mining','software-requests','strategic-planning','billing','decision-support'].includes(x.id)),false);
 assert.throws(()=>parseWorkspaceContext({...value,authorization:{...value.authorization,platform_administrator:'true'}}));
 assert.throws(()=>parseWorkspaceContext({...value,unexpected:'data'}));
});
