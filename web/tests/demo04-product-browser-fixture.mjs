// PRIVATE LOOPBACK FIXTURE ONLY. Exercises product components and the real
// Next proxy, not hosted auth/MFA, native DB permissions or worker processing.
import { createServer } from 'node:http';
import { spawn, spawnSync } from 'node:child_process';
import { cpSync, mkdtempSync, symlinkSync, existsSync, writeFileSync } from 'node:fs';
import { tmpdir, homedir } from 'node:os';
import { join, resolve } from 'node:path';
const web=resolve(import.meta.dirname,'..');
const scratch=mkdtempSync(join(process.env.TMPDIR||tmpdir(),'demo04-product-'));
for(const name of ['src','public','local-workspace','next.config.ts','tsconfig.json','next-env.d.ts','package.json']) if(existsSync(join(web,name))) cpSync(join(web,name),join(scratch,name),{recursive:true});
symlinkSync(join(web,'node_modules'),join(scratch,'node_modules'),'dir');
let native=process.env.NEXT_TEST_NATIVE_DIR;
if(!native && process.platform==='linux') {
 const archive=join(homedir(),'.cache/next-swc/swc-linux-x64-gnu-16.4.6.tgz');
 if(!existsSync(archive)) throw Error('A cached matching SWC is required; no downloads.');
 if(spawnSync('tar',['xzf',archive,'-C',scratch]).status!==0) throw Error('SWC extraction failed');
 native=join(scratch,'package');
}
// The only replaced source is this scratch-copy provider seam. The source
// repository's authentication and private bridge assemblies remain untouched.
writeFileSync(join(scratch,'src/lib/supabase/server.ts'), `
import { cookies } from 'next/headers';
export const supabaseEnvironmentReady=()=>true;
export async function createSupabaseServerClient(){const jar=await cookies(); const actor=jar.get('bri-fixture-account')?.value==='reviewer'?'reviewer':'submitter';
return {auth:{getSession:async()=>({data:{session:{access_token:'fixture.'+actor}}}),getClaims:async()=>({data:{claims:{sub:actor,role:'authenticated',aal:'aal2'}}}),mfa:{listFactors:async()=>({data:{totp:[{status:'verified'}]}})}}};}
`);
const uuid='11111111-1111-4111-8111-111111111111';
let metadata=null, state='proposed', ambiguous=true, denied=false, writes=0;
const seen=[];
const entry={category_id:'governance',category_label:'Governance',classification_id:'policy',label:'Policy',description:'Fixture only',retired:false};
const backend=createServer(async(req,res)=>{
 const url=new URL(req.url,'http://fixture.invalid');res.setHeader('content-type','application/json');res.setHeader('cache-control','no-store');
 const send=(status,value)=>{res.statusCode=status;res.end(value===undefined?'':JSON.stringify(value));};
 if(url.pathname==='/__fixture/observed') return send(200,{seen,writes});
 if(url.pathname==='/__fixture/deny'){denied=url.searchParams.get('enabled')==='1';return send(200,{denied});}
 const actor=req.headers.authorization==='Bearer fixture.reviewer'?'reviewer':req.headers.authorization==='Bearer fixture.submitter'?'submitter':null;
 seen.push({method:req.method,path:url.pathname,query:url.searchParams.toString(),actor});
 if(!actor) return send(401,{});
 if(url.pathname==='/v1/me/workspace') return send(200,{workspace:'customer'});
 if(denied) return send(403,{});
 if(url.pathname==='/v1/organizations/structure') return send(200,{nodes:[{node_id:'fixture-unit',display_name:'Fixture exact responsible unit',node_type:'team',parent_node_id:null}],relationships:[]});
 if(url.pathname==='/v1/knowledge-metadata/catalogue/admin') return actor==='reviewer'?send(200,[entry]):send(403,{});
 if(url.pathname.startsWith('/v1/knowledge-metadata/catalogue/selection/')) return send(200,[entry]);
 if(url.pathname==='/v1/knowledge-metadata/csv/uploads'&&req.method==='POST'){
  const chunks=[];for await(const chunk of req)chunks.push(chunk);
  metadata=JSON.parse(Buffer.from(req.headers['x-bri-metadata'],'base64url').toString('utf8'));
  if(!writes) writes++;
  if(ambiguous){ambiguous=false;return send(503,{detail:'Synthetic lost acknowledgement'});}
  return send(202,{id:uuid,state:'proposed'});
 }
 if(url.pathname===`/v1/sources/csv/${uuid}`) return send(200,{id:uuid,state});
 if(url.pathname==='/v1/knowledge/proposals/csv')return send(200,{items:state===(url.searchParams.get('status')||'proposed')?[{id:'csv:'+uuid,state,node_id:'fixture-unit',created_at:'2026-12-02T10:00:00Z'}]:[],next_cursor:null});
 if(url.pathname===`/v1/knowledge/proposals/csv/csv:${uuid}`) return send(200,{id:'csv:'+uuid,state,node_id:'fixture-unit',created_at:'2026-12-02T10:00:00Z',provenance:{source_id:'csv:'+uuid,source_version_id:'csv:'+uuid,extraction_id:'csv:'+uuid,source_version:'v1',original_sha256:'a'.repeat(64),content_sha256:'b'.repeat(64),csv_first_line:1,csv_last_line:2},evidence:'Synthetic source evidence for private product journey only.',next_evidence_offset:null,history:[{event:'submitted',occurred_at:'2026-12-02T10:00:00Z',reason:null},{event:'proposed',occurred_at:'2026-12-02T10:01:00Z',reason:null},...(state==='approved'?[{event:'approved',occurred_at:'2026-12-02T10:02:00Z',reason:null}]:[])]});
 if(url.pathname===`/v1/knowledge-metadata/csv/review/${uuid}`)return send(200,{job_id:uuid,node_id:'fixture-unit',proposed_metadata:metadata});
 if(url.pathname===`/v1/knowledge-metadata/csv/review/${uuid}/decision`&&req.method==='POST'){
  const chunks=[];for await(const chunk of req)chunks.push(chunk);const command=JSON.parse(Buffer.concat(chunks).toString());
  if(actor!=='reviewer')return send(403,{});
  if(state!=='proposed')return send(409,{});
  state=command.action==='approve'?'approved':'rejected';writes++;return send(200,{job_id:uuid,decision:command.action,metadata_revision:command.action==='approve'?'1':null});
 }
 return send(404,{});
});
await new Promise(resolve=>backend.listen(0,'127.0.0.1',resolve));
const backendOrigin=`http://127.0.0.1:${backend.address().port}`;
const reserve=createServer();await new Promise(resolve=>reserve.listen(0,'127.0.0.1',resolve));const port=reserve.address().port;await new Promise(resolve=>reserve.close(resolve));
const next=spawn(process.execPath,[join(web,'node_modules/next/dist/bin/next'),'dev','--webpack','--hostname','127.0.0.1','--port',String(port)],{cwd:scratch,stdio:'inherit',env:{...process.env,NODE_ENV:'development',NEXT_TEST_NATIVE_DIR:native||'',NEXT_TELEMETRY_DISABLED:'1',BRI_UI_AUTH_MODE:'supabase',BRI_UI_GOVERNED_WORKFLOWS:'qualified',BRI_API_ORIGIN:backendOrigin,NEXT_PUBLIC_SUPABASE_URL:'',NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY:''}});
function close(){next.kill();backend.closeAllConnections();backend.close();}
process.on('SIGINT',close);process.on('SIGTERM',close);next.on('exit',code=>{backend.close();process.exitCode=code||0;});
console.log(JSON.stringify({fixtureOnly:true,ui:`http://localhost:${port}/knowledge?view=submit`,backend:backendOrigin,scratch}));
