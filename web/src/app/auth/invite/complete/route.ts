import { completeCustomerInvite } from '../../../../lib/customer-invite.mjs';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

export async function POST(request: Request) {
  // Never read provider configuration or a key while initial setup is OFF.
  if (process.env.BRI_CUSTOMER_INVITE_SETUP !== 'qualified') {
    return completeCustomerInvite(request, {enabled: 'off'});
  }
  return completeCustomerInvite(request, {
    enabled: 'qualified',
    nodeEnv: process.env.NODE_ENV,
    vercel: process.env.VERCEL,
    mode: process.env.BRI_UI_AUTH_MODE,
    origin: process.env.BRI_WEB_ORIGIN,
    provider: process.env.NEXT_PUBLIC_SUPABASE_URL,
    publishableKey: process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY,
  });
}
