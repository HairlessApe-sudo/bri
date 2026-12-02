import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';
const require=createRequire(import.meta.url),ts=require('typescript'),React=require('react');
const {renderToStaticMarkup}=require('react-dom/server');
const source=readFileSync(new URL('../src/app/(identity)/layout.tsx',import.meta.url),'utf8');
function load({auth={accessToken:'exact-provider-bearer',destination:'/'},admission={workspace:'platform'},outage=false}={}){
 const calls=[];const exports={};
 const imports={
  'next/navigation':{redirect:where=>{throw Object.assign(new Error('redirect'),{where});}},
  '@/components/app-shell':{AppShell:({children,workspace})=>React.createElement('main',{'data-workspace':workspace},children)},
  '@/lib/backend-proxy.mjs':{resolveUiAuthMode:()=> 'supabase',readWorkspaceAdmission:async token=>{calls.push(token);return admission;}},
  '@/lib/auth-flow.mjs':{loginRoute:reason=>'/login?reason='+reason,readWorkspaceAuth:async()=>{if(outage)throw new Error('private upstream');return auth;}},
  '@/lib/supabase/server':{supabaseEnvironmentReady:()=>true,createSupabaseServerClient:async()=>({auth:{}})},
 };
 const code=ts.transpileModule(source,{compilerOptions:{jsx:ts.JsxEmit.ReactJSX,module:ts.ModuleKind.CommonJS}}).outputText;
 vm.runInNewContext(code,{exports,process:{env:{}},require:id=>imports[id]??require(id)});
 return{calls,render:async()=>renderToStaticMarkup(await exports.default({children:React.createElement('p',null,'Own account information')}))};
}
test('native platform/customer admission can render only the own-identity page',async()=>{
 for(const workspace of ['platform','customer']){
  const page=load({admission:{workspace}});const html=await page.render();
  assert.match(html,new RegExp('data-workspace="'+workspace+'"'));assert.match(html,/Own account information/);
  assert.deepEqual(page.calls,['exact-provider-bearer']);
 }
});
test('unavailable provider, missing session and unavailable native authority render no identity',async()=>{
 for(const options of [{outage:true},{auth:{reason:'session-inactive'}},{admission:{reason:'account-ineligible'}},{admission:{workspace:'unexpected'}}]){
  const page=load(options);await assert.rejects(page.render(),e=>e.message==='redirect');
 }
});
test('required MFA redirects before native admission or account rendering',async()=>{
 const page=load({auth:{accessToken:'exact-provider-bearer',destination:'/auth/mfa/challenge'}});
 await assert.rejects(page.render(),e=>e.where==='/auth/mfa/challenge');assert.deepEqual(page.calls,[]);
});
