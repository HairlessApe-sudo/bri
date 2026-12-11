import { forwardLifecycle, lifecycleReply } from '@/lib/lifecycle-route';
import { isPreparationTenant, parseRecoveryPayload, parseRecoveryReceipt } from '@/lib/customer-admin-client.mjs';

export const dynamic = 'force-dynamic';

// Administrator recovery (0008). Same guards as the other lifecycle routes; the
// backend independently requires platform authority, recent TOTP and a customer
// below its administrator minimum.
export async function POST(request: Request, context: { params: Promise<{ tenantId: string }> }) {
  const { tenantId } = await context.params;
  if (!isPreparationTenant(tenantId)) return lifecycleReply('invalid', 404);
  return forwardLifecycle(request, 'recover', { tenantId, parse: parseRecoveryPayload,
    receipt: (status, body) => parseRecoveryReceipt(status, body), success: 'recovery-prepared' });
}
