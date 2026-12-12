import 'server-only';
import { NextResponse } from 'next/server';
import { AnswerInputError, parseAnswerResponse, parseQuestion } from '@/lib/ai-answers.mjs';
import { BackendRequestError, assertNoSpoofedIdentityHeaders, assertSameOriginMutation, edgeHeaders, intelligenceAnswersUrl, readProxySessionToken } from '@/lib/backend-proxy.mjs';
import { createSupabaseServerClient } from '@/lib/supabase/server';

export const dynamic = 'force-dynamic';
export const maxDuration = 60;

const headers = { 'cache-control': 'no-store, max-age=0', 'x-content-type-options': 'nosniff' };
const reply = (status: number, body: Record<string, unknown>) => NextResponse.json(body, { status, headers });
export const answersEnabled = () => ['deterministic', 'gateway'].includes(process.env.BRI_UI_AI_ANSWERS ?? '');
const MAX_BODY = 2048;

// Same guards as the other mutation-style routes: feature gate first, same-origin, no
// caller-supplied identity, bounded strict JSON; the BRI API authorizes knowledge itself.
export async function POST(request: Request) {
  if (!answersEnabled()) return reply(404, { error: 'not_enabled' });
  try {
    assertSameOriginMutation(request.url, request.headers.get('origin'));
    assertNoSpoofedIdentityHeaders(request.headers);
  } catch (error) {
    return reply(error instanceof BackendRequestError ? error.status : 400, { error: 'invalid' });
  }
  if (request.headers.has('authorization')) return reply(400, { error: 'invalid' });
  if (!(request.headers.get('content-type') ?? '').startsWith('application/json')) return reply(415, { error: 'invalid' });
  const declared = request.headers.get('content-length');
  if (declared !== null && (!/^\d+$/.test(declared) || Number(declared) > MAX_BODY)) return reply(413, { error: 'invalid' });
  let payload;
  try {
    const raw = await request.text();
    if (new TextEncoder().encode(raw).byteLength > MAX_BODY) return reply(413, { error: 'invalid' });
    payload = parseQuestion(JSON.parse(raw));
  } catch (error) {
    return reply(422, { error: 'invalid', message: error instanceof AnswerInputError ? error.message : 'Invalid request.' });
  }
  const supabase = await createSupabaseServerClient();
  const token = await readProxySessionToken(supabase.auth, false);
  if (!token) return reply(401, { error: 'session' });
  let upstream: Response;
  try {
    upstream = await fetch(intelligenceAnswersUrl(), {
      method: 'POST', redirect: 'manual', cache: 'no-store', signal: AbortSignal.timeout(58_000),
      headers: { ...edgeHeaders(), authorization: `Bearer ${token}`, 'content-type': 'application/json' },
      body: JSON.stringify(payload),
    });
  } catch {
    return reply(504, { error: 'unavailable' });
  }
  if (upstream.status === 404) return reply(404, { error: 'not_enabled' });
  if (upstream.status === 401) return reply(401, { error: 'session' });
  if (upstream.status === 403) return reply(403, { error: 'denied' });
  if (!upstream.ok) return reply(502, { error: 'unavailable' });
  try {
    const text = await upstream.text();
    if (text.length > 200_000) return reply(502, { error: 'unavailable' });
    return reply(200, { result: parseAnswerResponse(JSON.parse(text)) });
  } catch {
    return reply(502, { error: 'unavailable' });
  }
}
