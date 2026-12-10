import { NextResponse } from 'next/server';
import { BackendRequestError, assertNoSpoofedIdentityHeaders, assertSameOriginMutation, customerAdministrationUrl, edgeHeaders, readProxySessionToken } from '@/lib/backend-proxy.mjs';
import { MAX_PREPARATION_BODY, PreparationInputError, isPreparationTenant, parsePreparationPayload, parsePreparationReceipt, preparationEnabled, preparationOutcomeForStatus, preparationOutcomes } from '@/lib/customer-admin-client.mjs';
import { createSupabaseServerClient } from '@/lib/supabase/server';

export const dynamic = 'force-dynamic';
const headers = { 'cache-control': 'no-store, max-age=0', 'x-content-type-options': 'nosniff' };
const reply = (outcome: keyof typeof preparationOutcomes, status: number, extra: Record<string, unknown> = {}) =>
  NextResponse.json({ outcome, detail: preparationOutcomes[outcome], ...extra }, { status, headers });

type Context = { params: Promise<{ tenantId: string }> };

export async function POST(request: Request, context: Context) {
  if (!preparationEnabled()) return reply('held', 404);
  const { tenantId } = await context.params;
  if (!isPreparationTenant(tenantId)) return reply('invalid', 404);
  try {
    assertSameOriginMutation(request.url, request.headers.get('origin'));
    assertNoSpoofedIdentityHeaders(request.headers);
    if (request.headers.has('authorization')) return reply('invalid', 400);
    if (!(request.headers.get('content-type') ?? '').startsWith('application/json')) return reply('invalid', 415);
    const raw = await request.text();
    if (new TextEncoder().encode(raw).byteLength > MAX_PREPARATION_BODY) return reply('invalid', 413);
    let payload;
    try { payload = parsePreparationPayload(JSON.parse(raw)); }
    catch (error) {
      return reply('invalid', 422, error instanceof PreparationInputError && error.field ? { field: error.field, message: error.message } : {});
    }
    const supabase = await createSupabaseServerClient();
    const token = await readProxySessionToken(supabase.auth, true);
    if (!token) return reply('session', 401);
    const upstream = await fetch(customerAdministrationUrl(tenantId), {
      method: 'POST', cache: 'no-store', redirect: 'manual', signal: AbortSignal.timeout(15000),
      headers: { ...edgeHeaders(), authorization: `Bearer ${token}`, 'content-type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (upstream.status === 201) {
      let receipt = null;
      try { receipt = parsePreparationReceipt(201, await upstream.json()); } catch { receipt = null; }
      return receipt ? reply('prepared', 201, { receipt }) : reply('unavailable', 502);
    }
    void upstream.body?.cancel().catch(() => {});
    const outcome = preparationOutcomeForStatus(upstream.status);
    return reply(outcome, outcome === 'unavailable' ? 502 : upstream.status);
  } catch (error) {
    if (error instanceof BackendRequestError) return reply(error.status === 401 ? 'session' : error.status === 404 ? 'not-enabled' : 'denied', error.status);
    return reply('unavailable', 503);
  }
}
