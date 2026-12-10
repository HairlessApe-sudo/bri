import { forwardLifecycle, lifecycleReply } from '@/lib/lifecycle-route';
import { isPreparationTenant, parseActivationReceipt } from '@/lib/customer-admin-client.mjs';

export const dynamic = 'force-dynamic';

export async function POST(request: Request, context: { params: Promise<{ tenantId: string }> }) {
  const { tenantId } = await context.params;
  if (!isPreparationTenant(tenantId)) return lifecycleReply('invalid', 404);
  return forwardLifecycle(request, 'activate', { tenantId, receipt: (status, body) => parseActivationReceipt(status, body, tenantId), success: 'activated' });
}
