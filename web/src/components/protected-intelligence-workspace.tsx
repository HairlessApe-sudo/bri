'use client';

import Link from 'next/link';

import {useEffect, useRef, useState, type FormEvent} from 'react';
import {PageHeading, StateMessage, useRemote} from '@/components/data-state';
import {fetchApi, type OrganizationStructure} from '@/lib/api';
import {profiles, loadBrief, revalidateBrief, formatBriefMarkdown, briefSummary} from '@/lib/protected-intelligence.mjs';
import {searchStatusInfo} from '@/lib/protected-knowledge.mjs';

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
  <section className="content-panel intelligence-form">
   <p className="section-kicker">DETERMINISTIC EVIDENCE BRIEFS · not AI</p>
   <h2>Choose an Intelligence Profile</h2>
   <p>These versioned configurations define a framework, evidence requirements, report structure and human governance. They are not prompts or an automated decision engine.</p>
   <label className="form-row">Intelligence Profile <select value={profileId} onChange={event=>{retire();setProfileId(event.target.value);}}>{profiles.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
   <p className="profile-line"><strong>{profile.name} · v{profile.version}</strong> — {profile.framework}</p>
   <details><summary>Profile configuration and governance</summary><dl><dt>Identity</dt><dd>{profile.id} · {profile.version}</dd><dt>Scope contract</dt><dd>{profile.scope}</dd><dt>Question</dt><dd>{profile.question}</dd><dt>Evidence requirements</dt><dd>{profile.evidence.join(' · ')}</dd><dt>Report structure</dt><dd>{profile.reportStructure.join(' → ')}</dd><dt>Governance</dt><dd>{profile.governance.join(' ')}</dd></dl></details>
   <StateMessage loading={structure.loading} error={structure.error}>
    {structure.data&&<form onSubmit={submit}>
     <label className="form-row">Organisational scope <select required value={scopeId} onChange={event=>{retire();setScopeId(event.target.value);}}><option value="">Select a scope</option>{structure.data.nodes.map(node=><option key={node.node_id} value={node.node_id}>{node.display_name}</option>)}</select></label>
     <p className="field-hint">Evidence is limited to approved records you may read. The scope selects which of those passages are used; it does not include parent or child units.</p>
     <label htmlFor="intelligence-question">Business question or decision problem</label><textarea id="intelligence-question" required maxLength={512} value={question} placeholder={profile.question} onChange={event=>{retire();setQuestion(event.target.value);}} />
     <button type="submit" className="admin-button" disabled={busy||!scopeId||!question.trim()}>{busy?'Composing…':'Compose evidence brief →'}</button>
    </form>}
   </StateMessage>
   <button type="button" className="text-button" onClick={()=>{retire();setRevision(value=>value+1);}}>Refresh scopes and clear brief</button>
  </section>
  {busy&&<div className="state-message" role="status"><span className="spinner" />Verifying approved evidence and composing the brief…</div>}
  {!busy&&error&&<div className="state-message state-error" role="alert"><strong>The brief could not be composed</strong><span>{error.message}</span><button type="button" className="text-button" onClick={()=>{setError(null);setRevision(value=>value+1);}}>Refresh scopes</button></div>}
  {!busy&&brief&&!structure.error&&!structure.loading&&(()=>{const summary=briefSummary(brief);const scopeName=structure.data?.nodes.find(node=>node.node_id===brief.scopeId)?.display_name??brief.scopeId;const status=searchStatusInfo((brief as Brief&{searchStatus?:string}).searchStatus??'');return <section className="content-panel brief" aria-live="polite">
    <div className="panel-toolbar"><div><p className="section-kicker">EVIDENCE BRIEF · {brief.profile.name.toUpperCase()} v{brief.profile.version}</p><h2>{brief.question}</h2></div><span className="status-pill status-pending">Deterministic · not AI</span></div>
    <p className="brief-meta">Scope: <strong>{scopeName}</strong> · Search evidence: {status.label}</p>
    <section className="brief-summary" aria-labelledby="brief-summary-title"><h3 id="brief-summary-title">Summary of captured evidence</h3><p>{summary.headline}</p>
      <dl className="brief-stats"><div><dt>Cited passages</dt><dd>{summary.citations}</dd></div><div><dt>Source versions</dt><dd>{summary.sources}</dd></div><div><dt>Dimensions mentioned</dt><dd>{summary.covered.length}/{brief.dimensions.length}</dd></div></dl>
      <p className="field-hint">Generated by counting and listing verified citations. It does not interpret, score or recommend.</p></section>
    <section aria-labelledby="brief-findings"><h3 id="brief-findings">Findings · cited observations</h3>
      {!brief.evidence.length&&<p className="inline-empty">No matching verified citations for this exact scope. This is a context gap, not evidence that no relevant knowledge exists.</p>}
      {brief.evidence.map((item,index)=><article className="citation-row" key={item.record_id}><p className="section-kicker">E{index+1}</p><h4><Link className="knowledge-title" href={item.recordLink}>{item.title}</Link></h4><blockquote className="citation-excerpt">{item.excerpt}</blockquote><p className="citation-meta">Source {item.source_id} · version {item.source_version} · {item.source_location}</p><details><summary>Captured evidence identifiers</summary><dl className="provenance-grid">{['record_id','scope_id','validation_state','source_id','source_version_id','extraction_id','content_sha256'].map(key=><div key={key}><dt>{key}</dt><dd className="mono breakable">{String(item[key as keyof typeof item])}</dd></div>)}</dl></details><Link className="text-link" href={item.sourceLink}>Inspect source provenance →</Link></article>)}
    </section>
    <section aria-labelledby="brief-dimensions"><h3 id="brief-dimensions">Evidence coverage by dimension</h3>
      <div className="table-wrap"><table><thead><tr><th>Dimension</th><th>Captured mentions</th><th>Status</th></tr></thead><tbody>{brief.dimensions.map(dimension=><tr key={dimension.id}><td>{dimension.label}</td><td>{dimension.matches.length?dimension.matches.map(match=>`[${match.citation}] “${match.literal}”`).join(', '):'—'}</td><td><span className={`status-pill ${dimension.matches.length?'status-positive':'status-warning'}`}>{dimension.matches.length?'Mentioned':'Information gap'}</span></td></tr>)}</tbody></table></div>
      <p className="field-hint">Literal word mentions only; a mention is not a finding about that dimension.</p>
    </section>
    <section aria-labelledby="brief-risks"><h3 id="brief-risks">Risks, uncertainties and information gaps</h3><ul>{brief.coverage.gaps.map(item=><li key={item}>{item}</li>)}{brief.limitations.map(item=><li key={item}>{item}</li>)}</ul></section>
    <section aria-labelledby="brief-recommendation"><h3 id="brief-recommendation">Recommendation</h3><p className="panel-copy">BRI does not generate a recommendation from this evidence. The accountable decision owner completes the checklist below.</p>
      <ul className="checklist">{brief.checklist.map(item=><li key={item}>☐ {item}</li>)}</ul></section>
    <div className="export-row"><button type="button" onClick={()=>void run('json')}>Revalidate and export (JSON)</button><button type="button" onClick={()=>void run('markdown')}>Revalidate and export report (Markdown)</button></div>
    <p className="field-hint">Export rereads the exact records first. Any denial or version change hides the brief instead of exporting stale evidence.</p>
  </section>;})()}
  <section className="content-panel ai-panel" aria-labelledby="ai-analysis-title"><div className="panel-toolbar"><div><p className="section-kicker">GOVERNED AI ANALYSIS</p><h2 id="ai-analysis-title">AI-assisted analysis</h2></div><span className="status-pill status-neutral">Not available</span></div>
    <p className="panel-copy">AI-assisted analysis is not connected in this environment. No question or evidence is sent to an external AI service. When qualified, it will run only through BRI’s privacy shield on approved evidence, and its output will be labelled separately from the deterministic brief above.</p></section>
 </>;
}
