import { metadataInput, uploadClassifiedWorkbook } from '../../local-workspace/app/classification/client.mjs';
import { maxWorkbookBytes, parseIntakeReceipt, xlsxUuid, xlsxNode } from '../../local-workspace/xlsx-intake.mjs';

// Adapter for the accepted A19 clients: change the same-origin prefix only.
// No fixture bearer, listener, principal, tenant or fallback data is imported.
export function productTransport(transport = fetch) {
  return async (url, options) => {
    if (typeof url !== 'string' || !url.startsWith('/api/bri-local/v1/')) throw new Error('Unsupported workflow target');
    return transport(url.replace('/api/bri-local/', '/api/bri/'), options);
  };
}
export const nativeWorkflowTransport = productTransport();
const invalid = () => { throw Object.assign(new Error('Check the file, exact responsible unit and metadata.'), { status: 422 }); };

export async function uploadClassifiedFile(transport, format, file, node, key, input, signal) {
  signal.throwIfAborted();
  if (!['csv', 'xlsx'].includes(format) || !file || !new RegExp(`\\.${format}$`, 'i').test(file.name)
    || file.size < 1 || file.size > maxWorkbookBytes || !xlsxNode.test(node) || !xlsxUuid.test(key)) invalid();
  const metadata = metadataInput(input);
  if (format === 'xlsx') return uploadClassifiedWorkbook(transport, file, node, key, metadata, signal);
  const bytes = new TextEncoder().encode(JSON.stringify(metadata));
  if (bytes.length > 8192) invalid();
  const header = btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
  const response = await transport('/api/bri-local/v1/knowledge-metadata/csv/uploads', {
    method: 'POST', mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal,
    body: file, headers: { 'content-type': 'text/csv', 'x-node-id': node, 'idempotency-key': key, 'x-bri-metadata': header },
  });
  signal.throwIfAborted();
  if (response.status !== 202) throw Object.assign(new Error('Submission was not confirmed.'), { status: response.status });
  const receipt = parseIntakeReceipt(await response.json());
  signal.throwIfAborted();
  return receipt;
}
export async function readSubmissionStatus(transport, format, id, signal) {
  signal.throwIfAborted();
  if (!['csv', 'xlsx'].includes(format) || !xlsxUuid.test(id)) invalid();
  const path = format === 'csv' ? 'sources/csv' : 'intake/xlsx';
  const response = await transport(`/api/bri-local/v1/${path}/${id}`, { credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal });
  if (response.status !== 200) throw Object.assign(new Error('Submission status is unavailable.'), { status: response.status });
  const receipt = parseIntakeReceipt(await response.json(), id);
  signal.throwIfAborted();
  return receipt;
}
