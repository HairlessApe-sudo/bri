import { WORKSPACE_HOME } from './routes.mjs';
const notices = new Map([
  ['invalid-credentials', 'Email or password could not be verified.'],
  ['mfa-required', 'Verification with your authenticator is required. Check your code or sign in again.'],
  ['session-inactive', 'Your sign-in session is inactive or expired. Sign in again to continue.'],
  ['auth-unavailable', 'BRI could not verify your sign-in right now. Try again later.'],
  ['sign-in-not-verified', 'BRI could not verify your sign-in. Sign in again to continue.'],
  ['account-ineligible', 'Your sign-in was verified, but BRI access is not available. An authorized administrator must assign or restore your access.'],
  ['rate-limited', 'Too many authentication attempts. Please wait before trying again; do not repeatedly submit your password or code.'],
  ['no-tenant-access', 'No active tenant access could be confirmed for this account. Contact authorized BRI support.'],
  ['access-not-confirmed', 'BRI could not confirm active access for this account. Contact authorized BRI support if this persists.'],
  ['no-active-access', 'BRI could not confirm active access for this account. Contact authorized BRI support if this persists.'],
  ['session-cleanup-pending', 'You are signed out. The BRI session revocation could not be confirmed; it will expire automatically.'],
  ['recovery-link-invalid', 'That recovery link is invalid or expired. Request a new one.'],
  ['password-updated', 'Your password was updated. Sign in with your new password and verify your authenticator.'],
  ['password-change-required', 'Choose your own password to continue. Your temporary password cannot be used to open BRI.'],
  ['own-access-changed', 'A change to your own access was applied. Sign in again to continue with your updated access.'],
  ['organisation-suspended', 'Your organisation’s access to BRI is suspended. Your organisation’s information is kept. Contact Black Raven Studios if you have questions.'],
  ['account-password-set', 'Your password is saved. Sign in with your email address and new password to continue with your authenticator app.'],
]);

export function authNotice(reason) {
  return notices.get(reason) ?? '';
}

export class SafeAuthError extends Error {
  constructor(reason) {
    super(authNotice(reason) || authNotice('auth-unavailable'));
    this.name = 'SafeAuthError';
    this.reason = typeof reason === 'string' ? reason : 'auth-unavailable';
  }
}

export function loginRoute(reason) {
  if (reason === 'auth-unavailable') return '/auth/session-unavailable';
  return notices.has(reason) ? `/login?reason=${reason}` : '/login';
}

export function providerFailureReason(error, operation) {
  if (error?.status === 429 || error?.code === 'over_request_rate_limit') return 'rate-limited';
  if (operation === 'password' && error?.code === 'invalid_credentials') return 'invalid-credentials';
  if (operation === 'mfa' && ['mfa_verification_failed', 'mfa_challenge_expired', 'insufficient_aal'].includes(error?.code)) return 'mfa-required';
  if (['session_not_found', 'session_expired', 'refresh_token_not_found', 'refresh_token_already_used'].includes(error?.code)) return 'session-inactive';
  if (error?.name === 'AuthSessionMissingError') return operation === 'session' ? 'signed-out' : 'session-inactive';
  if (error?.name === 'AuthRetryableFetchError' || error?.status >= 500) return 'auth-unavailable';
  return operation === 'password' || operation === 'claims' ? 'sign-in-not-verified' : 'auth-unavailable';
}

// The fixed status/code pairs are the only upstream feedback forwarded to a browser.
export function explicitBriAuthOutcome(response) {
  const code = response.headers.get('x-bri-auth-outcome');
  if (response.status === 401 && ['mfa-required', 'session-inactive'].includes(code)) return code;
  if (response.status === 403 && ['account-ineligible', 'no-tenant-access', 'password-change-required', 'organisation-suspended'].includes(code)) return code;
  if (response.status === 503 && code === 'auth-unavailable') return code;
  return undefined;
}

export function briAuthFailureReason(response) {
  return explicitBriAuthOutcome(response) ?? (response.status === 401 ? 'sign-in-not-verified'
    : response.status === 403 ? 'access-not-confirmed' : 'auth-unavailable');
}

export async function readVerifiedCookie(auth) {
  try {
    const { data, error } = await auth.getSession();
    if (error) return { reason: providerFailureReason(error, 'session') };
    const accessToken = data?.session?.access_token;
    if (!accessToken) return { reason: 'signed-out' };
    const { data: claimsData, error: claimsError } = await auth.getClaims(accessToken);
    if (claimsError) return { reason: providerFailureReason(claimsError, 'claims') };
    const claims = claimsData?.claims;
    if (!claims?.sub || typeof claims.sub !== 'string' || claims.role !== 'authenticated' || claims.is_anonymous === true) {
      return { reason: 'sign-in-not-verified' };
    }
    return { accessToken, claims };
  } catch {
    return { reason: 'auth-unavailable' };
  }
}

export function hasVerifiedTotpSession(claims) {
  return claims?.aal === 'aal2' && Array.isArray(claims.amr)
    && claims.amr.some(entry => entry && typeof entry === 'object' && ['totp', 'mfa/totp'].includes(entry.method));
}

export async function readWorkspaceAuth(auth) {
  const verified = await readVerifiedCookie(auth);
  if (verified.reason) return { reason: verified.reason };
  // A signature-verified aal2 token with a TOTP authentication method is
  // already at the required level. The BRI API re-verifies the live user,
  // verified TOTP factor, aal2 and amr on the same request and fails closed,
  // so the extra provider round trip (listFactors -> getUser) is skipped.
  if (hasVerifiedTotpSession(verified.claims)) return { accessToken: verified.accessToken,
    destination: accountSetupRequired(verified.claims.app_metadata) ? ACCOUNT_SETUP : WORKSPACE_HOME };
  try {
    const { data, error } = await auth.mfa.listFactors();
    if (error) return { reason: providerFailureReason(error, 'mfa') };
    if (!Array.isArray(data?.totp)) return { reason: 'auth-unavailable' };
    const hasVerifiedTotp = data.totp.some(factor => factor.status === 'verified');
    // A prepared administrator account without an authenticator sets its own password first (Release 2).
    if (!hasVerifiedTotp && accountSetupRequired(verified.claims.app_metadata)) return { accessToken: verified.accessToken, destination: ACCOUNT_SETUP };
    return { accessToken: verified.accessToken, destination: resolveMfaRoute({
      currentLevel: verified.claims.aal, nextLevel: hasVerifiedTotp ? 'aal2' : 'aal1', hasVerifiedTotp,
    }) };
  } catch {
    return { reason: 'auth-unavailable' };
  }
}

export function resolveMfaRoute({ currentLevel, nextLevel, hasVerifiedTotp }) {
  if (currentLevel === 'aal2' && nextLevel === 'aal2' && hasVerifiedTotp === true) return WORKSPACE_HOME;
  if (hasVerifiedTotp === true) return '/auth/mfa/challenge';
  return '/auth/mfa/enroll';
}

export const ACCOUNT_SETUP = '/auth/account-setup';

export const ADMINISTRATOR_CONFIRMATION = '/auth/administrator-confirmation';
export const AWAITING_ACTIVATION = '/auth/administrator-confirmation?status=awaiting-activation';
// Set by account setup in this browser tab: after the authenticator is enrolled, the administrator continues
// to confirmation instead of a workspace their pending account cannot open yet. Navigation only; the API decides.
export const ONBOARDING_CONTINUATION_KEY = 'bri-account-setup-continue';

// Release 2: an account BRI provisioned (setup link or temporary password) sets its own password first, then
// enrols an authenticator, then confirms its administrator access. The flag lives in provider app_metadata
// (admin-only). An account that already has an authenticator verifies it before changing its password.
export function accountSetupRequired(appMetadata) {
  return appMetadata?.bri_password_change_required === true;
}

export async function completeBriAuth({ currentLevel, nextLevel, hasVerifiedTotp, startSession, setupRequired = false, continueSetup = false }) {
  if (setupRequired && hasVerifiedTotp !== true) return ACCOUNT_SETUP;
  const destination = resolveMfaRoute({ currentLevel, nextLevel, hasVerifiedTotp });
  if (destination === WORKSPACE_HOME && setupRequired) return ACCOUNT_SETUP;
  // After account setup the BRI API decides: an organisation user (or an already confirmed administrator) gets a
  // session and the workspace; a prepared administrator is refused and continues at confirmation below.
  void continueSetup;
  if (destination === WORKSPACE_HOME) {
    try { await startSession(); }
    catch (error) {
      // Fully verified (password + TOTP) but no active BRI access yet: a prepared customer administrator still
      // onboarding, or one whose organisation awaits activation. The onboarding page lets them confirm their own
      // access and shows where they stand; it grants nothing (the API decides confirmation).
      if (error?.reason === 'account-ineligible' || error?.reason === 'no-tenant-access') return ADMINISTRATOR_CONFIRMATION;
      // A temporary password must be replaced first: the API refuses a BRI session until then.
      if (error?.reason === 'password-change-required') return ACCOUNT_SETUP;
      throw error;
    }
  }
  return destination;
}

export function buildRecoveryCallbackUrl(env) {
  const isProduction = env.NODE_ENV === 'production';
  const configured = env.BRI_WEB_ORIGIN || (isProduction ? '' : 'http://127.0.0.1:3000');
  if (!configured) throw new Error('BRI_WEB_ORIGIN must be configured for password recovery.');

  let origin;
  try {
    origin = new URL(configured);
  } catch {
    throw new Error('BRI_WEB_ORIGIN must be a valid origin.');
  }
  const loopback = ['127.0.0.1', 'localhost', '[::1]'].includes(origin.hostname);
  if (
    origin.username
    || origin.password
    || origin.pathname !== '/'
    || origin.search
    || origin.hash
    || origin.hostname.endsWith('.')
    || (isProduction && origin.protocol !== 'https:')
    || (!isProduction && origin.protocol !== 'https:' && !(origin.protocol === 'http:' && loopback))
  ) {
    throw new Error('BRI_WEB_ORIGIN must be a safe HTTPS origin (or loopback HTTP in development).');
  }

  const callback = new URL('/auth/callback', origin);
  callback.searchParams.set('next', '/auth/update-password');
  return callback.toString();
}

// UX gate using server-verified claims and server time. The API repeats the
// freshness check at mutation time; rendering this form is not authorization.
export function recoveryState(claims, verifiedTotp, now = Date.now() / 1000) {
  if (!claims?.sub || typeof claims.sub !== 'string' || claims.role !== 'authenticated' || claims.is_anonymous === true) return 'invalid';
  if (verifiedTotp !== true) return 'support';
  if (!Array.isArray(claims.amr) || !claims.amr.every(event => typeof event?.method === 'string')) return 'challenge';
  const events = claims.amr.filter(({method}) => method === 'totp' || method === 'mfa/totp');
  const time = events.length === 1 ? events[0].timestamp : null;
  return claims.aal === 'aal2' && Number.isSafeInteger(time) && time > 0 && time <= now && now - time <= 900
    ? 'ready' : 'challenge';
}

// At most this many verified authenticators are tried for one code (newest first). An account may hold more
// than one verified authenticator (for example after setting up a second app); the provider accepts a valid
// code for any of them, so BRI must not check the code against only the first one it happens to list.
export const MAX_FACTORS_PER_CODE = 3;

export function verifiedTotpFactors(data) {
  const stamp = factor => String(factor?.updated_at ?? factor?.created_at ?? '');
  return (Array.isArray(data?.totp) ? data.totp : []).filter(item => item?.status === 'verified' && typeof item.id === 'string')
    .sort((a, b) => stamp(b).localeCompare(stamp(a))).slice(0, MAX_FACTORS_PER_CODE);
}

// Checks one code against the account's verified authenticators. Returns null when accepted, 'none' when the
// account has no verified authenticator, otherwise throws the provider error of the last attempt. Only a
// rejected code moves on to the next authenticator; any other provider error stops at once.
export async function verifyTotpCode(mfa, code) {
  const {data, error} = await mfa.listFactors();
  if (error) throw error;
  const factors = verifiedTotpFactors(data);
  if (!factors.length) return 'none';
  let last = null;
  for (const factor of factors) {
    const challenge = await mfa.challenge({factorId: factor.id});
    if (challenge.error || !challenge.data?.id) throw challenge.error ?? {code: 'mfa_challenge_failed'};
    const verified = await mfa.verify({factorId: factor.id, challengeId: challenge.data.id, code: code.trim()});
    if (!verified.error) return null;
    last = verified.error;
    if (last?.code !== 'mfa_verification_failed') break;
  }
  throw last;
}

// The verification result has no caller-supplied return URL. Recovery never
// falls through to enrollment or to the workspace session-start path.
export async function verifyTotpChallenge(mfa, code, recovery = false) {
  let outcome;
  try { outcome = await verifyTotpCode(mfa, code); }
  catch (error) {
    throw recovery ? new Error('That code was not accepted. Check the code and try again.') : new SafeAuthError(providerFailureReason(error, 'mfa'));
  }
  if (outcome === 'none') {
    if (recovery) throw new Error('Recovery requires your registered authenticator. Contact BRI support.');
    return '/auth/mfa/enroll';
  }
  return recovery ? '/auth/update-password' : null;
}

// Account setup continues to administrator confirmation after the new sign-in. The marker names the account
// that completed setup, so it never steers a different account signed in later in the same browser tab.
export function onboardingContinuation(stored, userId) {
  return typeof stored === 'string' && typeof userId === 'string' && stored.length > 0 && stored === userId;
}

// Inline step-up (customer administration): the API accepts a TOTP verification at most 15 minutes old
// (provider event time in amr). Ask for a code before sending when the newest TOTP event is older than
// `windowSeconds` (default 14 minutes, one minute of margin) or missing. A UX gate only: the API re-checks.
export function totpFreshness(claims, now = Date.now() / 1000, windowSeconds = 840) {
  if (claims?.aal !== 'aal2' || !Array.isArray(claims.amr)) return 'stale';
  const times = claims.amr.filter(entry => entry && (entry.method === 'totp' || entry.method === 'mfa/totp')
    && Number.isSafeInteger(entry.timestamp) && entry.timestamp > 0 && entry.timestamp <= now + 30).map(entry => entry.timestamp);
  if (!times.length) return 'stale';
  return now - Math.max(...times) <= windowSeconds ? 'fresh' : 'stale';
}
