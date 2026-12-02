'use client';

import Link from 'next/link';
import { useCallback, useRef, useState, type FormEvent } from 'react';
import { StateMessage, useRemote } from '@/components/data-state';
import type { OrganizationStructure } from '@/lib/api';
import { nativeWorkflowTransport as transport, readSubmissionStatus, uploadClassifiedFile } from '@/lib/product-workflows.mjs';
import { readSelection, type MetadataInput } from '../../local-workspace/app/classification/client.mjs';
import { MetadataFields, MetadataValues, readMetadataForm, useAction } from '../../local-workspace/app/classification/fields';
import { InitialMetadataReview } from '../../local-workspace/app/classification/initial-review';
import { CatalogueSnapshot } from '../../local-workspace/app/classification/page';
import { useAuthorizedRead } from '../../local-workspace/app/xlsx/read';
import { useEvidenceRefresh } from '../../local-workspace/app/refresh';
import { parseQueue, parseDetail, reviewStates } from '../../local-workspace/review-contract.mjs';
import { parseXlsxQueue, parseXlsxProposal } from '../../local-workspace/xlsx-governance.mjs';
import { ReviewDetailView } from '../../local-workspace/app/review/views';
import { WorksheetView } from '../../local-workspace/app/xlsx/worksheet';
import { xlsxUuid } from '../../local-workspace/xlsx-intake.mjs';

type Format = 'csv' | 'xlsx';
export type WorkflowView = 'knowledge' | 'submit' | 'reviews' | 'classification';
export type WorkflowSelection = { format?: string; job?: string };

export function WorkflowUnavailable({ view }: { view: WorkflowView }) {
  return <section className="content-panel" role="status">
    <h2>{view === 'submit' ? 'Source submission' : view === 'reviews' ? 'Independent review' : 'Classification catalogue'} is not enabled</h2>
    <p>The protected workflow is unavailable until its native API, database dependencies and permissions have been qualified. Existing knowledge remains readable where authorised.</p>
    <button type="button" disabled>{view === 'submit' ? 'Submit source' : view === 'reviews' ? 'Record review decision' : 'Maintain classification'}</button>
    <details><summary>Technical availability</summary><p>Governed intake and classification use the existing A19.1/A19.2 contracts. Dependencies include migrations 0030–0040 and native runtime services; their qualification is separate from this UI. A19.3 publication and withdrawal remain held; no publication writes are exposed here.</p></details>
  </section>;
}

export function ProductWorkflows({ view, enabled, selection }: { view: WorkflowView; enabled: boolean; selection?: WorkflowSelection }) {
  // Reuse the shipped visibility/bfcache controller; parking aborts child reads
  // and retires in-flight actions rather than reviving a previous identity.
  const { parked, refreshKey, refresh } = useEvidenceRefresh();
  if (!enabled) return <WorkflowUnavailable view={view} />;
  if (parked) return null;
  return <section aria-label="Protected workflow">
    <p>Every operation is authorised by the API at its exact scope. A visible organisation or role label is not a permission.</p>
    <button type="button" onClick={refresh}>Refresh current authorisation</button>
    {view === 'submit' ? <Submission key={refreshKey} /> : view === 'reviews' ? <Reviews key={`${refreshKey}:${selection?.format}:${selection?.job}`} selection={selection} refresh={refresh} />
      : <CatalogueSnapshot key={refreshKey} refresh={refresh} transport={transport} />}
  </section>;
}

function WorkflowError({ status }: { status: number }) {
  return <p role="alert" className="state-message">{status === 401 ? 'A current authenticated session with MFA is required.' : status === 403 ? 'Access denied for this exact operation.'
    : status === 404 ? 'This workflow or target is not available to your session.' : status === 409 ? 'The state changed. Refresh before choosing a new action.'
    : status === 422 ? 'The request was not accepted. Check the exact unit, file and metadata.' : 'The API response could not be confirmed. No success is inferred.'}</p>;
}

type UploadIntent = { file: File; node: string; format: Format; key: string; metadata: MetadataInput };
function Submission() {
  const structure = useRemote<OrganizationStructure>('/api/bri/v1/organizations/structure');
  const [node, chooseNode] = useState('');
  const [format, chooseFormat] = useState<Format>('csv');
  const [file, chooseFile] = useState<File | null>(null);
  const [intent, setIntent] = useState<UploadIntent | null>(null);
  const [statusTarget, inspect] = useState<{ format: Format; job: string; revision: number } | null>(null);
  const guard = useRef(false);
  return <>
    <section className="content-panel"><h2>Submit a source for review</h2>
      <p>Choose an exact responsible unit. The classification reader checks submission permission for that unit; no parent or child access is inferred.</p>
      <StateMessage loading={structure.loading} error={structure.error}>
        {structure.data && !intent && <>
          <label>File format <select value={format} onChange={event => { chooseFormat(event.target.value as Format); chooseFile(null); }}><option value="csv">CSV</option><option value="xlsx">XLSX workbook</option></select></label>{' '}
          <label>Responsible unit <select value={node} onChange={event => { chooseNode(event.target.value); chooseFile(null); }}>
            <option value="">Select an authorised unit</option>{structure.data.nodes.map(row => <option key={row.node_id} value={row.node_id}>{row.display_name} · {row.node_id}</option>)}
          </select></label>
          <p><label>Source file <input key={`${node}:${format}`} type="file" accept={`.${format}`} onChange={event => chooseFile(event.target.files?.item(0) ?? null)} /></label></p>
          {node && <SubmissionMetadata key={`${node}:${format}`} node={node} format={format} file={file} prepare={(metadata, recoveryKey) => {
            if (guard.current || !file || !structure.data?.nodes.some(row => row.node_id === node)) return;
            guard.current = true;
            setIntent({ node, format, file, metadata, key: recoveryKey ?? crypto.randomUUID() });
          }} />}
        </>}
      </StateMessage>
      {intent && <UploadConfirmation intent={intent} inspect={job => inspect({format: intent.format, job, revision: Date.now()})} />}
    </section>
    <section className="content-panel"><h2>Check an existing submission</h2>
      <form onSubmit={event => { event.preventDefault(); const data = new FormData(event.currentTarget); const job = String(data.get('job') ?? '');
        if (xlsxUuid.test(job)) inspect({format: data.get('format') === 'xlsx' ? 'xlsx' : 'csv', job, revision: Date.now()}); }}>
        <label>Submission format <select name="format"><option value="csv">CSV</option><option value="xlsx">XLSX</option></select></label>{' '}
        <label>Job ID <input name="job" required pattern="[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}" maxLength={36} /></label>{' '}
        <button type="submit">Check submission status</button>
      </form>
      {statusTarget && <SubmissionStatus key={`${statusTarget.format}:${statusTarget.job}:${statusTarget.revision}`} {...statusTarget} />}
    </section>
  </>;
}
function SubmissionMetadata({ node, format, file, prepare }: { node: string; format: Format; file: File | null; prepare: (metadata: MetadataInput, recoveryKey?: string) => void }) {
  const load = useCallback((signal: AbortSignal) => readSelection(transport, `${format}_submit`, node, signal), [format, node]);
  const state = useAuthorizedRead(load);
  const [invalid, setInvalid] = useState(false);
  if (!state) return <p role="status">Checking exact-unit submission permission and active classifications…</p>;
  if (!state.data) return <WorkflowError status={state.error ?? 502} />;
  const options = state.data;
  if (!options.length) return <p>No selectable classifications are available for this operation. Submission is disabled.</p>;
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      const recoveryKey = String(new FormData(event.currentTarget).get('request_id') ?? '');
      if (recoveryKey && !xlsxUuid.test(recoveryKey)) throw new Error('Invalid recovery key');
      prepare(readMetadataForm(event.currentTarget, options), recoveryKey || undefined);
    } catch { setInvalid(true); }
  }
  return <form onSubmit={submit}><MetadataFields options={options} />
    <details><summary>Recover an interrupted submission</summary><label>Original recovery key (optional) <input name="request_id" maxLength={36} autoComplete="off" /></label><p>Only reuse a key with the identical original file, responsible unit and metadata. The API checks the binding; changing any part may conflict. A blank key starts a new submission.</p></details>
    {invalid && <p role="alert">Check the title, classification selections, description, dates and optional recovery key.</p>}
    <button type="submit" disabled={!file}>Review submission details</button>
  </form>;
}
function UploadConfirmation({ intent, inspect }: { intent: UploadIntent; inspect: (id: string) => void }) {
  const [epoch, replay] = useState(0);
  return <><h3>Confirm source submission</h3><p>{intent.file.name} · {intent.file.size} bytes · Responsible unit <code>{intent.node}</code></p>
    <MetadataValues metadata={intent.metadata} /><p>Recovery key <code>{intent.key}</code>. Keep this page open while the result is uncertain. Refreshing, switching windows or closing this page retires the selected file and intent; it does not cancel a committed upload. Preserve the recovery key before leaving.</p>
    <UploadSend key={epoch} intent={intent} replay={() => replay(value => value + 1)} inspect={inspect} />
  </>;
}
function UploadSend({ intent, replay, inspect }: { intent: UploadIntent; replay: () => void; inspect: (id: string) => void }) {
  const { action, run } = useAction<Awaited<ReturnType<typeof uploadClassifiedFile>>>();
  if (action && 'pending' in action) return <p role="status">Submitting source… Do not create a replacement submission.</p>;
  if (action && 'error' in action) return <><WorkflowError status={action.error} />
    <p>The first attempt may have committed. Retrying preserves the same file, metadata, exact unit and idempotency key. A failed retry does not prove that the first attempt failed.</p>
    <button type="button" onClick={replay}>Prepare retry of the same submission</button></>;
  if (action && 'result' in action) return <><p role="status">Submission acknowledged: <code>{action.result.id}</code> · {action.result.state}. This is not publication.</p>
    <button type="button" onClick={() => inspect(action.result.id)}>Read current submission status</button></>;
  return <button type="button" onClick={() => void run(signal => uploadClassifiedFile(transport, intent.format, intent.file, intent.node, intent.key, intent.metadata, signal))}>Confirm upload</button>;
}
function SubmissionStatus({ format, job }: { format: Format; job: string }) {
  const load = useCallback((signal: AbortSignal) => readSubmissionStatus(transport, format, job, signal), [format, job]);
  const state = useAuthorizedRead(load);
  return !state ? <p role="status">Reading current submission status…</p> : !state.data ? <WorkflowError status={state.error ?? 502} />
    : <p role="status">Job <code>{state.data.id}</code> · {state.data.state}. {state.data.state === 'proposed' && <Link href={`/knowledge?view=reviews&format=${format}&job=${state.data.id}`}>Open independent review</Link>}</p>;
}

function Reviews({ selection, refresh }: { selection?: WorkflowSelection; refresh: () => void }) {
  const [format, chooseFormat] = useState<Format>(selection?.format === 'xlsx' ? 'xlsx' : 'csv');
  const [recovery, block] = useState<number | null>(null);
  const job = selection?.job;
  return <section className="content-panel"><h2>Independent source review</h2>
    <p>Use a different authorised reviewer account. The API enforces reviewer independence; this page does not infer a review role. Approval does not publish or grant access.</p>
    <p>Reviewer rationale is not accepted by the current metadata decision contract. It cannot be recorded here; no unpersisted rationale is presented as history.</p>
    <label>Review rationale <textarea disabled aria-describedby="rationale-unavailable" /></label><p id="rationale-unavailable">Rationale entry is disabled until a persisted API contract is available.</p>
    <label>Review format <select value={format} onChange={event => chooseFormat(event.target.value as Format)}><option value="csv">CSV</option><option value="xlsx">XLSX workbook</option></select></label>
    {job && xlsxUuid.test(job) && selection?.format === format ? recovery !== null ? <><WorkflowError status={recovery} /><button type="button" onClick={refresh}>Refresh proposal before another action</button></>
      : <ReviewRecord format={format} job={job} refresh={refresh} block={block} /> : <ReviewQueue key={format} format={format} />}
  </section>;
}
function ReviewQueue({ format }: { format: Format }) {
  const [state, chooseState] = useState<typeof reviewStates[number]>('proposed');
  const [cursor, visit] = useState<string | null>(null);
  const params = new URLSearchParams(format === 'csv' ? {status: state, limit: '50'} : {});
  if (cursor) params.set(format === 'csv' ? 'after' : 'cursor', cursor);
  const decode = useCallback((value: unknown) => format === 'csv' ? parseQueue(value, state, cursor, 50) : parseXlsxQueue(value), [format, state, cursor]);
  const remote = useRemote(`/api/bri/v1/knowledge/proposals/${format}${params.size ? `?${params}` : ''}`, 0, decode);
  return <>{format === 'csv' && <label>Review state <select value={state} onChange={event => { chooseState(event.target.value as typeof state); visit(null); }}>{reviewStates.map(value => <option key={value} value={value}>{value === 'failed' ? 'Processing failed' : value}</option>)}</select></label>}
    <StateMessage loading={remote.loading} error={remote.error}>{remote.data && <>
      {!remote.data.items.length ? <p>No reviews are available on this page.</p> : <div className="table-wrap"><table><thead><tr><th>Proposal</th><th>Exact unit</th><th>State</th></tr></thead><tbody>
        {remote.data.items.map(row => <tr key={row.id}><td><Link href={`/knowledge?view=reviews&format=${format}&job=${row.id.slice(format.length + 1)}`}>{row.id}</Link></td><td>{row.node_id}</td><td>{row.state}</td></tr>)}
      </tbody></table></div>}
      {cursor && <button type="button" onClick={() => visit(null)}>First queue page</button>}{remote.data.next_cursor && <button type="button" onClick={() => visit(remote.data!.next_cursor)}>Next queue page</button>}
    </>}</StateMessage>
  </>;
}
function ReviewRecord({ format, job, refresh, block }: { format: Format; job: string; refresh: () => void; block: (status: number) => void }) {
  return <><Link href={`/knowledge?view=reviews&format=${format}`}>← Review queue</Link>
    {format === 'csv' ? <CsvRecord job={job} refresh={refresh} block={block} /> : <XlsxRecord job={job} refresh={refresh} block={block} />}
  </>;
}
function CsvRecord({ job, refresh, block }: { job: string; refresh: () => void; block: (status: number) => void }) {
  const [offset, visit] = useState(0);
  const id = `csv:${job}`;
  const decode = useCallback((value: unknown) => parseDetail(value, id, offset), [id, offset]);
  const remote = useRemote(`/api/bri/v1/knowledge/proposals/csv/${encodeURIComponent(id)}?offset=${offset}`, 0, decode);
  return <StateMessage loading={remote.loading} error={remote.error}>{remote.data && <ReviewDetailView data={remote.data} offset={offset}
    pagination={<>{offset > 0 && <button onClick={() => visit(0)}>First evidence page</button>}{remote.data.next_evidence_offset !== null && <button onClick={() => visit(remote.data!.next_evidence_offset!)}>Next evidence page</button>}</>}
    actions={<InitialMetadataReview key={offset} format="csv" job={job} node={remote.data.node_id} refresh={refresh} block={block} transport={transport} legacy={<p>Unclassified legacy decisions are not enabled in this product workspace.</p>} />} />}</StateMessage>;
}
function XlsxRecord({ job, refresh, block }: { job: string; refresh: () => void; block: (status: number) => void }) {
  const [cursor, visit] = useState<string | null>(null);
  const id = `xlsx:${job}`;
  const decode = useCallback((value: unknown) => parseXlsxProposal(value, id), [id]);
  const remote = useRemote(`/api/bri/v1/knowledge/proposals/xlsx/${encodeURIComponent(id)}${cursor ? `?cursor=${cursor}` : ''}`, 0, decode);
  return <StateMessage loading={remote.loading} error={remote.error}>{remote.data && <>
    <p><code>{id}</code> · {remote.data.node_id} · {remote.data.state}</p><WorksheetView data={remote.data} />
    {cursor && <button onClick={() => visit(null)}>First evidence page</button>}{remote.data.next_cursor && <button onClick={() => visit(remote.data!.next_cursor)}>Next evidence page</button>}
    <p>Detailed XLSX review history is not supplied by this reader.</p>
    {remote.data.state === 'proposed' && <InitialMetadataReview key={cursor ?? ''} format="xlsx" job={job} node={remote.data.node_id} refresh={refresh} block={block} transport={transport} legacy={<p>Unclassified legacy decisions are not enabled in this product workspace.</p>} />}
  </>}</StateMessage>;
}
