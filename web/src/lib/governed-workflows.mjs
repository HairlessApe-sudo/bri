import { reviewTarget } from '../../local-workspace/review-bridge.mjs';
import { governanceTarget } from '../../local-workspace/xlsx-bridge.mjs';
import { metadataTarget, validMetadataCommand, validMetadataReply, validProposedMetadata } from '../../local-workspace/metadata-bridge.mjs';
import { maxWorkbookBytes, parseIntakeReceipt, xlsxMedia, xlsxNode, xlsxUuid } from '../../local-workspace/xlsx-intake.mjs';

// A trusted launcher may opt in only after the native API and its dependencies
// are separately qualified. This is not a browser flag or proof of readiness.
export function governedWorkflowsEnabled(env = process.env) {
  // The accepted native factories remain private/local-only. A UI setting
  // cannot qualify or expose them in a hosted assembly.
  if (env.NODE_ENV !== 'development' || env.VERCEL || env.BRI_UI_AUTH_MODE !== 'supabase'
      || env.BRI_UI_GOVERNED_WORKFLOWS !== 'qualified') return false;
  try {
    const origin = new URL(env.BRI_API_ORIGIN);
    return origin.protocol === 'http:' && ['127.0.0.1', 'localhost', '[::1]'].includes(origin.hostname)
      && !origin.username && !origin.password && origin.pathname === '/' && !origin.search && !origin.hash;
  } catch { return false; }
}
export const governedStartupEnabled = governedWorkflowsEnabled();
const fail = (status, message = 'Governed workflow request unavailable') => {
  throw Object.assign(new Error(message), { name: 'GovernedRequestError', status });
};

export function governedTarget(path, method, search, pathname, env) {
  const governed = path.startsWith('/v1/knowledge-metadata/')
    || /^\/v1\/(?:intake\/xlsx|sources\/csv)\//.test(path)
    || /^\/v1\/knowledge\/proposals\/(?:csv|xlsx)(?:\/|$)/.test(path);
  if (!governed) return null;
  if (!governedWorkflowsEnabled(env)) fail(404);
  const review = /^\/v1\/knowledge\/proposals\/(csv|xlsx)(?:\/|$)/.test(path);
  const encoded = review ? path.replace(/\/(csv|xlsx):([^/]+)$/, (_, fmt, id) => `/${fmt}%3A${id}`) : path;
  if (pathname !== undefined && pathname !== `/api/bri${encoded}`) fail(404);
  const query = search.size ? search.toString() : undefined;
  if (review) {
    if (method !== 'GET') fail(404); // Classified decisions only; no legacy writes.
    const target = path.startsWith('/v1/knowledge/proposals/csv') ? reviewTarget(encoded, method, query) : governanceTarget(encoded, method, query);
    if (!target || typeof target === 'number') fail(target === 400 ? 400 : 404);
    return { ...target, kind: 'review-read', method };
  }
  let target = metadataTarget(path, method, query);
  // CSV uses exactly the same classified upload metadata contract.
  if (path === '/v1/knowledge-metadata/csv/uploads' && method === 'POST') {
    if (query !== undefined) fail(400);
    target = { kind: 'upload', method, path, format: 'csv' };
  }
  const status = /^\/v1\/(intake\/xlsx|sources\/csv)\/([^/]+)$/.exec(path);
  if (status && xlsxUuid.test(status[2]) && method === 'GET') {
    if (query !== undefined) fail(400);
    return { kind: 'status', method, path, record: status[2] };
  }
  if (!target || typeof target === 'number') fail(target === 400 ? 400 : 404);
  // Deliberately never import/use fixture listener origins.
  const { origin: _fixtureOrigin, ...native } = target;
  return native;
}

export async function boundedBytes(stream, max, timeoutMs = 5000) {
  const reader = stream?.getReader();
  if (!reader) return new Uint8Array();
  const chunks = []; let size = 0;
  let timer;
  const deadline = new Promise((_, reject) => { timer = setTimeout(() => reject(Object.assign(new Error('Workflow body timed out'), { name: 'GovernedRequestError', status: 408 })), timeoutMs); });
  try {
    while (true) {
      const { done, value } = await Promise.race([reader.read(), deadline]);
      if (done) break;
      size += value.byteLength;
      if (size > max) { void reader.cancel().catch(() => {}); fail(413); }
      chunks.push(value);
    }
  } catch (error) {
    void reader.cancel().catch(() => {});
    throw error;
  } finally { clearTimeout(timer); reader.releaseLock(); }
  const bytes = new Uint8Array(size); let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
  return bytes;
}

export async function prepareGovernedBody(request, target) {
  const upload = target.kind === 'upload';
  const headers = request.headers;
  const allowedUpload = new Set(upload ? ['x-node-id', 'x-bri-metadata'] : []);
  for (const name of headers.keys()) {
    if (name.includes('_') || ['authorization', 'x-role', 'x-bri-role'].includes(name)
      || (/^(?:x-)?(?:bri-)?(?:tenant|actor|principal|role|identity|issuer|auth-user|session|dev-identity|user-id|sub|sid|scope|node-id|permissions|metadata)(?:-.*)?$/.test(name) && !allowedUpload.has(name))) fail(400);
  }
  if (['transfer-encoding', 'expect', 'content-encoding', 'content-disposition', 'content-range', 'range', 'trailer'].some(name => headers.has(name))) fail(400);
  const forwarded = new Map();
  if (request.method === 'GET') {
    if ((headers.has('content-length') && headers.get('content-length') !== '0')
      || ['content-type', 'idempotency-key'].some(name => headers.has(name))) fail(400);
    if ((await boundedBytes(request.body, 0)).length) fail(400);
    return { headers: forwarded };
  }
  const length = headers.get('content-length');
  const max = upload ? maxWorkbookBytes : 8192;
  if (length !== null && (!/^[1-9][0-9]{0,7}$/.test(length) || Number(length) > max)) fail(Number(length) > max ? 413 : 400);
  const expectedMedia = upload ? target.format === 'csv' ? 'text/csv' : xlsxMedia : 'application/json';
  if (headers.get('content-type') !== expectedMedia) fail(415);
  forwarded.set('content-type', expectedMedia);
  if (upload) {
    const node = headers.get('x-node-id'), key = headers.get('idempotency-key'), meta = headers.get('x-bri-metadata');
    if (!xlsxNode.test(node ?? '') || !xlsxUuid.test(key ?? '') || !/^[A-Za-z0-9_-]{1,10923}$/.test(meta ?? '')) fail(422);
    const decoded = Buffer.from(meta, 'base64url');
    if (decoded.length > 8192 || decoded.toString('base64url') !== meta) fail(422);
    try { if (!validProposedMetadata(JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(decoded)))) fail(422); }
    catch { fail(422); }
    for (const name of ['x-node-id', 'idempotency-key', 'x-bri-metadata']) forwarded.set(name, headers.get(name));
  } else if (headers.has('idempotency-key')) fail(400);
  const body = await boundedBytes(request.body, max);
  if (!body.length || (length !== null && Number(length) !== body.length)) fail(400);
  let input;
  if (!upload) {
    try { input = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(body)); if (!validMetadataCommand(input, target)) fail(422); }
    catch { fail(422); }
  }
  forwarded.set('content-length', String(body.length));
  return { headers: forwarded, body, input };
}

export async function governedResponse(upstream, target, input) {
  const headers = { 'cache-control': 'private, no-store', 'x-content-type-options': 'nosniff', 'content-type': 'application/json' };
  if (!upstream.ok) {
    void upstream.body?.cancel().catch(() => {});
    return new Response(JSON.stringify({ detail: 'The governed workflow request could not be completed.' }), { status: upstream.status >= 400 ? upstream.status : 502, headers });
  }
  const expected = target.kind === 'upload' ? 202 : target.kind === 'maintenance' ? 204 : 200;
  if (upstream.status !== expected) fail(502);
  if (expected === 204) return new Response(null, { status: 204, headers });
  if (!/^application\/json(?:\s*;|$)/i.test(upstream.headers.get('content-type') ?? '')) fail(502);
  try {
    const bytes = await boundedBytes(upstream.body, 512 * 1024);
    const value = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
    if (target.kind === 'review-read') target.decode(value);
    else if (target.kind === 'status') parseIntakeReceipt(value, target.record);
    else if (!validMetadataReply(value, target, input)) fail(502);
    return new Response(JSON.stringify(value), { status: expected, headers });
  } catch { fail(502); }
}
