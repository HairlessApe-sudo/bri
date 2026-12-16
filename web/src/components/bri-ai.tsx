'use client';

import { useEffect, useMemo, useState } from 'react';
import { call, unitTree, type Unit } from '@/lib/workspace-client';

type Finding = { text: string; citations: string[]; quote?: string };
type AnswerBody = { summary?: string; findings?: Finding[]; conflicts?: unknown[]; gaps?: string[]; assumptions?: string[]; human_decisions?: string[] };
type Evidence = { citation: string; title: string; source_location: string; source_version: string; text: string; source_id: string };
type Result = { status: string; reason: string | null; generation: string; answer: AnswerBody | null; evidence: Evidence[] };

const REASONS: Record<string, string> = {
  no_matching_evidence: 'BRI found no published knowledge you can read that matches this question. BRI does not answer without supporting knowledge.',
  ai_disabled: 'BRI AI is switched off for your organisation.',
  ai_unavailable: 'BRI AI is not available right now. Try again later.',
  custom_ai_unavailable: 'Your organisation’s own AI service is not available right now.',
};

export function BriAi({ libraryEnabled }: { libraryEnabled: boolean }) {
  const [units, setUnits] = useState<(Unit & { depth: number })[]>([]);
  const [scope, setScope] = useState('');
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [asked, setAsked] = useState('');
  const [loaded, setLoaded] = useState(!libraryEnabled);
  useEffect(() => {
    if (!libraryEnabled) return;
    void call<{ units: Unit[]; permissions: Record<string, string[]> }>('library?status=published').then(r => {
      setLoaded(true);
      if (!r.ok || !r.data) { setError('Your knowledge could not be loaded. Reload the page to try again.'); return; }
      const covered = new Set(r.data.permissions['knowledge:read'] ?? []);
      // The units where reading was granted (the top of each covered branch): answers use that unit and everything below it.
      const tree = unitTree(r.data.units).filter(u => covered.has(u.node_id) && !(u.parent_node_id && covered.has(u.parent_node_id)));
      setUnits(tree); setScope(tree[0]?.node_id ?? '');
    });
  }, [libraryEnabled]);
  const examples = useMemo(() => ['What is our procedure for onboarding a new employee?', 'Which policy applies to working from home?'], []);

  async function ask(event: React.FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (!text) { setError('Type a question first.'); return; }
    if (!scope) { setError('You have no knowledge to ask about yet.'); return; }
    setBusy(true); setError(null); setResult(null); setAsked(text);
    const r = await call<Result>('intelligence/answers', { method: 'POST', body: { question: text, scope_node_id: scope, profile_id: 'decision-support' } });
    setBusy(false);
    if (r.ok && r.data) { setResult(r.data); return; }
    setError(r.status === 404 ? 'BRI AI is not available for your organisation yet. Contact Black Raven Studios to enable it.'
      : r.status === 503 ? 'BRI AI is not configured yet. Your administrators and Black Raven Studios have been told; try again later.'
      : r.status === 429 ? 'Too many questions in a short time. Wait a moment and try again.' : r.detail);
  }

  const testMode = result?.generation === 'deterministic';
  return <div className="ws-page">
    <section className="ws-panel" aria-labelledby="ask-title">
      <h2 id="ask-title">Ask a question</h2>
      <p className="ws-muted">BRI AI answers only from published knowledge you are allowed to read, and shows the sources it used. If there is not enough knowledge, it says so instead of guessing.</p>
      <form className="ws-form" onSubmit={ask} noValidate>
        <label>Your question<textarea rows={3} maxLength={512} value={question} onChange={e => setQuestion(e.target.value)} placeholder={examples[0]} /></label>
        {units.length > 1 && <label>Search in<select value={scope} onChange={e => setScope(e.target.value)}>{units.map(u => <option key={u.node_id} value={u.node_id}>{u.name} and its teams</option>)}</select></label>}
        <div className="ws-actions"><button className="ws-button" type="submit" disabled={busy || !loaded || !question.trim()}>{busy ? 'Searching your knowledge…' : loaded ? 'Ask BRI' : 'Loading…'}</button>
          <span className="ws-muted">{question.length}/512</span></div>
      </form>
      {busy && <div className="ws-thinking" role="status" aria-live="polite"><span className="spinner" aria-hidden="true" /> Reading the published knowledge you can access…</div>}
      {error && <p className="ws-notice error" role="alert">{error}</p>}
    </section>

    {result && <section className="ws-panel ws-answer" aria-labelledby="answer-title" aria-live="polite">
      <h2 id="answer-title">Answer</h2>
      <p className="ws-question">“{asked}”</p>
      {testMode && <p className="ws-notice warning" role="note"><strong>Test mode — this is not AI.</strong> BRI is running its test responder: it only quotes matching sources and does not interpret them.</p>}
      {result.status === 'answered' && result.answer ? <>
        {result.answer.summary && <p className="ws-summary">{result.answer.summary}</p>}
        <ol className="ws-findings">{(result.answer.findings ?? []).map((f, i) => <li key={i}>
          <p>{f.text} {f.citations.map(c => <a key={c} className="ws-cite" href={`#source-${c}`}>[{c}]</a>)}</p>
          {f.quote && <blockquote>{f.quote}</blockquote>}</li>)}</ol>
        {!!result.answer.gaps?.length && <><h3>Gaps</h3><ul className="ws-list">{result.answer.gaps.map((g, i) => <li key={i}>{g}</li>)}</ul></>}
        {!!result.answer.human_decisions?.length && <><h3>For you to decide</h3><ul className="ws-list">{result.answer.human_decisions.map((g, i) => <li key={i}>{g}</li>)}</ul></>}
      </> : <p className="ws-empty" role="status">{REASONS[result.reason ?? ''] ?? 'BRI could not answer this question from your organisation’s knowledge.'}</p>}
      {result.evidence.length > 0 && <><h3>Sources</h3><ul className="ws-sources">{result.evidence.map(e => <li key={e.citation} id={`source-${e.citation}`}>
        <span className="ws-cite">[{e.citation}]</span> <a href={`/library/${e.source_id}`}>{e.title}</a> <small className="ws-muted">{e.source_location} · {e.source_version}</small></li>)}</ul></>}
    </section>}
    {!result && !busy && loaded && units.length === 0 && libraryEnabled && <p className="ws-empty">There is no published knowledge you can read yet. Once your organisation publishes knowledge in the library, you can ask about it here.</p>}
  </div>;
}
