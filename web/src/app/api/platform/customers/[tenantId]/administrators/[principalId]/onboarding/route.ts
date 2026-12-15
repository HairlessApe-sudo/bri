import { sendOnboardingInstructions } from '@/lib/onboarding-route';

export const dynamic = 'force-dynamic';
type Context = { params: Promise<{ tenantId: string; principalId: string }> };

// "Send onboarding instructions": the BRI API issues a single-use setup link for this prepared administrator;
// this server sends the two BRI emails through the BRS mail server and reports only the outcome.
export async function POST(request: Request, context: Context) {
  const { tenantId, principalId } = await context.params;
  return sendOnboardingInstructions(request, tenantId, principalId);
}
