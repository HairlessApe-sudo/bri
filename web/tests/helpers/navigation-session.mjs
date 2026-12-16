import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import vm from 'node:vm';
const require=createRequire(import.meta.url),ts=require('typescript');
// One harness represents one RSC request. This tests composition against the
// documented request-cache seam, not React's internal cache implementation.
export function navigationHarness({mode='supabase',auth={accessToken:'exact-native-checked-bearer',destination:'/workspace'},context={workspace:'platform',noordlicht:{activation:'not-activated',eligibility:'below-floor'},authorization:{platform_administrator:true,customers:[]}},user=null,error=null,outage=false,throws=false}={}) {
 const calls={proof:0,context:0,user:0,tokens:[],logs:[]};
 const imports={
  'server-only':{},
  '@/lib/routes.mjs':{WORKSPACE_HOME:'/workspace'},
  '@/lib/account-profile.mjs':require('../../src/lib/account-profile.mjs'),
  'react':{cache:fn=>{let called=false,result;return(...args)=>{if(!called){called=true;result=fn(...args);}return result;};}},
  'next/navigation':{redirect:where=>{throw Object.assign(new Error('redirect'),{where});}},
  '@/lib/backend-proxy.mjs':{resolveUiAuthMode:()=>mode,readWorkspaceContext:async token=>{calls.context++;calls.tokens.push(token);return context;}},
  '@/lib/auth-flow.mjs':{loginRoute:reason=>'/login?reason='+reason,readWorkspaceAuth:async()=>{calls.proof++;if(outage)throw new Error('PRIVATE');return auth;}},
  '@/lib/supabase/server':{supabaseEnvironmentReady:()=>true,createSupabaseServerClient:async()=>({auth:{getUser:async token=>{calls.user++;calls.tokens.push(token);if(throws)throw Error('PRIVATE');return {data:{user},error};}}})},
 };
 const exports={};
 const source=readFileSync(new URL('../../src/lib/navigation-session.ts',import.meta.url),'utf8');
 const code=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText;
 vm.runInNewContext(code,{exports,process:{env:{}},performance,console:{info:(...args)=>calls.logs.push(args),warn:(...args)=>calls.logs.push(args)},require:id=>imports[id]??require(id)});
 return {calls,module:exports};
}
