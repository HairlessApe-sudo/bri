import { forwardOnboarding } from '@/lib/onboarding-route';
import { onboardingPath } from '@/lib/customer-onboarding-client.mjs';

export const dynamic = 'force-dynamic';
type Context = { params: Promise<{ tenantId: string; principalId: string }> };

export async function POST(request: Request, context: Context) {
  const { tenantId, principalId } = await context.params;
  return forwardOnboarding(request, onboardingPath('invitation', tenantId, principalId), {
    method: 'POST', successStatus: 200, success: 'resent',
    receipt: (_status, body) => (body as { setup?: string; principal_id?: string })?.setup === 'invitation_sent'
      && (body as { principal_id?: string }).principal_id === principalId ? { principalId } : null,
  });
}
