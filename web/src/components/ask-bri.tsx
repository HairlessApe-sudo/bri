'use client';

import Link from 'next/link';
import { useRef, useState, type FormEvent } from 'react';
import { useRemote } from '@/components/data-state';
import type { OrganizationStructure } from '@/lib/api';
import { ANSWER_PROFILES, REASONS, answerReportJson, formatAnswerMarkdown, generationLabel, type AnswerResult, maskedSummary, isAiOff } from '@/lib/ai-answers.mjs';
import './ask-bri.css';

type Mode = 'deterministic' | 'gateway' | 'off';
const ERRORS: Record<string, string> = {
  not_enabled: 'Question answering is not enabled in this environment.',
  session: 'Your session has ended. Sign in again to ask a question.',
  denied: 'You are not authorized to use knowledge in this organisation unit.',
  unavailable: 'BRI could not complete the question right now. Nothing was shown; try again.',
  invalid: 'The question could not be sent.',
};

function download(name: string, type: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement('a'); link.href = url; link.download = name; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

export function AskBri({ mode }: { mode: Mode }) {
  const structure = useRemote<OrganizationStructure>('/api/bri/v1/organizations/structure', 0);
  const [scopeId, setScopeId] = useState('');
  const [profileId, setProfileId] = useState(ANSWER_PROFILES[0].id);
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AnswerResult | null>(null);
  const active = useRef<AbortController | null>(null);
  const nodes = structure.data?.nodes ?? [];
  const scopeName = nodes.find(n => n.node_id === (result?.scopeId ?? scopeId))?.display_name;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!scopeId) { setError('Choose an organisation unit.'); return; }
    if (question.trim().length < 3) { setError('Enter a question of 3 to 512 characters.'); return; }
    active.current?.abort();
    const controller = new AbortController(); active.current = controller;
    setBusy(true); setError(null); setResult(null);
    try {
      const response = await fetch('/api/intelligence/answers', {
        method: 'POST', credentials: 'same-origin', signal: controller.signal,
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ question: question.trim(), scope_node_id: scopeId, profile_id: profileId }),
      });
      const body = await response.json().catch(() => null);
      if (!response.ok || !body?.result) setError(body?.message ?? ERRORS[body?.error] ?? ERRORS.unavailable);
      else setResult(body.result as AnswerResult);
    } catch {
      if (!controller.signal.aborted) setError(ERRORS.unavailable);
    } finally {
      if (active.current === controller) { active.current = null; setBusy(false); }
    }
  }

  if (mode === 'off') return <section className="content-panel ask-panel" aria-labelledby="ask-title">
    <p className="section-kicker">ASK BRI</p><h2 id="ask-title">Ask a question</h2>
    <p className="ask-note" role="note">Natural-language questions are implemented and awaiting approval of an AI provider for this environment. Until then, use the evidence briefs below, which are deterministic and not AI.</p>
  </section>;

  const profile = ANSWER_PROFILES.find(p => p.id === profileId)!;
  return <section className="content-panel ask-panel" aria-labelledby="ask-title">
    <div className="panel-toolbar"><div><p className="section-kicker">ASK BRI</p><h2 id="ask-title">Ask a question</h2></div>
      <span className={`ask-mode ask-mode-${mode}`}>{mode === 'gateway' ? 'AI answers · evidence-checked' : 'Test mode · not AI'}</span></div>
    <p className="ask-intro">BRI answers only from approved knowledge you are authorized to read in the organisation unit you choose. Every finding cites its source and its quote is checked against that source before you see it.</p>
    <form className="ask-form" onSubmit={submit} aria-busy={busy}>
      <div className="ask-row">
        <label>Organisation unit
          <select value={scopeId} onChange={e => { setScopeId(e.target.value); setResult(null); }} disabled={structure.loading || busy}>
            <option value="">{structure.loading ? 'Loading units…' : 'Choose a unit'}</option>
            {nodes.map(node => <option key={node.node_id} value={node.node_id}>{node.display_name}</option>)}
          </select></label>
        <label>Intelligence profile
          <select value={profileId} onChange={e => setProfileId(e.target.value)} disabled={busy}>
            {ANSWER_PROFILES.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select></label>
      </div>
      <label className="ask-question">Question
        <textarea value={question} onChange={e => setQuestion(e.target.value)} maxLength={512} rows={3} disabled={busy}
          placeholder="For example: Which conditions must be met before the integration pilot can start?" /></label>
      <div className="ask-actions"><span className="ask-count">{question.length}/512</span>
        <button className="solid-link ask-submit" type="submit" disabled={busy}>{busy ? 'Answering…' : 'Ask BRI'}</button></div>
      {structure.error && <p className="field-error" role="alert">Organisation units could not be loaded. Reload the page.</p>}
      {error && <p className="field-error" role="alert">{error}</p>}
    </form>
    {busy && <p className="ask-progress" role="status">Checking your access, retrieving approved evidence, screening it through the Privacy Shield and composing an answer…</p>}
    {result && <AnswerView result={result} profileName={profile.name} scopeName={scopeName} />}
  </section>;
}

function Cite({ ids }: { ids: string[] }) {
  return <span className="ask-cites">{ids.map(id => <a key={id} href={`#evidence-${id}`} className="ask-cite">{id}</a>)}</span>;
}

function AnswerView({ result, profileName, scopeName }: { result: AnswerResult; profileName: string; scopeName?: string }) {
  const a = result.answer;
  const reason = result.reason ? REASONS[result.reason] ?? 'No answer was produced.' : null;
  const stem = `bri-${result.profile.id}-report-${result.generatedAt.slice(0, 10)}`;
  return <div className="ask-result" aria-live="polite">
    <div className="ask-meta">
      {a && <span className={`ask-badge ask-badge-${result.generation}`}>{generationLabel(result.generation)}</span>}
      <span>{profileName} v{result.profile.version}</span><span>{scopeName ?? result.scopeId}</span>
      <time dateTime={result.generatedAt}>{new Date(result.generatedAt).toLocaleString('en-GB', { timeZone: 'Europe/Amsterdam' })}</time>
      {result.provider?.service && <span>{result.provider.service}{result.provider.configVersion ? ` · configuration ${result.provider.configVersion}` : ''}</span>}
      {result.usage && <span>{(result.usage.inputBytes / 1024).toFixed(1)} KB in · {(result.usage.outputBytes / 1024).toFixed(1)} KB out{result.cost ? ` · est. €${Number(result.cost).toFixed(4)}` : ''}</span>}
    </div>
    {result.status === 'abstained' && isAiOff(result.reason) && <div className="ask-outcome ask-outcome-neutral" role="status"><strong>AI is turned off.</strong> {reason}</div>}
    {result.status === 'abstained' && !isAiOff(result.reason) && <div className="ask-outcome ask-outcome-warning" role="alert"><strong>{result.reason === 'ai_unavailable' ? 'AI unavailable.' : 'No answer shown.'}</strong> {reason}</div>}
    {result.status === 'insufficient_evidence' && <div className="ask-outcome ask-outcome-neutral" role="status"><strong>Insufficient evidence.</strong> {a?.summary ?? reason}</div>}
    {a && result.status === 'answered' && <>
      <section className="ask-block ask-interpretation"><h3>Answer <small>{result.generation === 'external-model' ? 'AI interpretation of the cited evidence' : 'deterministic quotes, no interpretation'}</small></h3><p>{a.summary}</p></section>
      <section className="ask-block"><h3>Findings <small>each quote verified in its source</small></h3>
        <ol className="ask-findings">{a.findings.map((f, i) => <li key={i}><p>{f.text} <Cite ids={f.citations} /></p><blockquote>“{f.quote}”</blockquote></li>)}</ol></section>
      {a.conflicts.length > 0 && <section className="ask-block ask-conflicts"><h3>Conflicting information</h3><ul>{a.conflicts.map((c, i) => <li key={i}>{c.text} <Cite ids={c.citations} /></li>)}</ul></section>}
    </>}
    {a && (a.gaps.length > 0 || a.assumptions.length > 0 || a.humanDecisions.length > 0) && <div className="ask-notes">
      {a.gaps.length > 0 && <section className="ask-block"><h3>Missing information</h3><ul>{a.gaps.map((x, i) => <li key={i}>{x}</li>)}</ul></section>}
      {a.assumptions.length > 0 && <section className="ask-block"><h3>Assumptions</h3><ul>{a.assumptions.map((x, i) => <li key={i}>{x}</li>)}</ul></section>}
      {a.humanDecisions.length > 0 && <section className="ask-block ask-human"><h3>For a human to decide</h3><ul>{a.humanDecisions.map((x, i) => <li key={i}>{x}</li>)}</ul></section>}
    </div>}
    {result.provider?.masked && <p className="ask-note" role="note">The Privacy Shield masked some values before the AI saw them. The AI could not use those values, and quotes were verified against the text it actually received (shown under each source).</p>}
    {result.evidence.length > 0 && <section className="ask-block"><h3>Sources supplied to the answer</h3>
      <ul className="ask-evidence">{result.evidence.map(e => <li key={e.citation} id={`evidence-${e.citation}`}>
        <div><strong>{e.citation}</strong> {e.title}</div>
        <small>{e.sourceLocation} · version {e.sourceVersion} · sha256 {e.sha256.slice(0, 12)}…</small>
        {maskedSummary(e.masked) && <small className="ask-masked">{maskedSummary(e.masked)}</small>}
        <details><summary>Text supplied</summary><p className="ask-evidence-text">{e.text}</p></details>
        <span className="ask-links"><Link href={`/knowledge/${encodeURIComponent(e.recordId)}`}>Open record</Link><Link href={`/sources/${encodeURIComponent(e.recordId)}`}>Source and provenance</Link></span>
      </li>)}</ul></section>}
    {!isAiOff(result.reason) && <div className="ask-exports">
      <button type="button" className="ask-export" onClick={() => download(`${stem}.md`, 'text/markdown;charset=utf-8', formatAnswerMarkdown(result, { scopeName }))}>Export report (Markdown)</button>
      <button type="button" className="ask-export" onClick={() => download(`${stem}.json`, 'application/json', JSON.stringify(answerReportJson(result), null, 2))}>Export report (JSON)</button>
    </div>}
    <p className="ask-note">This answer supports a human decision; it is not a decision. Only authorized, approved knowledge in the selected unit was used.</p>
  </div>;
}
