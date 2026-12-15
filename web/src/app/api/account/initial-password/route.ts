import { forwardOnboarding } from '@/lib/onboarding-route';
import { OnboardingInputError, PASSWORD_RULE, passwordAcceptable } from '@/lib/customer-onboarding-client.mjs';

export const dynamic = 'force-dynamic';

// The signed-in account sets its own first password (after invitation) or replaces a temporary one.
export async function POST(request: Request) {
  return forwardOnboarding(request, '/v1/account/initial-password', {
    method: 'POST', successStatus: 204, success: 'prepared', allowFirstFactor: true,
    parse: (value) => {
      const password = (value as { password?: unknown })?.password;
      if (!passwordAcceptable(password) || Object.keys(value as object).length !== 1) throw new OnboardingInputError(PASSWORD_RULE, 'password');
      return { password };
    },
    receipt: () => ({}),
  });
}
