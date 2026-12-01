'use client';

import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { demoRecords, demoNodes, demoClassifications, demoScenario, type DemoRecord } from '@/lib/demo-data';
import { filterKnowledge, validateSubmission, reviewSubmission, csvMetadataCell } from '@/lib/demo-knowledge-state.mjs';
import './demo-knowledge.css';

const views = [['overview','Overview'],['find','Find knowledge'],['submit','Submit knowledge'],['submissions','My submissions'],['reviews','Reviews'],['classification','Classification'],['corrections','Corrections'],['status','Status & governance']] as const;
type View = typeof views[number][0];
type Proposal = { id: string; recordId: string; kind: 'Correction' | 'Classification'; description: string; status: string };
type LocalState = { records: DemoRecord[]; proposals: Proposal[] };
const storageKey = 'bri-fictional-knowledge-v1';
const blankForm = { title:'',description:'',nodeId:'',classification:'',source:'',location:'',reviewDate:'',content:'' };
const unitName = (id: string) => demoNodes.find(node => node.id === id)?.name || id;
const isView = (value: string | null): value is View => views.some(([id]) => id === value);

export function KnowledgeDemo({ initialRecordId, initialView = 'overview' }: { initialRecordId?: string; initialView?: View }) {
 const [view,setView] = useState<View>(initialView);
 const [recordId,setRecordId] = useState<string | null>(initialRecordId || null);
 const [local,setLocal] = useState<LocalState>({records:[],proposals:[]});
 const [ready,setReady] = useState(false);
 const [feedback,setFeedback] = useState('');
 const [filters,setFilters] = useState({keyword:'',classification:'',status:'',unit:''});
 const [selected,setSelected] = useState<string[]>([]);
 const [form,setForm] = useState(blankForm);
 const [errors,setErrors] = useState<Record<string,string>>({});
 const [confirm,setConfirm] = useState(false);
 const [reviewId,setReviewId] = useState('software-request');
 const [actor,setActor] = useState('Demo reviewer · Records steward');
 const [note,setNote] = useState('');
 const [proposalId,setProposalId] = useState('metadata-correction');
 const [proposalText,setProposalText] = useState('');
 const [proposedClass,setProposedClass] = useState('Guidance');
 const [detailTab,setDetailTab] = useState('content');
 const records = [...demoRecords.filter(item => !local.records.some(override => override.id === item.id)),...local.records];
 const record = records.find(item => item.id === recordId);
 const pending = records.filter(item => item.status === 'Pending review');
 const review = records.find(item => item.id === reviewId);
 const visible = filterKnowledge(records,filters);
 const myRecords = records.filter(item => item.author === 'Demo contributor');

 useEffect(() => {
  const readLocation = () => {
   const params = new URLSearchParams(window.location.search);
   const requested = params.get('view');
   if (isView(requested)) setView(requested);
   setRecordId(params.get('record') || initialRecordId || null);
  };
  readLocation();
  window.addEventListener('popstate',readLocation);
  try {
   const value = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
   if (value && Array.isArray(value.records) && Array.isArray(value.proposals) && value.records.every((item: DemoRecord) => typeof item.id === 'string' && Array.isArray(item.history))) setLocal(value);
  } catch { setFeedback('Session storage is unavailable or invalid. You can still explore this fictional demo.'); }
  setReady(true);
  return () => window.removeEventListener('popstate',readLocation);
 },[initialRecordId]);
 useEffect(() => {
  if (!ready) return;
  try { sessionStorage.setItem(storageKey,JSON.stringify(local)); }
  catch { setFeedback('Changes remain in memory only; this browser could not save the demo session.'); }
 },[local,ready]);

 function navigate(next: View, id?: string) {
  setView(next); setRecordId(id || null); setDetailTab('content'); setFeedback('');
  const query = new URLSearchParams({view:next});
  if (id) query.set('record',id);
  window.history.pushState(null,'',`/preview/knowledge?${query}`);
 }
 function saveRecord(item: DemoRecord) { setLocal(previous => ({...previous,records:[...previous.records.filter(existing => existing.id !== item.id),item]})); }
 function submit(event: FormEvent) {
  event.preventDefault();
  const problems = validateSubmission(form);
  if (!demoNodes.some(node => node.id === form.nodeId)) problems.nodeId = 'Select an organisational unit.';
  if (!demoClassifications.includes(form.classification)) problems.classification = 'Select a classification.';
  setErrors(problems);
  if (Object.keys(problems).length) { setFeedback('Complete the highlighted required metadata before continuing.'); return; }
  if (!confirm) { setConfirm(true); setFeedback('Review the metadata below. No file has been read or uploaded.'); return; }
  const id = `demo-${crypto.randomUUID()}`;
  const item: DemoRecord = {...form,id,status:'Pending review',version:'0.1-draft',format:form.source.toLowerCase().endsWith('.csv')?'CSV':'XLSX',author:'Demo contributor',reviewer:'Unassigned fictional reviewer',submittedDate:'Demo session',effectiveDate:null,evidence:[form.content],history:[{date:'Demo session',action:'Metadata submitted (local simulation)',actor:'Demo contributor'}]};
  saveRecord(item); setForm(blankForm); setConfirm(false); navigate('submissions',id); setFeedback('Fictional submission saved in this browser session. It is pending simulated independent review, not published.');
 }
 function decide(decision: string) {
  if (!review) return;
  try { saveRecord(reviewSubmission(review,actor,decision,note)); setNote(''); setFeedback(decision === 'validate' ? 'Simulated review recorded as Validated. Publication is unavailable in this demo; nothing was published.' : 'Simulated changes requested. The submitter can revise and resubmit in My submissions.'); }
  catch (error) { setFeedback(error instanceof Error ? error.message : 'Review could not be recorded.'); }
 }
 function propose(kind: Proposal['kind']) {
  if (!proposalText.trim()) { setFeedback('Describe the proposed change and its source rationale.'); return; }
  const description = kind === 'Classification' ? `${proposedClass}: ${proposalText.trim()}` : proposalText.trim();
  setLocal(previous => ({...previous,proposals:[...previous.proposals,{id:crypto.randomUUID(),recordId:proposalId,kind,description,status:'Pending review'}]}));
  setProposalText(''); setFeedback('Proposal saved locally for fictional review. The source record, classification and access rights are unchanged.');
 }
 function exportSelection() {
  if (!selected.length) { setFeedback('Select at least one record to export its fictional metadata.'); return; }
  const quote = csvMetadataCell;
  const rows = [['id','title','classification','status','unit','source','version'],...records.filter(item => selected.includes(item.id)).map(item => [item.id,item.title,item.classification,item.status,unitName(item.nodeId),item.source,item.version])];
  const url = URL.createObjectURL(new Blob(['Fictional BRI demo metadata; not original source bytes\r\n'+rows.map(row => row.map(quote).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
  const link = document.createElement('a'); link.href = url; link.download = 'fictional-knowledge-selection.csv'; link.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
  setFeedback('Fictional selected metadata exported locally as CSV. Original CSV/XLSX source bytes are not available.');
 }
 const navLink = (next: View, children: ReactNode) => <a href={`/preview/knowledge?view=${next}`} onClick={event => {event.preventDefault();navigate(next);}}>{children}</a>;
 const recordLink = (item: DemoRecord) => <a href={`/preview/knowledge?record=${encodeURIComponent(item.id)}`} onClick={event => {event.preventDefault();navigate(view,item.id);}}>{item.title}<span aria-hidden="true"> ↗</span></a>;
 function recordTable(items: DemoRecord[], selectable = false) {
  return items.length ? <div className="dk-table-wrap"><table><caption className="dk-sr">Fictional knowledge records</caption><thead><tr>{selectable && <th>Select</th>}<th>Knowledge record</th><th>Classification</th><th>Unit</th><th>Status</th><th>Version</th></tr></thead><tbody>{items.map(item => <tr key={item.id}>{selectable && <td><input aria-label={`Select ${item.title}`} type="checkbox" checked={selected.includes(item.id)} onChange={event => setSelected(previous => event.target.checked ? [...previous,item.id] : previous.filter(id => id !== item.id))}/></td>}<td>{recordLink(item)}<small>{item.description}</small></td><td>{item.classification}</td><td>{unitName(item.nodeId)}</td><td><span className={`dk-badge ${item.status === 'Published'?'dk-published':''}`}>{item.status}</span></td><td>{item.version}</td></tr>)}</tbody></table></div> : <div className="dk-empty"><h3>No matching knowledge</h3><p>Try a different keyword, broaden the filters, or create a fictional submission.</p><button onClick={()=>setFilters({keyword:'',classification:'',status:'',unit:''})}>Reset filters</button></div>;
 }
 const proposalList = (kind: Proposal['kind']) => <div className="dk-proposals">{local.proposals.filter(item => item.kind === kind).map(item => <article key={item.id}><strong>{records.find(record => record.id === item.recordId)?.title || item.recordId}</strong><p>{item.description}</p><span className="dk-badge">{item.status}</span>{item.status === 'Pending review' && <button onClick={()=>{setLocal(previous=>({...previous,proposals:previous.proposals.map(proposal=>proposal.id===item.id?{...proposal,status:'Withdrawn locally'}:proposal)}));setFeedback('Proposal withdrawn locally. Original record unchanged.');}}>Withdraw proposal</button>}</article>)}</div>;

 return <div className="demo-knowledge">
  <div className="dk-notice"><strong>Fictional knowledge workspace</strong><span>Static Noordlicht examples · browser-session changes only · no API, file upload or signed-in identity.</span></div>
  <nav className="dk-tabs" aria-label="Knowledge workspace">{views.map(([id,label])=><a key={id} href={`/preview/knowledge?view=${id}`} aria-current={view === id?'page':undefined} onClick={event=>{event.preventDefault();navigate(id);}}>{label}{id === 'reviews' && <span>{pending.length}</span>}</a>)}</nav>
  <div className="dk-feedback" role="status" aria-live="polite">{feedback}</div>
  {recordId && <section className="content-panel dk-detail" aria-label="Knowledge record detail">
   <div className="dk-panel-heading"><div><p className="section-kicker">RECORD / FICTIONAL EVIDENCE</p><h2>{record?.title || 'Record not found'}</h2></div><button onClick={()=>navigate(view)}>Close detail ×</button></div>
   {record ? <><div className="dk-meta-line"><span className="dk-badge">{record.status}</span><span>{record.classification}</span><span>{unitName(record.nodeId)}</span><span>Version {record.version}</span></div><p>{record.description}</p>
    <div className="dk-segmented" aria-label="Record detail sections">{['content','source','version','provenance'].map(tab=><button key={tab} aria-pressed={detailTab===tab} onClick={()=>setDetailTab(tab)}>{tab === 'source'?'Source & location':tab === 'version'?'Version & lifecycle':tab === 'provenance'?'Provenance & history':'Knowledge content'}</button>)}</div>
    {detailTab === 'content' && <><p className="dk-record-content">{record.content}</p><h3>Evidence excerpts</h3>{record.evidence.map((evidence,index)=><blockquote key={index}>{evidence}<cite>{record.source} · {record.location}</cite></blockquote>)}</>}
    {detailTab === 'source' && <><dl className="dk-definition"><dt>Source filename</dt><dd>{record.source}</dd><dt>Source format</dt><dd>{record.format} · illustrative reference only</dd><dt>Exact location</dt><dd>{record.location}</dd><dt>Organisation context</dt><dd>{unitName(record.nodeId)}</dd><dt>Original bytes / hash</dt><dd>Not supplied in this static fixture. No hash or extraction verification is claimed.</dd></dl><p>No original file download or parser is connected. CSV/XLSX references show where source context would be retained.</p></>}
    {detailTab === 'version' && <><dl className="dk-definition"><dt>Version</dt><dd>{record.version}</dd><dt>Submitted</dt><dd>{record.submittedDate}</dd><dt>Effective from</dt><dd>{record.effectiveDate || 'Not effective — publication not completed'}</dd><dt>Review due</dt><dd>{record.reviewDate}</dd><dt>Fictional author</dt><dd>{record.author}</dd><dt>Fictional reviewer</dt><dd>{record.reviewer}</dd></dl><p>Review and publication are separate decisions. No restore, source overwrite or publication is available in this demo.</p></>}
    {detailTab === 'provenance' && <><p>Illustrative fixture history, not a backend audit log. Local actions are labelled as simulations.</p><ol className="dk-timeline">{record.history.map((event,index)=><li key={index}><strong>{event.action}</strong><span>{event.date} · {event.actor}</span></li>)}</ol><p>Classification gives context; it never grants access.</p></>}
    <div className="dk-actions"><button onClick={()=>{setProposalId(record.id);navigate('corrections');}}>Propose a correction</button><button onClick={()=>{setProposalId(record.id);navigate('classification');}}>Review classification</button></div>
   </> : <p>This ID is not in the fictional fixture or this browser session. {navLink('find','Find available knowledge →')}</p>}
  </section>}

  {view === 'overview' && <><section className="dk-hero content-panel"><div><p className="section-kicker">CONTEXT, NOT JUST CONTENT</p><h2>Knowledge you can trace.</h2><p>Connect everyday guidance to its responsible team, original reference and review history.</p><div className="dk-actions">{navLink('find','Find knowledge →')}{navLink('submit','Submit a record →')}</div></div><div className="dk-hero-note"><span>DEMONSTRATION SNAPSHOT</span><strong>{demoScenario.name}</strong><small>As of {demoScenario.asOf} · all people and records are fictional</small></div></section><div className="dk-stats">{[['Knowledge records',records.length,'find'],['Published fixtures',records.filter(item=>item.status==='Published').length,'find'],['Awaiting review',pending.length,'reviews'],['Local proposals',local.proposals.filter(item=>item.status==='Pending review').length,'corrections']].map(([label,count,target])=><button key={label} onClick={()=>navigate(target as View)}><span>{label}</span><strong>{count}</strong><small>Explore →</small></button>)}</div><section className="content-panel"><div className="dk-panel-heading"><div><p className="section-kicker">START WITH THE SOURCE</p><h2>Selected knowledge</h2></div>{navLink('find','Browse all →')}</div>{recordTable(records.slice(0,4))}</section><section className="content-panel dk-callout"><h3>Validation is not publication.</h3><p>Explore independent review with fictional actors. A validated submission remains unpublished; publication is not connected in this preview.</p>{navLink('status','Understand the lifecycle →')}</section></>}

  {view === 'find' && <section className="content-panel"><div className="dk-panel-heading"><div><p className="section-kicker">DISCOVER / TRACE / REUSE</p><h2>Find knowledge</h2></div><button onClick={exportSelection}>Export selected metadata ({selected.length})</button></div><div className="dk-filters"><label>Keyword<input value={filters.keyword} placeholder="Search title, content or source…" onChange={event=>setFilters({...filters,keyword:event.target.value})}/></label><label>Classification<select value={filters.classification} onChange={event=>setFilters({...filters,classification:event.target.value})}><option value="">All classifications</option>{demoClassifications.map(value=><option key={value}>{value}</option>)}</select></label><label>Status<select value={filters.status} onChange={event=>setFilters({...filters,status:event.target.value})}><option value="">All statuses</option>{['Published','Pending review','Validated','Changes requested'].map(value=><option key={value}>{value}</option>)}</select></label><label>Organisational unit<select value={filters.unit} onChange={event=>setFilters({...filters,unit:event.target.value})}><option value="">All units</option>{demoNodes.map(node=><option value={node.id} key={node.id}>{node.name}</option>)}</select></label></div><div className="dk-result-summary"><span>{visible.length} matching records · {selected.length} selected across filters</span><button onClick={()=>{setFilters({keyword:'',classification:'',status:'',unit:''});setSelected([]);setFeedback('Filters and selection reset.');}}>Reset all</button></div>{recordTable(visible,true)}</section>}

  {view === 'submit' && <section className="content-panel"><p className="section-kicker">LOCAL DEMONSTRATION / METADATA INTAKE</p><h2>{confirm?'Review your fictional submission':'Submit knowledge'}</h2><p>Describe a fictional CSV or XLSX source. This form does not select, read, parse or upload a file. Required metadata is checked only in this browser.</p><ol className="dk-steps"><li aria-current={!confirm?'step':undefined}>1 · Describe source</li><li aria-current={confirm?'step':undefined}>2 · Confirm metadata</li><li>3 · Pending simulated review</li></ol><form noValidate onSubmit={submit}>{confirm ? <><dl className="dk-definition">{Object.entries(form).map(([key,value])=><div key={key}><dt>{key}</dt><dd>{key==='nodeId'?unitName(value):value}</dd></div>)}</dl><p><strong>Fictional submitter: Demo contributor.</strong> This is a scenario actor, not an authenticated user. Confirmation does not validate or publish knowledge.</p></> : <div className="dk-form-grid">{Object.entries(blankForm).map(([key])=><label key={key} className={['description','content'].includes(key)?'dk-wide':''}>{({title:'Record title',description:'Description / purpose',nodeId:'Responsible unit',classification:'Classification',source:'Illustrative source filename (.csv / .xlsx)',location:'Source location (sheet / cells / rows)',reviewDate:'Review due date',content:'Fictional knowledge text'} as Record<string,string>)[key]} <span aria-hidden="true">*</span>{key === 'nodeId' ? <select aria-invalid={Boolean(errors[key])} value={form.nodeId} onChange={event=>setForm({...form,nodeId:event.target.value})}><option value="">Select unit</option>{demoNodes.map(node=><option key={node.id} value={node.id}>{node.name}</option>)}</select> : key === 'classification' ? <select aria-invalid={Boolean(errors[key])} value={form.classification} onChange={event=>setForm({...form,classification:event.target.value})}><option value="">Select classification</option>{demoClassifications.map(value=><option key={value}>{value}</option>)}</select> : ['description','content'].includes(key) ? <textarea aria-invalid={Boolean(errors[key])} value={form[key as keyof typeof form]} onChange={event=>setForm({...form,[key]:event.target.value})} rows={key==='content'?5:2}/> : <input aria-invalid={Boolean(errors[key])} type={key==='reviewDate'?'date':'text'} value={form[key as keyof typeof form]} onChange={event=>setForm({...form,[key]:event.target.value})}/>} {errors[key] && <small className="dk-error">{errors[key]}</small>}</label>)}</div>}<div className="dk-actions">{confirm && <button type="button" onClick={()=>setConfirm(false)}>Back to metadata</button>}<button className="dk-primary" type="submit">{confirm?'Confirm local submission':'Review metadata →'}</button></div></form></section>}

  {view === 'submissions' && <section className="content-panel"><div className="dk-panel-heading"><div><p className="section-kicker">FICTIONAL ACTOR / DEMO CONTRIBUTOR</p><h2>My submissions</h2></div>{navLink('submit','New submission →')}</div><p>“My” refers only to the local Demo contributor scenario, not an account or authenticated ownership.</p>{myRecords.length ? recordTable(myRecords) : <div className="dk-empty"><h3>No local submissions yet</h3><p>Create a metadata-only submission to walk through the lifecycle.</p>{navLink('submit','Submit fictional knowledge →')}</div>}{myRecords.filter(item=>item.status === 'Changes requested').map(item=><div className="dk-revision" key={item.id}><h3>Revise: {item.title}</h3><p>{item.history.at(-1)?.action}</p><button onClick={()=>{setForm({title:item.title,description:item.description,nodeId:item.nodeId,classification:item.classification,source:item.source,location:item.location,reviewDate:item.reviewDate,content:item.content});setConfirm(false);setErrors({});navigate('submit');setFeedback('Metadata copied into a new revision draft. Confirming creates a new local submission; the earlier review history is retained.');}}>Prepare revised submission</button></div>)}</section>}

  {view === 'reviews' && <section className="content-panel"><p className="section-kicker">INDEPENDENT REVIEW / LOCAL SIMULATION</p><h2>Review queue</h2><p>Choose a fictional scenario actor, inspect source context and leave a rationale. Actor selection is not Auth, a role grant, or backend validation.</p>{recordTable(pending)}<div className="dk-review-form"><label>Record to review<select value={reviewId} onChange={event=>{setReviewId(event.target.value);setNote('');}}><option value="">Select pending record</option>{pending.map(item=><option key={item.id} value={item.id}>{item.title}</option>)}{review && review.status !== 'Pending review' && <option value={review.id}>{review.title} · {review.status}</option>}</select></label><label>Fictional reviewing actor<select value={actor} onChange={event=>setActor(event.target.value)}><option>Demo reviewer · Records steward</option><option>Demo reviewer · Portfolio assessor</option><option>Demo contributor</option></select></label>{review && <div className="dk-review-context"><strong>Submitted by {review.author}</strong><p>{review.content}</p><span>{review.source} · {review.location} · v{review.version}</span><p>{recordLink(review)}</p></div>}<label>Review rationale (required)<textarea value={note} onChange={event=>setNote(event.target.value)} placeholder="Explain source checks or changes needed…" rows={3}/></label><div className="dk-actions"><button className="dk-primary" disabled={!review || review.status !== 'Pending review'} onClick={()=>decide('validate')}>Simulate validation</button><button disabled={!review || review.status !== 'Pending review'} onClick={()=>decide('return')}>Request changes</button><button disabled title="Publication is unavailable in this demo">Publish — unavailable</button></div><small>No review action publishes a record. Independence is a local demonstration rule, not verified identity.</small></div></section>}

  {(view === 'classification' || view === 'corrections') && <section className="content-panel"><p className="section-kicker">GOVERNANCE / PROPOSE, DON’T OVERWRITE</p><h2>{view==='classification'?'Classification workspace':'Correction proposals'}</h2><p>{view==='classification'?'Classification describes purpose and relevance, never access. Propose a change with source rationale; the original fixture stays unchanged.':'Keep corrections accountable: describe the error, replacement and supporting source. Local proposals do not edit the source or publish a replacement.'}</p>{view==='classification' && <div className="dk-class-grid">{demoClassifications.map(value=><button key={value} onClick={()=>{setFilters({keyword:'',classification:value,status:'',unit:''});navigate('find');}}><strong>{value}</strong><span>{records.filter(item=>item.classification===value).length} records →</span></button>)}</div>}<div className="dk-review-form"><label>Target record<select value={proposalId} onChange={event=>setProposalId(event.target.value)}>{records.map(item=><option key={item.id} value={item.id}>{item.title}</option>)}</select></label>{view==='classification' && <label>Proposed classification<select value={proposedClass} onChange={event=>setProposedClass(event.target.value)}>{demoClassifications.map(value=><option key={value}>{value}</option>)}</select></label>}<label>{view==='classification'?'Why does this classification fit?':'Correction and source rationale'}<textarea value={proposalText} onChange={event=>setProposalText(event.target.value)} rows={3} placeholder="Describe a fictional change and the source context…"/></label><button className="dk-primary" onClick={()=>propose(view==='classification'?'Classification':'Correction')}>Save local proposal</button></div><h3>Local {view==='classification'?'classification':'correction'} proposals</h3>{!local.proposals.some(item=>item.kind===(view==='classification'?'Classification':'Correction')) && <p>No proposals yet. Approved records remain unchanged.</p>}{proposalList(view==='classification'?'Classification':'Correction')}</section>}

  {view === 'status' && <section className="content-panel"><p className="section-kicker">LIFECYCLE / EXPLICIT BOUNDARIES</p><h2>From contribution to trusted context</h2><div className="dk-lifecycle">{[['Pending review','Metadata supplied; awaiting an independent review.'],['Changes requested','Clarification is needed. The submitter prepares a revised submission.'],['Validated','Review recorded; not permission to publish.'],['Published','Existing fictional fixture state only. No local action can enter this state.']].map(([title,description])=><article key={title}><span className="dk-badge">{title}</span><p>{description}</p><strong>{records.filter(item=>item.status===title).length} records</strong></article>)}</div><div className="dk-callout"><h3>Publication unavailable in this demo</h3><p>Publication is a separate governance decision and remains disabled. Simulated reviews do not establish server validation, authorization, a verified audit event or publication.</p><button disabled>Publication unavailable</button></div><details><summary>What is retained in this demo?</summary><p>Source filename, format, location, version, organisational unit, fictional author/reviewer and illustrative history. Original file bytes, extraction runs, hashes and backend provenance are not provided.</p></details><details><summary>What stays local?</summary><p>Submissions, simulated review outcomes and proposals use sessionStorage in this browser tab. They are never sent to an API. Closing the browser session may clear them. Filters and selection remain in memory.</p></details><details><summary>Does classification change access?</summary><p>No. Classification is descriptive metadata; this public fictional preview cannot grant roles or read permissions.</p></details><div className="dk-actions"><button onClick={()=>{setLocal({records:[],proposals:[]});setSelected([]);setRecordId(null);setForm(blankForm);setConfirm(false);setErrors({});setNote('');setFeedback('Local fictional changes cleared. Static source fixtures are unchanged.');}}>Reset fictional session changes</button></div></section>}
 </div>;
}
