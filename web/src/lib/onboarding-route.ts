import 'server-only';
import { NextResponse } from 'next/server';
import { BackendRequestError, assertNoSpoofedIdentityHeaders, assertSameOriginMutation, customerOnboardingUrl, edgeHeaders, readProxySessionToken } from '@/lib/backend-proxy.mjs';
import { MAX_ONBOARDING_BODY, OnboardingInputError, onboardingEnabled, onboardingOutcomeForStatus, onboardingOutcomes, type OnboardingOutcome } from '@/lib/customer-onboarding-client.mjs';
import { createSupabaseServerClient } from '@/lib/supabase/server';
import { smtpCheck, smtpSender } from '@/lib/email/transport';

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
  method: 'GET' | 'POST'; parse?: (value: unknown) => unknown; allowFirstFactor?: boolean;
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
    // Only account setup accepts a first-factor session; the BRI API then allows it only for an account that still
    // has to set its own password and has no authenticator yet.
    const token = await readProxySessionToken(supabase.auth, !options.allowFirstFactor);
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

// Onboarding instructions. The setup link exists only in this server's memory while the two emails are sent;
// it is never returned to the browser, logged or stored. The BRI API records the issue and the sending outcome.
export async function sendOnboardingInstructions(request: Request, tenantId: string, principalId: string) {
  const { invitationsEnabled, onboardingPath } = await import('@/lib/customer-onboarding-client.mjs');
  const { parseOnboardingIssue, readOnboardingMailConfig, sendOnboardingEmails } = await import('@/lib/email/onboarding-mail.mjs');
  if (!onboardingEnabled() || !invitationsEnabled()) return onboardingReply('not-enabled', 404);
  const issuePath = onboardingPath('onboarding', tenantId, principalId);
  const outcomePath = onboardingPath('onboarding-outcome', tenantId, principalId);
  if (!issuePath || !outcomePath) return onboardingReply('invalid', 404);
  const mail = readOnboardingMailConfig(process.env);
  if (mail.state !== 'ready') {
    console.warn('[BRI_ONBOARDING_MAIL] not configured:', mail.state === 'incomplete' ? mail.missing.join(',') : mail.problems.join(','));
    return onboardingReply('not-enabled', 404);
  }
  try {
    assertSameOriginMutation(request.url, request.headers.get('origin'));
    assertNoSpoofedIdentityHeaders(request.headers);
    if (request.headers.has('authorization')) return onboardingReply('invalid', 400);
    const raw = await readBounded(request, 0);
    if (raw === null || raw.length) return onboardingReply('invalid', 400);
    const supabase = await createSupabaseServerClient();
    const token = await readProxySessionToken(supabase.auth, true);
    if (!token) return onboardingReply('session', 401);
    const call = (path: string, body?: unknown) => fetch(customerOnboardingUrl(path), {
      method: 'POST', cache: 'no-store', redirect: 'manual', signal: AbortSignal.timeout(30000),
      headers: { ...edgeHeaders(), authorization: `Bearer ${token}`, ...(body === undefined ? {} : { 'content-type': 'application/json' }) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    const issued = await call(issuePath);
    if (issued.status !== 201) {
      void issued.body?.cancel().catch(() => {});
      const outcome = onboardingOutcomeForStatus(issued.status);
      return onboardingReply(outcome, outcome === 'unavailable' ? 502 : issued.status);
    }
    let issue = null;
    try { issue = parseOnboardingIssue(await issued.json(), { principalId, origin: mail.config.origin }); } catch { issue = null; }
    if (!issue) return onboardingReply('unavailable', 502);
    const sent = await sendOnboardingEmails(issue, mail.config, smtpSender(mail.config));
    const result = sent.result === 'submitted' ? 'submitted' : 'failed';
    // Sanitised: reference, counts, SMTP stage and codes only.
    console.info(`[BRI_ONBOARDING_MAIL] reference=${issue.reference} result=${sent.result} accepted=${sent.accepted}/2`
      + (sent.failure ? ` stage=${sent.failure.stage} code=${sent.failure.code} smtp=${sent.failure.responseCode ?? '-'}` : ''));
    let recorded = false;
    try {
      const reported = await call(outcomePath, { reference: issue.reference, outcome: result });
      recorded = reported.status === 200;
      void reported.body?.cancel().catch(() => {});
    } catch { recorded = false; }
    const receipt = { principalId, recorded, accepted: sent.accepted, stage: sent.failure?.stage ?? null };
    return sent.result === 'submitted' ? onboardingReply('sent', 200, { receipt })
      : onboardingReply(sent.result === 'partial' ? 'send-partial' : 'send-failed', 502, { receipt });
  } catch (error) {
    if (error instanceof BackendRequestError) return onboardingReply(error.status === 401 ? 'session' : error.status === 404 ? 'not-enabled' : 'denied', error.status);
    return onboardingReply('unavailable', 503);
  }
}

// Email delivery check (platform administrators): resolves, connects, completes TLS, authenticates and submits one
// test message to the BRI support mailbox, and reports the first stage that fails. No customer data is involved.
export async function checkMailDelivery(request: Request) {
  const { readOnboardingMailConfig } = await import('@/lib/email/onboarding-mail.mjs');
  if (!onboardingEnabled()) return onboardingReply('not-enabled', 404);
  try {
    assertSameOriginMutation(request.url, request.headers.get('origin'));
    assertNoSpoofedIdentityHeaders(request.headers);
    if (request.headers.has('authorization')) return onboardingReply('invalid', 400);
    const raw = await readBounded(request, 0);
    if (raw === null || raw.length) return onboardingReply('invalid', 400);
    const supabase = await createSupabaseServerClient();
    const token = await readProxySessionToken(supabase.auth, true);
    if (!token) return onboardingReply('session', 401);
    const { readWorkspaceContext } = await import('@/lib/backend-proxy.mjs');
    const context = await readWorkspaceContext(token);
    if (!('authorization' in context) || context.authorization?.platform_administrator !== true) return onboardingReply('denied', 403);
    const mail = readOnboardingMailConfig(process.env);
    if (mail.state !== 'ready') {
      const names = mail.state === 'incomplete' ? mail.missing : mail.problems;
      console.info(`[BRI_MAIL_CHECK] configuration=${mail.state} names=${names.join(',')}`);
      return onboardingReply('checked', 200, { check: { ok: false, stage: 'configuration', detail: names.join(', '), stages: [] } });
    }
    const check = await smtpCheck(mail.config);
    console.info(`[BRI_MAIL_CHECK] ok=${check.ok} stages=${check.stages.map(s => `${s.stage}:${s.ok ? 'ok' : 'fail'}`).join(',')}`
      + (check.ok ? '' : ` code=${check.code} smtp=${check.responseCode ?? '-'}`));
    return onboardingReply('checked', 200, { check });
  } catch (error) {
    if (error instanceof BackendRequestError) return onboardingReply(error.status === 401 ? 'session' : 'denied', error.status);
    return onboardingReply('unavailable', 503);
  }
}
