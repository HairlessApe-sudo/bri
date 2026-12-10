'use client';

import { useState } from 'react';
import type { SourceReference } from '@/lib/api';

type Trail = Pick<SourceReference, 'record_id' | 'title' | 'source_id' | 'source_version' | 'source_version_id' | 'extraction_id' | 'extractor_name' | 'extractor_version' | 'content_sha256'> & { source_location?: string; validation_state?: string };

export function citationText(source: Trail) {
  return `${source.title} — source ${source.source_id}, version ${source.source_version}${source.source_location ? `, ${source.source_location}` : ''}; BRI record ${source.record_id}; content SHA-256 ${source.content_sha256}.`;
}

// The chain shows identifiers the server returned for this record; it does not
// add or infer provenance.
export function EvidenceTrail({ source }: { source: Trail }) {
  const [copied, setCopied] = useState<'idle' | 'done' | 'failed'>('idle');
  const steps = [
    { label: 'Source', value: source.source_id },
    { label: 'Version', value: source.source_version },
    { label: 'Extraction', value: `${source.extractor_name} ${source.extractor_version}` },
    { label: source.validation_state === 'approved' || source.validation_state === undefined ? 'Approved record' : 'Record', value: source.record_id },
  ];
  async function copy() {
    try { await navigator.clipboard.writeText(citationText(source)); setCopied('done'); }
    catch { setCopied('failed'); }
  }
  return <section className="evidence-trail" aria-label="Evidence trail">
    <ol>{steps.map(step => <li key={step.label}><span>{step.label}</span><strong className="breakable">{step.value}</strong></li>)}</ol>
    <div className="evidence-trail-actions">
      <button type="button" className="text-button" onClick={() => void copy()}>Copy citation</button>
      <span role="status" className="field-hint">{copied === 'done' ? 'Citation copied.' : copied === 'failed' ? 'Copy unavailable in this browser; select the citation text instead.' : ''}</span>
    </div>
  </section>;
}
