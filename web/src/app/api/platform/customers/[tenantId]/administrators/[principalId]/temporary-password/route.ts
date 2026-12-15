import { forwardOnboarding } from '@/lib/onboarding-route';
import { onboardingPath } from '@/lib/customer-onboarding-client.mjs';

export const dynamic = 'force-dynamic';
type Context = { params: Promise<{ tenantId: string; principalId: string }> };

export async function POST(request: Request, context: Context) {
  const { tenantId, principalId } = await context.params;
  return forwardOnboarding(request, onboardingPath('temporary-password', tenantId, principalId), {
    method: 'POST', successStatus: 200, success: 'reissued',
    receipt: (_status, body) => {
      const b = body as { setup?: string; principal_id?: string; email?: string; temporary_password?: string };
      return b?.setup === 'temporary_password' && b.principal_id === principalId && typeof b.temporary_password === 'string'
        && b.temporary_password.length >= 12 ? { principalId, email: b.email ?? '', temporaryPassword: b.temporary_password } : null;
    },
  });
}
