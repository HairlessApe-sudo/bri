'use client';

import Link from 'next/link';
import { useEffect, useMemo, useState } from 'react';
import { demoNodes, demoRecords, demoNode, type DemoNode } from '@/lib/demo-data';

export function OrganisationDemo() {
  const [selected, setSelected] = useState('noordlicht');
  const [query, setQuery] = useState('');
  const [collapsed, setCollapsed] = useState<string[]>([]);
  useEffect(() => { const id = new URLSearchParams(window.location.search).get('node'); if (id && demoNode(id)) setSelected(id); }, []);
  const node = demoNode(selected) ?? demoNodes[0];
  const matches = useMemo(() => demoNodes.filter(n => `${n.name} ${n.purpose} ${n.lead}`.toLowerCase().includes(query.trim().toLowerCase())), [query]);
  function select(id: string) { setSelected(id); const u = new URL(window.location.href); u.searchParams.set('node', id); window.history.replaceState(null, '', u); }
  function toggle(id: string) { setCollapsed(prev => prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]); }
  function branch(n: DemoNode, depth = 0): React.ReactNode {
    const children = demoNodes.filter(child => child.parentId === n.id);
    const open = !collapsed.includes(n.id);
    return <li key={n.id}><div className={`demo-tree-row${selected === n.id ? ' selected' : ''}`} style={{ paddingLeft: 8 + depth * 16 }}>
      {children.length ? <button className="demo-tree-toggle" type="button" aria-label={`${open ? 'Collapse' : 'Expand'} ${n.name}`} aria-expanded={open} onClick={() => toggle(n.id)}>{open ? '−' : '+'}</button> : <span className="demo-tree-spacer" />}
      <button className="demo-tree-select" type="button" onClick={() => select(n.id)} aria-pressed={selected === n.id}><span>{n.name}</span><small>{n.type}</small></button>
    </div>{children.length > 0 && open && <ul>{children.map(child => branch(child, depth + 1))}</ul>}</li>;
  }
  const related = demoRecords.filter(record => record.nodeId === node.id);
  const parent = node.parentId ? demoNode(node.parentId) : null;
  return <div className="demo-org">
    <div className="demo-toolbar"><label className="demo-search">Find a department, team or fictional lead<input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search the organisation…" /></label><button className="demo-secondary" type="button" onClick={() => {setQuery(''); setCollapsed([]); select('noordlicht');}}>Reset view</button></div>
    <div className="demo-split">
      <section className="content-panel demo-tree-panel" aria-labelledby="org-tree-title"><div className="panel-toolbar"><h2 id="org-tree-title">Organisation structure</h2><span className="count-pill">{demoNodes.length} fictional units</span></div>
        <p className="panel-copy">Select a unit to explore responsibilities and related knowledge.</p>
        {query.trim() ? <div className="demo-tree-results"><p className="result-meta" role="status">{matches.length} matching units</p>{matches.map(n => <button key={n.id} type="button" className={`demo-result-button${n.id === selected ? ' selected' : ''}`} onClick={() => select(n.id)}><strong>{n.name}</strong><small>{n.type} · {n.lead}</small></button>)}{!matches.length && <p className="inline-empty">No matching units. Try “information” or clear the search.</p>}</div> : <ul className="demo-tree">{branch(demoNodes[0])}</ul>}
      </section>
      <section className="content-panel demo-node-detail" aria-labelledby="selected-unit-title"><p className="section-kicker">{node.type}</p><h2 id="selected-unit-title">{node.name}</h2><p className="lede">{node.purpose}</p>
        {parent && <p className="panel-copy">Part of <button className="demo-text-button" onClick={() => select(parent.id)}>{parent.name}</button></p>}
        <div className="demo-detail-grid"><div><h3>Responsibilities</h3><ul>{node.responsibilities.map(r => <li key={r}>{r}</li>)}</ul></div><div><h3>Capabilities</h3><ul>{node.capabilities.map(c => <li key={c}>{c}</li>)}</ul></div></div>
        <div className="demo-owner"><span className="demo-avatar" aria-hidden="true">{node.lead.split(' ').map(s => s[0]).slice(0,2).join('')}</span><div><strong>{node.lead}</strong><small>Illustrative unit lead · fictional person</small></div></div>
        <div className="demo-section-heading"><h3>Related knowledge</h3><Link className="text-link" href="/preview/knowledge">Find knowledge →</Link></div>
        {related.length ? related.map(r => <Link className="demo-record-link" key={r.id} href={`/preview/knowledge?record=${r.id}`}><div><strong>{r.title}</strong><small>{r.classification} · Version {r.version}</small></div><span className={`demo-status ${r.status === 'Published' ? 'positive' : 'attention'}`}>{r.status}</span></Link>) : <div className="demo-empty"><strong>No directly associated example records.</strong><p>Choose another unit or browse the knowledge workspace. Tree position does not imply access in the protected application.</p></div>}
        <p className="demo-footnote">Read-only fictional structure. No editing or inherited permissions are simulated.</p>
      </section>
    </div>
  </div>;
}
