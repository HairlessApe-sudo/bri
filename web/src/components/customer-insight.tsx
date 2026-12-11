// 0009 platform insight views. Read-only; values come from the BRI API for a verified
// platform session. Unit metadata and lifecycle events only — never customer content.

import { StatusPill } from '@/components/customer-administration-views';
import { AUDIT_FILTERS, buildTree, formatTimestamp, nodeTypeLabel, shortId, structureSummary, type TreeNode } from '@/lib/customer-insight.mjs';
import type { AuditPage, StructureNode } from '@/lib/platform-customers';

function Branch({ node }: { node: TreeNode }) {
  return <li>
    <div className="tree-node"><strong>{node.name}</strong><span className="tree-type">{nodeTypeLabel(node.type)}</span>
      {node.detached && <span className="tree-flag">parent not found</span>}</div>
    {node.children.length > 0 && <ul>{node.children.map(child => <Branch key={child.id} node={child} />)}</ul>}
  </li>;
}

export function StructurePanel({ result }: { result: { nodes: StructureNode[]; truncated: boolean } | null | 'unavailable' }) {
  return <section className="content-panel" id="structure" aria-labelledby="structure-title">
    <div className="panel-toolbar"><div><p className="section-kicker">ORGANISATION</p><h2 id="structure-title">Organisation structure</h2></div>
      {result && result !== 'unavailable' && <span className="count-pill">{result.nodes.length} unit{result.nodes.length === 1 ? '' : 's'}</span>}</div>
    {result === 'unavailable'
      ? <p className="state-message state-error" role="alert">The organisation structure could not be read from BRI just now. Nothing is shown rather than guessed; reload to try again.</p>
      : !result || result.nodes.length === 0
        ? <p className="inline-empty" role="status">No organisation units are recorded for this customer.</p>
        : <>
          <p className="panel-copy">The customer’s configured units and how they relate. Unit names and types only: no people, documents, knowledge or operational data, and this view grants no access to the customer’s workspace.</p>
          <div className="structure-summary">{structureSummary(result.nodes).map(item => <span key={item.type} className="count-pill">{item.count} × {item.label}</span>)}</div>
          <ul className="structure-tree" aria-label="Organisation units">{buildTree(result.nodes).map(node => <Branch key={node.id} node={node} />)}</ul>
          {result.truncated && <p className="panel-copy">Only the first 500 units are shown.</p>}
        </>}
  </section>;
}

export function AuditPanel({ page, tenant, type, unavailable, paged }: { page: AuditPage | null; tenant: string; type: string; unavailable: boolean; paged: boolean }) {
  const base = `/platform-administration/customers/${encodeURIComponent(tenant)}`;
  const nextHref = page?.next ? `${base}?${new URLSearchParams({ ...(type ? { type } : {}), before: page.next.before, before_id: page.next.beforeId })}#audit` : null;
  return <section className="content-panel" id="audit" aria-labelledby="audit-title">
    <div className="panel-toolbar"><div><p className="section-kicker">AUDIT</p><h2 id="audit-title">Audit history</h2></div></div>
    <p className="panel-copy">Customer lifecycle events recorded by BRI: creation, administrator preparation, confirmation, activation, suspension and recovery. Customer-internal activity, sign-ins and request contents are not included. Accounts are shown by role and a short reference.</p>
    <form className="audit-filter" method="get" action={`${base}#audit`}>
      <label><span className="sr-only">Event type</span>
        <select name="type" defaultValue={type}>{AUDIT_FILTERS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <button className="admin-button secondary" type="submit">Filter</button>
      {type && <a className="text-link" href={`${base}#audit`}>Clear</a>}
    </form>
    {unavailable
      ? <p className="state-message state-error" role="alert">The audit history could not be read from BRI just now. Nothing is shown rather than guessed; reload to try again.</p>
      : !page || page.events.length === 0
        ? <p className="inline-empty" role="status">{type ? 'No events of this type.' : 'No lifecycle events recorded yet.'}</p>
        : <div className="table-wrap"><table className="audit-table">
          <thead><tr><th>When</th><th>Event</th><th>By</th><th>Account</th><th>Outcome</th></tr></thead>
          <tbody>{page.events.map(event => <tr key={event.id}>
            <td><time dateTime={event.at}>{formatTimestamp(event.at)}</time></td>
            <td>{event.label}</td>
            <td>{event.actorRole === 'platform administrator' ? 'Platform administrator' : 'Customer administrator'}<small className="cell-note mono">ref {shortId(event.actorId)}</small></td>
            <td className="mono">{event.subjectId ? `ref ${shortId(event.subjectId)}` : '—'}</td>
            <td><StatusPill tone={event.outcome === 'success' ? 'positive' : 'warning'}>{event.outcome}</StatusPill></td>
          </tr>)}</tbody></table></div>}
    <div className="audit-pager">
      {paged && <a className="text-link" href={`${base}${type ? `?type=${encodeURIComponent(type)}` : ''}#audit`}>Newest</a>}
      {nextHref && <a className="text-link" href={nextHref}>Older events →</a>}
    </div>
  </section>;
}
