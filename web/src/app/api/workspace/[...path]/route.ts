import { NextResponse } from 'next/server';
import { BackendRequestError, assertNoSpoofedIdentityHeaders, assertSameOriginMutation, edgeHeaders, readProxySessionToken, workspaceApiUrl } from '@/lib/backend-proxy.mjs';
import { workspaceRoute } from '@/lib/workspace-features.mjs';
import { createSupabaseServerClient } from '@/lib/supabase/server';

export const dynamic = 'force-dynamic';
export const maxDuration = 30;
type Context = { params: Promise<{ path: string[] }> };
const headers = { 'cache-control': 'no-store, max-age=0', 'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer' };
const reply = (status: number, detail: string) => NextResponse.json({ detail }, { status, headers });

// Release 4 forwarder: only the exact routes in workspace-features.mjs, each behind its own switch. Same guards as the
// onboarding routes: same-origin mutations, no caller Authorization or identity headers, bounded JSON, and the
// aal2 session token from the cookie. The BRI API authorises every request again.
async function forward(request: Request, context: Context) {
  const { path: parts } = await context.params;
  const method = request.method.toUpperCase();
  const url = new URL(request.url);
  const path = `/v1/${parts.join('/')}`;
  const route = workspaceRoute(method, path, url.searchParams);
  if (!route || url.pathname !== `/api/workspace/${parts.join('/')}`) return reply(404, 'Not found.');
  try {
    if (method !== 'GET') assertSameOriginMutation(request.url, request.headers.get('origin'));
    assertNoSpoofedIdentityHeaders(request.headers);
    if (request.headers.has('authorization')) return reply(400, 'Invalid request.');
    let body: string | undefined;
    if (method === 'POST' || method === 'PUT') {
      const declared = request.headers.get('content-length');
      if (declared !== null && (!/^\d+$/.test(declared) || Number(declared) > route.maxBody)) return reply(413, 'The request is too large.');
      const text = await request.text();
      if (new TextEncoder().encode(text).byteLength > route.maxBody) return reply(413, 'The request is too large.');
      if (text.length) {
        if (!(request.headers.get('content-type') ?? '').startsWith('application/json')) return reply(415, 'Invalid request.');
        try { body = JSON.stringify(JSON.parse(text)); } catch { return reply(400, 'Invalid request.'); }
      }
    } else if (method === 'DELETE' && (await request.text()).length) return reply(400, 'Invalid request.');
    const supabase = await createSupabaseServerClient();
    const token = await readProxySessionToken(supabase.auth, true);
    if (!token) return reply(401, 'Your session has ended. Sign in again to continue.');
    const upstream = await fetch(workspaceApiUrl(path, url.search), {
      method, cache: 'no-store', redirect: 'manual', signal: AbortSignal.timeout(28000),
      headers: { ...edgeHeaders(), authorization: `Bearer ${token}`, ...(body !== undefined ? { 'content-type': 'application/json' } : {}) },
      ...(body !== undefined ? { body } : {}),
    });
    if (upstream.status === 204) return new NextResponse(null, { status: 204, headers });
    const text = await upstream.text();
    let parsed: unknown;
    try { parsed = JSON.parse(text); } catch { return reply(502, 'BRI is temporarily unavailable. Try again in a moment.'); }
    // Validation errors from the API carry field details; reduce them to one plain sentence.
    if (upstream.status === 422 && parsed && typeof parsed === 'object' && Array.isArray((parsed as { detail?: unknown }).detail))
      return reply(422, 'Some of the information is not valid. Check the form and try again.');
    return NextResponse.json(parsed, { status: upstream.status, headers });
  } catch (error) {
    if (error instanceof BackendRequestError) return reply(error.status, error.status === 401 ? 'Your session has ended. Sign in again to continue.' : 'Invalid request.');
    return reply(503, 'BRI is temporarily unavailable. Try again in a moment.');
  }
}

export { forward as GET, forward as POST, forward as PUT, forward as DELETE };
