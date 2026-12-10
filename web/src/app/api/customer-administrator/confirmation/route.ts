import { forwardLifecycle } from '@/lib/lifecycle-route';
import { parseConfirmationReceipt } from '@/lib/customer-admin-client.mjs';

export const dynamic = 'force-dynamic';

// The signed-in TARGET account confirms only its own prepared assignment.
export async function POST(request: Request) {
  return forwardLifecycle(request, 'confirm', { receipt: parseConfirmationReceipt, success: 'confirmed' });
}
