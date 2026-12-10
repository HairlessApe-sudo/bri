// Browser-side courtesy throttle. NOT a security control: the provider's
// server-side rate limit and CAPTCHA are the real barriers. It stops
// accidental hammering and honours a provider 429 instead of retrying.
export function nextCooldownSeconds(consecutiveFailures, reason) {
  if (reason === 'rate-limited') return 60;
  if (reason !== 'invalid-credentials' || consecutiveFailures < 3) return 0;
  return Math.min(300, 15 * 2 ** (consecutiveFailures - 3));
}

export const TURNSTILE_SCRIPT = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';

export function captchaSiteKey(value) {
  return typeof value === 'string' && /^[0-9A-Za-z_-]{8,80}$/.test(value) ? value : '';
}
