import { checkMailDelivery } from '@/lib/onboarding-route';

export const dynamic = 'force-dynamic';

// "Check email delivery" (platform administrators): one test message to the BRI support mailbox.
export async function POST(request: Request) {
  return checkMailDelivery(request);
}
