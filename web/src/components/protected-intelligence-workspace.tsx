'use client';

import Link from 'next/link';

import {useEffect, useRef, useState, type FormEvent} from 'react';
import {PageHeading, StateMessage, useRemote} from '@/components/data-state';
import {fetchApi, type OrganizationStructure} from '@/lib/api';
import {profiles, loadBrief, revalidateBrief, formatBriefMarkdown} from '@/lib/protected-intelligence.mjs';

type Brief = Awaited<ReturnType<typeof loadBrief>>;
const base='/api/bri/v1';
export function ProtectedIntelligenceWorkspace() {
 const [profileId,setProfileId]=useState(profiles[0].id);
 const [question,setQuestion]=useState('');
 const [scopeId,setScopeId]=useState('');
 const [revision,setRevision]=useState(0);
 const [brief,setBrief]=useState<Brief|null>(null);
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState<Error|null>(null);
 const active=useRef<AbortController|null>(null);
 const structure=useRemote<OrganizationStructure>(`${base}/organizations/structure`,revision);
 const profile=profiles.find(item=>item.id===profileId)!;
 function retire(){active.current?.abort();active.current=null;setBrief(null);setBusy(false);setError(null);}
 useEffect(()=>{
  const hide=()=>{if(document.visibilityState==='hidden')retire();};
  const focus=()=>{retire();setRevision(value=>value+1);};
  window.addEventListener('pagehide',focus);window.addEventListener('focus',focus);document.addEventListener('visibilitychange',hide);
  return ()=>{active.current?.abort();window.removeEventListener('pagehide',focus);window.removeEventListener('focus',focus);document.removeEventListener('visibilitychange',hide);};
 },[]);
 async function run(exporting: false | 'json' | 'markdown'=false){
  if(active.current)return;
  const captured=brief;
  setBrief(null);setError(null);setBusy(true);
  const controller=new AbortController();active.current=controller;
  const read=(path:string)=>fetchApi<unknown>(`${base}${path}`,controller.signal);
  try{
   const result=exporting&&captured?await revalidateBrief(captured,read):await loadBrief({profileId,question,scopeId,read});
   if(controller.signal.aborted || active.current!==controller)return;
   if(exporting){
    const markdown=exporting==='markdown';
    const url=URL.createObjectURL(new Blob([markdown?formatBriefMarkdown(result):JSON.stringify(result,null,2)],{type:markdown?'text/markdown;charset=utf-8':'application/json'}));
    const link=document.createElement('a');link.href=url;link.download=`${result.profile.id}-evidence-brief.${markdown?'md':'json'}`;link.click();setTimeout(()=>URL.revokeObjectURL(url),0);
   }
   setBrief(result);
  }catch(failure){if(!controller.signal.aborted)setError(failure instanceof Error?failure:new Error('Evidence could not be verified.'));}
  finally{if(active.current===controller){active.current=null;setBusy(false);}}
 }
 function submit(event:FormEvent){event.preventDefault();void run();}
 return <>
  <PageHeading eyebrow="WORKSPACE / DECISION SUPPORT" title="Decision Support" description="Submit a question and receive an evidence brief grounded in authorized, approved knowledge with source references." />
  <section className="content-panel">
   <p className="section-kicker">DETERMINISTIC EVIDENCE BRIEFS · not AI</p>
   <h2>Choose an Intelligence Profile</h2>
   <p>These versioned configurations define a framework, evidence requirements, report structure and human governance. They are not prompts or an automated decision engine.</p>
   <label>Analytical profile <select value={profileId} onChange={event=>{retire();setProfileId(event.target.value);}}>{profiles.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
   <h3>{profile.name} · v{profile.version}</h3><p>{profile.framework}</p>
   <details><summary>Profile configuration and governance</summary><dl><dt>Identity</dt><dd>{profile.id} · {profile.version}</dd><dt>Scope contract</dt><dd>{profile.scope}</dd><dt>Question</dt><dd>{profile.question}</dd><dt>Evidence requirements</dt><dd>{profile.evidence.join(' · ')}</dd><dt>Report structure</dt><dd>{profile.reportStructure.join(' → ')}</dd><dt>Governance</dt><dd>{profile.governance.join(' ')}</dd></dl></details>
   <StateMessage loading={structure.loading} error={structure.error}>
    {structure.data&&<form onSubmit={submit}>
     <label>Exact authorized scope <select required value={scopeId} onChange={event=>{retire();setScopeId(event.target.value);}}><option value="">Select an exact node</option>{structure.data.nodes.map(node=><option key={node.node_id} value={node.node_id}>{node.display_name} · {node.node_id}</option>)}</select></label>
     <p>Search uses the existing server-authorized set with q only. Exact scope selects matching evidence locally; it does not enforce server search scope or imply parent/child access.</p>
     <label htmlFor="intelligence-question">Question</label><textarea id="intelligence-question" required maxLength={512} value={question} placeholder={profile.question} onChange={event=>{retire();setQuestion(event.target.value);}} />
     <button type="submit" disabled={busy||!scopeId||!question.trim()}>Compose evidence brief →</button>
    </form>}
   </StateMessage>
   <button type="button" onClick={()=>{retire();setRevision(value=>value+1);}}>Refresh authorized scopes and clear brief</button>
  </section>
  <StateMessage loading={busy} error={error}>
   {brief&&!structure.error&&!structure.loading&&<section className="content-panel" aria-live="polite">
    <p className="section-kicker">{brief.method}</p><h2>{brief.profile.name}</h2><p>{brief.question}</p><p>Exact scope: {brief.scopeId} · Profile version {brief.profile.version}</p>
    {!brief.evidence.length&&<p>No matching verified citations for this exact scope. This is a context gap, not evidence that no relevant knowledge exists.</p>}
    {brief.evidence.map(item=><article className="citation-row" key={item.record_id}><h3><Link href={item.recordLink}>{item.title}</Link></h3><blockquote>{item.excerpt}</blockquote><p>Source version {item.source_version} · {item.source_location}</p><details><summary>Captured evidence identifiers</summary><dl>{['record_id','scope_id','validation_state','source_id','source_version_id','extraction_id','content_sha256'].map(key=><span key={key}><dt>{key}</dt><dd>{String(item[key as keyof typeof item])}</dd></span>)}</dl></details><Link href={item.sourceLink}>Inspect protected source provenance →</Link></article>)}
    <h3>Structured evidence brief</h3>{brief.sections.map(section=><section key={section.title}><h4>{section.title}</h4><ul>{section.items.map((item,index)=><li key={index}>{section.title==='Human judgment checklist'?'☐ ':''}{item}</li>)}</ul></section>)}
    <h3>Limitations and context gaps</h3><ul>{brief.limitations.map(item=><li key={item}>{item}</li>)}</ul>
    <button type="button" onClick={()=>void run('json')}>Revalidate and export structured brief (JSON)</button>
    <button type="button" onClick={()=>void run('markdown')}>Revalidate and export readable brief (Markdown)</button>
    <p>Export rereads the exact records through the protected bridge. Any denial or version change hides the brief; separate reads cannot guarantee one atomic snapshot.</p>
   </section>}
  </StateMessage>
 </>;
}
