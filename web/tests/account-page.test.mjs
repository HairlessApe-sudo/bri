import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import vm from 'node:vm';
import {navigationHarness} from './helpers/navigation-session.mjs';
const require=createRequire(import.meta.url),ts=require('typescript'),React=require('react');
const {renderToStaticMarkup}=require('react-dom/server');
const source=readFileSync(new URL('../src/app/(authenticated)/(identity)/account/page.tsx',import.meta.url),'utf8');
function load(options={}) {
 const h=navigationHarness(options),exports={};
 const imports={'@/components/data-state':{PageHeading:({title})=>React.createElement('h1',null,title)},'@/lib/navigation-session':h.module};
 const code=ts.transpileModule(source,{compilerOptions:{jsx:ts.JsxEmit.ReactJSX,module:ts.ModuleKind.CommonJS}}).outputText;
 vm.runInNewContext(code,{exports,require:id=>imports[id]??require(id)});
 return {...h,render:async()=>renderToStaticMarkup(await exports.default())};
}
test('account renders only provider-verified safe identity fields using exact admitted bearer',async()=>{
 const page=load({user:{id:'provider-user',email:'person@example.invalid',email_confirmed_at:'2026-01-01',user_metadata:{value:'PRIVATE'},app_metadata:{role:'PRIVATE'}}});
 const html=await page.render();assert.equal(page.calls.user,1);assert.equal(page.calls.context,1);
 assert.deepEqual(page.calls.tokens,['exact-native-checked-bearer','exact-native-checked-bearer']);
 assert.match(html,/person@example.invalid/);assert.match(html,/provider-user/);assert.doesNotMatch(html,/PRIVATE|<form/);
});
test('synthetic mode requests no provider identity and uses no fictional fallback',async()=>{
 const page=load({mode:'synthetic',user:{email:'hidden'}});
 assert.match(await page.render(),/Account information unavailable/);assert.equal(page.calls.user,0);
});
test('provider errors and absent users hide identity and diagnostics',async()=>{
 for(const options of [{user:null},{user:{email:'hidden@example.invalid'},error:Error('PRIVATE')},{throws:true}]) {
  const html=await load(options).render();assert.match(html,/Account information unavailable/);assert.doesNotMatch(html,/hidden@example|PRIVATE/);
 }
});
test('account independently requires native admission and MFA even if a layout was already mounted',async()=>{
 for(const options of [{context:{reason:'account-ineligible'}},{auth:{accessToken:'fixture',destination:'/auth/mfa/challenge'}}]) {
  const page=load({user:{id:'hidden',email:'hidden@example.invalid'},...options});
  await assert.rejects(page.render(),e=>e.message==='redirect');assert.equal(page.calls.user,0);
 }
});
