'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { demoNodes, demoRecords, demoScenario } from '@/lib/demo-data';
import { createEvidenceReport, filterEvidence, intelligenceProfiles, reportText } from '@/lib/demo-intelligence.mjs';
import './demo-intelligence.css';

type EvidenceReport = NonNullable<ReturnType<typeof createEvidenceReport>>;
const initialIds = demoRecords.filter(record => record.status === 'Published').map(record => record.id);

export function IntelligenceDemo() {
  const [profile, setProfile] = useState('decision');
  const [scope, setScope] = useState('all');
  const [question, setQuestion] = useState(intelligenceProfiles[0].prompt);
  const [search, setSearch] = useState('');
  const [selectedIds, setSelectedIds] = useState<string[]>(initialIds);
  const [report, setReport] = useState<EvidenceReport | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const resultRef = useRef<HTMLElement>(null);
  useEffect(() => {
    const requested = new URLSearchParams(window.location.search).get('profile');
    const initial = intelligenceProfiles.find(item => item.id === requested);
    if (initial) { setProfile(initial.id); setQuestion(initial.prompt); }
    return () => { if (timer.current) clearTimeout(timer.current); };
  }, []);
  const scopedRecords = filterEvidence(demoRecords, demoNodes, { scope });
  const visibleRecords = filterEvidence(demoRecords, demoNodes, { scope, search });
  const chosenCount = scopedRecords.filter(record => selectedIds.includes(record.id)).length;

  function invalidate() { setReport(null); setError(''); }
  function reset() {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    setBusy(false); setProfile('decision'); setScope('all'); setQuestion(intelligenceProfiles[0].prompt);
    setSearch(''); setSelectedIds(initialIds); invalidate();
  }
  function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    if (!question.trim()) { setError('Enter a question to match against the fictional evidence.'); return; }
    if (!chosenCount) { setError('Select at least one published context record in this scope.'); return; }
    setError(''); setReport(null); setBusy(true);
    // Brief local pause makes the preparing state visible. No transport or model is involved.
    timer.current = setTimeout(() => {
      try {
        setReport(createEvidenceReport(demoRecords, demoNodes, { profile, scope, question, selectedIds }));
      } catch (reason) { setError(reason instanceof Error ? reason.message : 'Unable to prepare the illustrative report.'); }
      finally { setBusy(false); timer.current = null; }
    }, 350);
  }
  useEffect(() => { if (report) resultRef.current?.focus(); }, [report]);
  function download() {
    if (!report) return;
    const url = URL.createObjectURL(new Blob([reportText(report)], { type: 'text/plain;charset=utf-8' }));
    const link = document.createElement('a'); link.href = url; link.download = `noordlicht-${profile}-illustrative-report.txt`;
    document.body.appendChild(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <section className="demo-intelligence" aria-labelledby="di-title">
    <header className="di-intro"><p className="di-eyebrow">FICTIONAL DEMO / INTELLIGENCE</p><h2 id="di-title">Evidence before conclusions.</h2>
      <p>Explore three ways to frame the same traceable evidence from {demoScenario.name}.</p>
      <div className="di-notice"><strong>Illustrative, not AI.</strong> Fixed fictional records, deterministic keyword matching. No external model, network request, paid service or protected workspace is used.</div>
    </header>
    <form onSubmit={generate} className="di-controls">
      <fieldset disabled={busy} className="di-profile-fieldset"><legend>1. Choose an intelligence profile</legend><div className="di-profiles">
        {intelligenceProfiles.map((item, index) => <label key={item.id} className={`di-profile ${profile === item.id ? 'di-active' : ''}`}>
          <input type="radio" name="intelligence-profile" value={item.id} checked={profile === item.id} onChange={() => { setProfile(item.id); setQuestion(item.prompt); invalidate(); }} />
          <span className="di-number">0{index + 1}</span><strong>{item.title}</strong><small>{item.framing}</small>
        </label>)}
      </div></fieldset>
      <fieldset disabled={busy} className="di-context-fieldset"><legend>2. Set your question and context</legend>
        <div className="di-input-grid"><label>Organisation scope<select value={scope} onChange={event => { setScope(event.target.value); invalidate(); }}><option value="all">All fictional organisation units</option>{demoNodes.map(node => <option key={node.id} value={node.id}>{node.name}</option>)}</select><small>Includes teams below the selected unit.</small></label>
          <label>Question<textarea rows={3} maxLength={1000} value={question} onChange={event => { setQuestion(event.target.value); invalidate(); }} aria-describedby="di-question-help" /><small id="di-question-help">Uses literal English keyword overlap, not semantic analysis. Up to 1,000 characters.</small></label></div>
        <div className="di-context-heading"><div><h3>Published context records</h3><p>{chosenCount} selected in scope · Unpublished and pending records are excluded.</p></div><div className="di-selection"><button type="button" onClick={() => { setSelectedIds([...new Set([...selectedIds, ...scopedRecords.map(record => record.id)])]); invalidate(); }}>Select scope</button><button type="button" onClick={() => { setSelectedIds(selectedIds.filter(id => !scopedRecords.some(record => record.id === id))); invalidate(); }}>Clear scope</button></div></div>
        <label className="di-search">Search context records<input type="search" value={search} onChange={event => setSearch(event.target.value)} placeholder="Search title, source or content" /><small>Search changes the list only; hidden selected records stay selected.</small></label>
        <div className="di-records">{visibleRecords.length ? visibleRecords.map(record => <label className="di-record" key={record.id}><input type="checkbox" checked={selectedIds.includes(record.id)} onChange={event => { setSelectedIds(event.target.checked ? [...selectedIds, record.id] : selectedIds.filter(id => id !== record.id)); invalidate(); }} /><span><strong>{record.title}</strong><small>{record.source} · v{record.version} · {record.location}</small></span><span className="di-status">Published</span></label>) : <p className="di-empty">No published records match this scope and search. Change the scope or clear the search.</p>}</div>
      </fieldset>
      {error && <p className="di-error" role="alert">{error}</p>}
      <div className="di-actions"><button className="di-primary" type="submit" disabled={busy}>{busy ? 'Preparing local evidence…' : 'Generate illustrative report →'}</button><button type="button" onClick={reset}>Reset</button><span role="status" aria-live="polite">{busy ? 'Matching fixed fictional evidence locally.' : 'No information leaves this preview.'}</span></div>
    </form>
    {report ? <section className="di-report" ref={resultRef} tabIndex={-1} aria-labelledby="di-report-title">
      <div className="di-report-heading"><div><p className="di-eyebrow">ILLUSTRATIVE DETERMINISTIC REPORT</p><h3 id="di-report-title">{report.title}</h3></div><button type="button" onClick={download}>Download plain text ↓</button></div>
      <p>{report.method}</p><dl className="di-report-meta"><div><dt>Profile</dt><dd>{report.profile}</dd></div><div><dt>Scope</dt><dd>{demoNodes.find(node => node.id === report.scope)?.name || 'All fictional organisation units'}</dd></div><div><dt>Context</dt><dd>{report.considered} published records considered</dd></div></dl>
      <p className="di-question"><strong>Question (user supplied)</strong><br />{report.question}</p>
      <p className="di-limitation">{report.limitation}</p>
      <h4>Matched evidence · {report.evidence.length} citations</h4>
      {report.evidence.length ? <ol className="di-citations">{report.evidence.map((item, index) => <li key={item.id}><h4><a href={item.href}>[{index + 1}] {item.title} ↗</a></h4><blockquote>{item.snippet}</blockquote><p>{item.source} · version {item.version} · {item.location}</p><small>Matched terms: {item.matchedTerms.join(', ')}</small></li>)}</ol> : <p className="di-empty">No matching published evidence. No answer has been invented. Try another question, broader scope or different context records.</p>}
      <footer>Reusable evidence brief · fictional sources only · verify source context before any real decision.</footer>
    </section> : <div className="di-placeholder"><span aria-hidden="true">↳</span><h3>Your evidence brief starts here.</h3><p>Choose a profile, ask a question and select published context records. The report will quote the fixed evidence with source versions and record links.</p></div>}
  </section>;
}
