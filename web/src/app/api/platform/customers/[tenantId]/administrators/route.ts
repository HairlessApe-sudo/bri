import { forwardOnboarding } from '@/lib/onboarding-route';
import { invitationsEnabled, onboardingPath, parseAdministratorAccounts, parseAdministratorRows, parseProvisioningReceipt, type AdministratorPayload } from '@/lib/customer-onboarding-client.mjs';

export const dynamic = 'force-dynamic';
type Context = { params: Promise<{ tenantId: string }> };

// Prepare administrators: rows are re-validated here; existingCount 1 lets the database decide the minimum
// for customers that already have administrators (it requires two at first preparation).
export async function POST(request: Request, context: Context) {
  const { tenantId } = await context.params;
  return forwardOnboarding(request, onboardingPath('administrators', tenantId), {
    method: 'POST', successStatus: 201, success: 'prepared',
    parse: (value) => {
      const rows = (value as { administrators?: unknown })?.administrators;
      if (!Array.isArray(rows)) throw new Error('invalid');
      return parseAdministratorRows(rows.map((r: Record<string, unknown>) => ({ email: r?.email, firstName: r?.first_name, lastName: r?.last_name, method: r?.method })) as never,
        { existingCount: 1, invitations: invitationsEnabled() });
    },
    receipt: (status, body, payload) => parseProvisioningReceipt(status, body, (payload as AdministratorPayload).administrators),
  });
}

export async function GET(request: Request, context: Context) {
  const { tenantId } = await context.params;
  return forwardOnboarding(request, onboardingPath('administrators', tenantId), {
    method: 'GET', successStatus: 200, success: 'prepared', receipt: (_status, body) => parseAdministratorAccounts(body),
  });
}
