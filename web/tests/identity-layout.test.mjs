import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {navigationHarness} from './helpers/navigation-session.mjs';

test('layout/page acquisition is deduplicated within request and exposes no bearer/client to shell',async()=>{
 const h=navigationHarness();
 const [a,b]=await Promise.all([h.module.readNavigationSession(),h.module.requireNavigationContext('platform')]);
 assert.equal(a.context.workspace,'platform');assert.equal(b.context.workspace,'platform');
 assert.equal(h.calls.proof,1);assert.equal(h.calls.context,1);
 assert.equal('accessToken' in a,false);assert.equal('client' in a,false);
 assert.equal(JSON.stringify(h.calls.logs).includes('exact-native-checked-bearer'),false);
});
test('requests do not share authority and customer routes require an explicitly usable scope',async()=>{
 const platform=navigationHarness();
 await assert.rejects(platform.module.requireNavigationContext('customer'),e=>e.where==='/workspace?reason=no-customer-access');
 const customer=navigationHarness({context:{workspace:'customer',authorization:{platform_administrator:false,customers:[{tenant_id:'a',administrator:false,permissions:[]}]}}});
 await assert.rejects(customer.module.requireNavigationContext('platform'),e=>e.where==='/workspace?reason=access-denied');
 assert.equal(customer.calls.context,1);assert.equal(platform.calls.context,1);
});
test('provider/native denial and MFA redirect prevent content, before authority acquisition where applicable',async()=>{
 for(const options of [{outage:true},{auth:{reason:'session-inactive'}},{context:{reason:'account-ineligible'}}]) {
  await assert.rejects(navigationHarness(options).module.readNavigationSession(),e=>e.message==='redirect');
 }
 const h=navigationHarness({auth:{accessToken:'fixture',destination:'/auth/mfa/challenge'}});
 await assert.rejects(h.module.readNavigationSession(),e=>e.where==='/auth/mfa/challenge');assert.equal(h.calls.context,0);
});
test('all authenticated route groups share one shell and keep separate customer/native gates',()=>{
 const root=readFileSync(new URL('../src/app/(authenticated)/layout.tsx',import.meta.url),'utf8');
 assert.match(root,/AppShell/);assert.match(root,/requireNavigationContext/);
 for(const group of ['(identity)','(workspace)']){
  const child=readFileSync(new URL(`../src/app/(authenticated)/${group}/layout.tsx`,import.meta.url),'utf8');
  assert.match(child,/requireNavigationContext/);assert.doesNotMatch(child,/AppShell|PlatformWorkspace/);
 }
 const customer=readFileSync(new URL('../src/app/(authenticated)/(workspace)/(customer)/layout.tsx',import.meta.url),'utf8');
 assert.match(customer,/requireNavigationContext\('customer'\)/);
});
