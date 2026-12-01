'use client';

import Link from 'next/link';
import { useState } from 'react';
import { demoRecords, demoNodes, demoNode, demoScenario } from '@/lib/demo-data';

export function DashboardDemo() {
  const [unit, setUnit] = useState('all');
  const records = demoRecords.filter(r => unit === 'all' || r.nodeId === unit);
  const published = records.filter(r => r.status === 'Published');
  const pending = records.filter(r => r.status === 'Pending review');
  const attention = records.filter(r => r.reviewDate <= demoScenario.asOf);
  const activity = records.flatMap(r => r.history.map(h => ({...h, record: r}))).sort((a,b) => b.date.localeCompare(a.date)).slice(0,5);
  return <div className="demo-dashboard">
    <section className="demo-context"><div><p className="section-kicker">MUNICIPAL KNOWLEDGE WORKSPACE</p><h2>{demoScenario.name}</h2><p>Connect service delivery, organisational context and the evidence behind decisions.</p></div><label>Organisation context<select value={unit} onChange={e => setUnit(e.target.value)}><option value="all">All example units</option>{demoNodes.map(n => <option key={n.id} value={n.id}>{n.name}</option>)}</select></label></section>
    <div className="demo-metrics" aria-label="Fictional dataset summary">
      {[['Published knowledge',published.length,'Available example evidence'],['Pending reviews',pending.length,'Independent validation needed'],['Review date reached',attention.length,`As of ${demoScenario.asOf}`],['Organisation units',unit === 'all' ? demoNodes.length : 1,'Read-only municipal structure']].map(([label,count,copy]) => <div key={String(label)}><span>{label}</span><strong>{count}</strong><small>{copy}</small></div>)}
    </div>
    <div className="demo-dashboard-grid">
      <section className="content-panel"><div className="panel-toolbar"><h2>Knowledge requiring attention</h2><Link className="text-link" href="/preview/knowledge?view=reviews">Open review queue →</Link></div>
        {pending.length+attention.length ? <>{pending.map(r => <Link key={r.id} className="demo-record-link" href={`/preview/knowledge?record=${r.id}`}><div><strong>{r.title}</strong><small>{demoNode(r.nodeId)?.name}</small></div><span className="demo-status attention">Review pending</span></Link>)}{attention.map(r => <Link key={r.id} className="demo-record-link" href={`/preview/knowledge?record=${r.id}`}><div><strong>{r.title}</strong><small>Review due {r.reviewDate}</small></div><span className="demo-status attention">Date reached</span></Link>)}</> : <div className="demo-empty"><strong>No attention items in this example scope.</strong><p>Choose another organisational unit or open all example units.</p></div>}
      </section>
      <section className="content-panel"><div className="panel-toolbar"><h2>Recent activity</h2><span className="demo-status">Fictional history</span></div><ol className="demo-timeline">{activity.map((a,i) => <li key={`${a.record.id}-${i}`}><time>{a.date}</time><div><strong>{a.action}</strong><Link href={`/preview/knowledge?record=${a.record.id}`}>{a.record.title}</Link><small>{a.actor} · fictional workflow event</small></div></li>)}</ol>{!activity.length && <p className="inline-empty">No events in this example scope.</p>}</section>
    </div>
    <section className="content-panel"><div className="panel-toolbar"><h2>From knowledge to a decision</h2><Link className="text-link" href="/preview/intelligence">Open Intelligence →</Link></div><div className="demo-capabilities"><div><span className="section-kicker">DECISION SUPPORT</span><h3>Which evidence should inform this decision?</h3><p>Compare a request with approved policy and historical decisions.</p><Link className="text-link" href="/preview/intelligence?profile=decision">Explore decision support →</Link></div><div><span className="section-kicker">SOFTWARE & PORTFOLIO</span><h3>Assess the next software request.</h3><p>Inspect service needs, portfolio overlap and information ownership.</p><Link className="text-link" href="/preview/intelligence?profile=portfolio">Explore portfolio assessment →</Link></div><div><span className="section-kicker">STRATEGIC PLANNING</span><h3>Connect today's choices to long-term priorities.</h3><p>Build a transparent evidence context, not an unexplained AI answer.</p><Link className="text-link" href="/preview/intelligence?profile=strategy">Explore planning →</Link></div></div></section>
    <div className="demo-quick-actions"><Link className="solid-link" href="/preview/knowledge?view=submit">Try a local submission →</Link><Link className="demo-secondary" href="/preview/organization">Explore organisation</Link><Link className="demo-secondary" href="/preview/knowledge">Find evidence</Link></div>
    <p className="demo-footnote">Counts are calculated from the isolated fictional dataset, not live municipal metrics. Browser-only workflow changes are visible in Knowledge; this overview uses the original scenario baseline.</p>
  </div>;
}
