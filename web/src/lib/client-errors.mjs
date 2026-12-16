// Customer-facing request outcomes. No identity, scope, infrastructure or technology detail.
export function errorMessageForStatus(status) {
  if (status === 403) return 'You do not have access to this information. Your organisation’s administrators manage access.';
  if (status === 404) return 'This item is not available to your account.';
  if (status === 401) return 'Your session has ended. Sign in again to continue.';
  if (status >= 500) return 'BRI is temporarily unavailable. Try again in a moment.';
  return 'Something went wrong. Try again in a moment.';
}
