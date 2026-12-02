import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import vm from 'node:vm';
const require=createRequire(import.meta.url);
const ts=require('typescript');
function middleware() {
  const exports={}; let clients=0, claims=0;
  const imports={
    '@supabase/ssr':{createServerClient:()=>{clients++;return {auth:{getClaims:async()=>{claims++;}}};}},
    'next/server':{NextResponse:{next:()=>({cookies:{set(){}}})}},
    '@/lib/backend-proxy.mjs':{backendProxyPrefix:/^\/api\/bri(?:\/|$)/},
  };
  const source=readFileSync(new URL('../src/proxy.ts',import.meta.url),'utf8');
  const code=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText;
  vm.runInNewContext(code,{exports,process:{env:{BRI_UI_AUTH_MODE:'supabase',NEXT_PUBLIC_SUPABASE_URL:'https://bwqdyibvuecgthtatrtv.supabase.co',NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY:'sb_publishable_fixture'}},require:id=>imports[id]??require(id)});
  return {run:path=>exports.proxy({nextUrl:new URL('https://bri.example.test'+path),cookies:{getAll:()=>[]}}),counts:()=>({clients,claims})};
}

test('invitation middleware never refreshes ordinary cookies before route validation, including aliases',async()=>{
  const m=middleware();
  for(const path of ['/auth/invite','/auth/invite/complete','/auth/invite/complete?token_hash=fixture','/auth/%69nvite/complete','/%61uth/invite/complete','/auth/invite/complete/']) await m.run(path);
  assert.deepEqual(m.counts(),{clients:0,claims:0});
});
test('invitation proof URL aliases are suppressed by the real Next development logger configuration',async()=>{
  const {default:config}=await import('../next.config.ts');
  const patterns=config.logging.incomingRequests.ignore;
  for(const path of ['/auth/invite?token_hash=fixture','/auth/invite/complete?token_hash=fixture','/auth/%69nvite?token_hash=fixture','/%61uth/invite?token_hash=fixture']) {
    assert.ok(patterns.some(pattern=>pattern.test(path)),path);
  }
});

test('protected workspace still uses ordinary cookie refresh',async()=>{
  const m=middleware();await m.run('/knowledge');
  assert.deepEqual(m.counts(),{clients:1,claims:1});
});
