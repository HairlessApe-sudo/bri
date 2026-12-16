import { NextResponse } from 'next/server';
import { BackendRequestError, assertNoSpoofedIdentityHeaders, assertSameOriginMutation, edgeHeaders, readProxySessionToken, workspaceApiUrl } from '@/lib/backend-proxy.mjs';
import { featureEnabled } from '@/lib/workspace-features.mjs';
import { createSupabaseServerClient } from '@/lib/supabase/server';
import { smtpSender } from '@/lib/email/transport';

export const dynamic = 'force-dynamic';
type Context = { params: Promise<{ principalId: string }> };
const headers = { 'cache-control': 'no-store, max-age=0', 'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer' };
const reply = (status: number, outcome: string, detail: string) => NextResponse.json({ outcome, detail }, { status, headers });
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

// A customer administrator sends a user their onboarding emails (the approved templates, user variant). The setup
// link exists only in this server's memory while the emails are sent; it is never returned, logged or stored.
export async function POST(request: Request, context: Context) {
  const { principalId } = await context.params;
  const { parseOnboardingIssue, readOnboardingMailConfig, sendOnboardingEmails } = await import('@/lib/email/onboarding-mail.mjs');
  if (!featureEnabled('administration') || !UUID.test(principalId)) return reply(404, 'not-enabled', 'Not available.');
  const mail = readOnboardingMailConfig(process.env);
  if (mail.state !== 'ready') return reply(404, 'not-enabled', 'Email onboarding is not available.');
  try {
    assertSameOriginMutation(request.url, request.headers.get('origin'));
    assertNoSpoofedIdentityHeaders(request.headers);
    if (request.headers.has('authorization') || (await request.text()).length) return reply(400, 'invalid', 'Invalid request.');
    const supabase = await createSupabaseServerClient();
    const token = await readProxySessionToken(supabase.auth, true);
    if (!token) return reply(401, 'session', 'Your session has ended. Sign in again to continue.');
    const issued = await fetch(workspaceApiUrl(`/v1/customer-admin/members/${principalId}/onboarding`), {
      method: 'POST', cache: 'no-store', redirect: 'manual', signal: AbortSignal.timeout(28000),
      headers: { ...edgeHeaders(), authorization: `Bearer ${token}` },
    });
    if (issued.status !== 200) {
      void issued.body?.cancel().catch(() => {});
      if (issued.status === 403) return reply(403, 'denied', 'Verify with your authenticator and try again.');
      if (issued.status === 409) return reply(409, 'conflict', 'This user has already set up their account.');
      return reply(502, 'unavailable', 'The onboarding emails could not be prepared. Try again in a moment.');
    }
    let issue = null;
    try { issue = parseOnboardingIssue(await issued.json(), { principalId, origin: mail.config.origin }); } catch { issue = null; }
    if (!issue) return reply(502, 'unavailable', 'The onboarding emails could not be prepared. Try again in a moment.');
    const sent = await sendOnboardingEmails(issue, mail.config, smtpSender(mail.config), 'user');
    console.info(`[BRI_ONBOARDING_MAIL] audience=user reference=${issue.reference} result=${sent.result} accepted=${sent.accepted}/2`
      + (sent.failure ? ` stage=${sent.failure.stage} code=${sent.failure.code}` : ''));
    return sent.result === 'submitted'
      ? reply(200, 'sent', 'The onboarding emails were accepted by the mail server.')
      : reply(502, 'send-failed', 'The onboarding emails could not be sent. Try again in a moment.');
  } catch (error) {
    if (error instanceof BackendRequestError) return reply(error.status, 'invalid', 'Invalid request.');
    return reply(503, 'unavailable', 'BRI is temporarily unavailable. Try again in a moment.');
  }
}
