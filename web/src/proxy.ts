import { createServerClient } from '@supabase/ssr';
import { NextResponse, type NextRequest } from 'next/server';
import { backendProxyPrefix } from '@/lib/backend-proxy.mjs';

export async function proxy(request: NextRequest) {
  // The API handler validates the method and target before resolving its own session.
  if (backendProxyPrefix.test(request.nextUrl.pathname)) return NextResponse.next();
  // Invitation completion validates its one-use proof independently and rejects
  // ambient sessions. Do not refresh cookies before that boundary, even for an
  // encoded alias which the completion handler will subsequently reject.
  let invitationPath = request.nextUrl.pathname;
  try { invitationPath = decodeURIComponent(invitationPath); } catch { /* malformed paths remain untrusted */ }
  if (invitationPath === '/auth/invite' || invitationPath.startsWith('/auth/invite/')) return NextResponse.next();
  if (
    process.env.BRI_UI_AUTH_MODE !== 'supabase'
    || !process.env.NEXT_PUBLIC_SUPABASE_URL
    || !process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY
  ) {
    return NextResponse.next();
  }

  let response = NextResponse.next({ request });
  const supabase = createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL,
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY,
    {
      cookieOptions: {
        sameSite: 'lax',
        secure: process.env.NODE_ENV === 'production',
      },
      cookies: {
        getAll() {
          return request.cookies.getAll();
        },
        setAll(cookiesToSet) {
          for (const { name, value } of cookiesToSet) request.cookies.set(name, value);
          response = NextResponse.next({ request });
          for (const { name, value, options } of cookiesToSet) {
            response.cookies.set(name, value, options);
          }
        },
      },
    },
  );

  // Refresh cookies only. Authorization remains in the server layout and FastAPI.
  await supabase.auth.getClaims();
  return response;
}

export const config = {
  matcher: ['/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp)$).*)'],
};
