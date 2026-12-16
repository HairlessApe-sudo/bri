// Shared account presentation and validation for BRS Platform Administration and customer workspaces.
// Presentation only: the identity provider and the BRI API remain the authorities.

const NAME = /^[^\p{Cc}\p{Cf}\p{Zl}\p{Zp}]{1,80}$/u;

/** Trimmed name or null; rejects control/format characters and over-long values. */
export function cleanName(value) {
  if (typeof value !== 'string') return null;
  const trimmed = value.trim().replace(/\s+/g, ' ');
  return trimmed && NAME.test(trimmed) ? trimmed : null;
}

/** First and last name from the account's own profile data, each validated. */
export function profileNames(userMetadata) {
  const meta = userMetadata && typeof userMetadata === 'object' ? userMetadata : {};
  return { firstName: cleanName(meta.first_name) ?? '', lastName: cleanName(meta.last_name) ?? '' };
}

/** @typedef {{firstName?: string, lastName?: string, email?: string|null}} NameParts */

/** "First Last"; falls back to the email's mailbox part, then to a neutral label. Never an identifier. */
/** @param {NameParts} [parts] */
export function displayName({ firstName = '', lastName = '', email = null } = {}) {
  const full = [firstName, lastName].filter(Boolean).join(' ');
  if (full) return full;
  const mailbox = typeof email === 'string' ? email.split('@')[0] : '';
  return mailbox && NAME.test(mailbox) ? mailbox : 'Your account';
}

/** @param {NameParts} [parts] */
export function initials({ firstName = '', lastName = '', email = null } = {}) {
  const letters = [firstName, lastName].filter(Boolean).map((part) => Array.from(part)[0]).join('');
  if (letters) return letters.toUpperCase();
  const first = typeof email === 'string' ? Array.from(email)[0] : '';
  return first && /\p{L}|\p{N}/u.test(first) ? first.toUpperCase() : '?';
}

/** Application roles from the server-resolved navigation context (never from client input). */
export function applicationRoles(context) {
  if (!context?.authorization) return [];
  if (context.authorization.platform_administrator) return ['BRS platform administrator'];
  const customer = context.authorization.customers?.[0];
  if (!customer) return [];
  return [customer.administrator ? 'Organisation administrator' : 'Member'];
}

export function validateProfile({ firstName, lastName }) {
  const first = cleanName(firstName);
  const last = cleanName(lastName);
  if (!first) return { error: 'Enter your first name (up to 80 characters).', field: 'firstName' };
  if (!last) return { error: 'Enter your last name (up to 80 characters).', field: 'lastName' };
  return { value: { first_name: first, last_name: last } };
}

/** Plain-language outcome of an identity-provider error during a password change. */
export function passwordChangeError(error) {
  const code = error?.code ?? error?.error_code ?? '';
  const status = error?.status;
  if (code === 'same_password') return 'Your new password must be different from your current password.';
  if (code === 'weak_password') return 'That password is too easy to guess. Choose a longer or less common password.';
  if (code === 'invalid_credentials' || code === 'current_password_mismatch' || code === 'current_password_required')
    return 'Your current password is not correct.';
  if (code === 'mfa_verification_failed' || code === 'mfa_challenge_expired') return 'That authenticator code was not accepted. Check the code and try again.';
  if (code === 'reauthentication_needed' || code === 'insufficient_aal') return 'For your security, sign out and sign in again, then change your password.';
  if (code === 'captcha_failed') return 'The security check did not complete. Try again.';
  if (code === 'over_request_rate_limit' || code === 'over_email_send_rate_limit' || status === 429) return 'Too many attempts. Wait a few minutes and try again.';
  return 'Your password could not be changed. Nothing was changed; try again.';
}
