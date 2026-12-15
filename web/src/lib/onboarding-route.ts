import 'server-only';
import { NextResponse } from 'next/server';
import { BackendRequestError, assertNoSpoofedIdentityHeaders, assertSameOriginMutation, customerOnboardingUrl, edgeHeaders, readProxySessionToken } from '@/lib/backend-proxy.mjs';
import { MAX_ONBOARDING_BODY, OnboardingInputError, onboardingEnabled, onboardingOutcomeForStatus, onboardingOutcomes, type OnboardingOutcome } from '@/lib/customer-onboarding-client.mjs';
import { createSupabaseServerClient } from '@/lib/supabase/server';

const headers = { 'cache-control': 'no-store, max-age=0', pragma: 'no-cache', 'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer' };
export const onboardingReply = (outcome: OnboardingOutcome, status: number, extra: Record<string, unknown> = {}) =>
  NextResponse.json({ outcome, detail: onboardingOutcomes[outcome], ...extra }, { status, headers });

async function readBounded(request: Request, limit: number): Promise<string | null> {
  const declared = request.headers.get('content-length');
  if (declared !== null && (!/^\d+$/.test(declared) || Number(declared) > limit)) return null;
  const text = await request.text();
  return new TextEncoder().encode(text).byteLength > limit ? null : text;
}

// Same guards as the lifecycle routes: enabled first, same-origin, no caller Authorization or identity
// headers, bounded strict JSON, aal2 session token from the cookie. The response body is re-parsed;
// nothing from the backend is passed through unchecked.
export async function forwardOnboarding(request: Request, path: string | null, options: {
  method: 'GET' | 'POST'; parse?: (value: unknown) => unknown;
  receipt: (status: number, body: unknown, payload: unknown) => unknown | null; success: OnboardingOutcome; successStatus: number;
}) {
  if (!onboardingEnabled()) return onboardingReply('not-enabled', 404);
  if (!path) return onboardingReply('invalid', 404);
  try {
    if (options.method === 'POST') assertSameOriginMutation(request.url, request.headers.get('origin'));
    assertNoSpoofedIdentityHeaders(request.headers);
    if (request.headers.has('authorization')) return onboardingReply('invalid', 400);
    let payload: unknown = undefined;
    if (options.method === 'POST') {
      const raw = await readBounded(request, options.parse ? MAX_ONBOARDING_BODY : 0);
      if (raw === null) return onboardingReply('invalid', 413);
      if (options.parse) {
        if (!(request.headers.get('content-type') ?? '').startsWith('application/json')) return onboardingReply('invalid', 415);
        try { payload = options.parse(JSON.parse(raw)); }
        catch (error) {
          return onboardingReply('invalid', 422, error instanceof OnboardingInputError && error.field ? { field: error.field, message: error.message } : {});
        }
      } else if (raw.length) return onboardingReply('invalid', 400);
    }
    const supabase = await createSupabaseServerClient();
    const token = await readProxySessionToken(supabase.auth, true);
    if (!token) return onboardingReply('session', 401);
    const upstream = await fetch(customerOnboardingUrl(path), {
      method: options.method, cache: 'no-store', redirect: 'manual', signal: AbortSignal.timeout(30000),
      headers: { ...edgeHeaders(), authorization: `Bearer ${token}`, ...(payload !== undefined ? { 'content-type': 'application/json' } : {}) },
      ...(payload !== undefined ? { body: JSON.stringify(payload) } : {}),
    });
    if (upstream.status === options.successStatus) {
      let receipt: unknown = null;
      try { receipt = upstream.status === 204 ? {} : options.receipt(upstream.status, await upstream.json(), payload); } catch { receipt = null; }
      return receipt ? onboardingReply(options.success, options.successStatus === 204 ? 200 : options.successStatus, { receipt }) : onboardingReply('unavailable', 502);
    }
    void upstream.body?.cancel().catch(() => {});
    const outcome = onboardingOutcomeForStatus(upstream.status);
    return onboardingReply(outcome, outcome === 'unavailable' ? 502 : upstream.status);
  } catch (error) {
    if (error instanceof BackendRequestError) return onboardingReply(error.status === 401 ? 'session' : error.status === 404 ? 'not-enabled' : 'denied', error.status);
    return onboardingReply('unavailable', 503);
  }
}
