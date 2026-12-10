import { forwardLifecycle } from '@/lib/lifecycle-route';
import { parseCreationPayload, parseCreationReceipt } from '@/lib/customer-admin-client.mjs';

export const dynamic = 'force-dynamic';

export async function POST(request: Request) {
  let tenant = '';
  return forwardLifecycle(request, 'create', {
    parse: value => { const payload = parseCreationPayload(value); tenant = payload.tenant_id; return payload; },
    receipt: (status, body) => parseCreationReceipt(status, body, tenant), success: 'created',
  });
}
