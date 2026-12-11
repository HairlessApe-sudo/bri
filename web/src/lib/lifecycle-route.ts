import 'server-only';
import { NextResponse } from 'next/server';
import { BackendRequestError, assertNoSpoofedIdentityHeaders, assertSameOriginMutation, customerLifecycleUrl, edgeHeaders, readProxySessionToken } from '@/lib/backend-proxy.mjs';
import { MAX_PREPARATION_BODY, PreparationInputError, lifecycleEnabled, lifecycleOutcomeForStatus, lifecycleOutcomes, type LifecycleOutcome } from '@/lib/customer-admin-client.mjs';
import { createSupabaseServerClient } from '@/lib/supabase/server';

const headers = { 'cache-control': 'no-store, max-age=0', 'x-content-type-options': 'nosniff' };
export const lifecycleReply = (outcome: LifecycleOutcome, status: number, extra: Record<string, unknown> = {}) =>
  NextResponse.json({ outcome, detail: lifecycleOutcomes[outcome], ...extra }, { status, headers });

type Operation = 'create' | 'activate' | 'confirm' | 'recover';

// Reads at most `limit` bytes; never buffers an oversized body.
async function readBounded(request: Request, limit: number): Promise<string | null> {
  const declared = request.headers.get('content-length');
  if (declared !== null && (!/^\d+$/.test(declared) || Number(declared) > limit)) return null;
  if (!request.body) return '';
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = []; let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > limit) { await reader.cancel().catch(() => {}); return null; }
    chunks.push(value);
  }
  const bytes = new Uint8Array(size); let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
  return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
}

// Same guards as the initial-administrator route: held first, same-origin,
// no caller Authorization/identity headers, bounded strict JSON, aal2 token.
export async function forwardLifecycle(request: Request, operation: Operation, options: {
  tenantId?: string; parse?: (value: unknown) => unknown;
  receipt: (status: number, body: unknown) => Record<string, unknown> | null; success: LifecycleOutcome;
}) {
  if (!lifecycleEnabled()) return lifecycleReply('held', 404);
  try {
    assertSameOriginMutation(request.url, request.headers.get('origin'));
    assertNoSpoofedIdentityHeaders(request.headers);
    if (request.headers.has('authorization')) return lifecycleReply('invalid', 400);
    let payload: unknown = undefined;
    if (options.parse) {
      if (!(request.headers.get('content-type') ?? '').startsWith('application/json')) return lifecycleReply('invalid', 415);
      let raw: string | null;
      try { raw = await readBounded(request, MAX_PREPARATION_BODY); } catch { return lifecycleReply('invalid', 400); }
      if (raw === null) return lifecycleReply('invalid', 413);
      try { payload = options.parse(JSON.parse(raw)); }
      catch (error) {
        return lifecycleReply('invalid', 422, error instanceof PreparationInputError && error.field ? { field: error.field, message: error.message } : {});
      }
    } else {
      let raw: string | null;
      try { raw = await readBounded(request, 0); } catch { return lifecycleReply('invalid', 400); }
      if (raw === null || raw.length) return lifecycleReply('invalid', 400);
    }
    const supabase = await createSupabaseServerClient();
    const token = await readProxySessionToken(supabase.auth, true);
    if (!token) return lifecycleReply('session', 401);
    const upstream = await fetch(customerLifecycleUrl(operation, options.tenantId), {
      method: 'POST', cache: 'no-store', redirect: 'manual', signal: AbortSignal.timeout(15000),
      headers: { ...edgeHeaders(), authorization: `Bearer ${token}`, ...(payload === undefined ? {} : { 'content-type': 'application/json' }) },
      ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
    });
    if (upstream.ok) {
      let receipt = null;
      try { receipt = options.receipt(upstream.status, await upstream.json()); } catch { receipt = null; }
      return receipt ? lifecycleReply(options.success, upstream.status, { receipt }) : lifecycleReply('unavailable', 502);
    }
    void upstream.body?.cancel().catch(() => {});
    const outcome = lifecycleOutcomeForStatus(upstream.status, operation);
    return lifecycleReply(outcome, outcome === 'unavailable' ? 502 : upstream.status);
  } catch (error) {
    if (error instanceof BackendRequestError) return lifecycleReply(error.status === 401 ? 'session' : error.status === 404 ? 'not-enabled' : 'denied', error.status);
    return lifecycleReply('unavailable', 503);
  }
}
