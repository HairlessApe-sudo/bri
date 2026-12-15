// Customer administrator onboarding emails (website server only): configuration, validation of the setup
// issued by the BRI API, and sending through the BRS mail server. Values are reported by variable name only;
// credentials, setup links and message contents are never logged or returned to the browser.
import { renderTemplate } from './templates.mjs';

const MAILBOX = /^(?:[^<>\r\n"]{1,100} )?<?[^\s<>@"]{1,64}@[a-z0-9.-]{1,253}\.[a-z]{2,63}>?$/i;
const EMAIL = /^[^\s<>@",;:\\()[\]]{1,64}@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,63}$/i;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

/** SMTP and sender configuration for BRI transactional email (the BRS mail server). */
export function readOnboardingMailConfig(env) {
  const required = ['BRI_SMTP_HOST', 'BRI_SMTP_PORT', 'BRI_SMTP_USER', 'BRI_SMTP_PASSWORD', 'BRI_MAIL_FROM', 'BRI_SUPPORT_EMAIL', 'BRI_WEB_ORIGIN'];
  const missing = required.filter(name => !env[name]?.trim());
  if (missing.length) return { state: 'incomplete', missing };
  const problems = [];
  const port = Number(env.BRI_SMTP_PORT);
  if (!Number.isInteger(port) || port < 1 || port > 65535) problems.push('BRI_SMTP_PORT');
  const secureRaw = (env.BRI_SMTP_SECURE ?? '').trim();
  if (secureRaw !== '' && secureRaw !== 'true' && secureRaw !== 'false') problems.push('BRI_SMTP_SECURE');
  const from = env.BRI_MAIL_FROM.trim();
  if (!MAILBOX.test(from)) problems.push('BRI_MAIL_FROM');
  const support = env.BRI_SUPPORT_EMAIL.trim().toLowerCase();
  if (!EMAIL.test(support)) problems.push('BRI_SUPPORT_EMAIL');
  let origin = '';
  try { const url = new URL(env.BRI_WEB_ORIGIN.trim()); if (url.protocol === 'https:') origin = url.origin; } catch { /* reported below */ }
  if (!origin) problems.push('BRI_WEB_ORIGIN');
  if (problems.length) return { state: 'invalid', problems };
  // Port 465 is implicit TLS; any other port must upgrade with STARTTLS (requireTLS).
  return { state: 'ready', config: { host: env.BRI_SMTP_HOST.trim(), port, secure: secureRaw ? secureRaw === 'true' : port === 465,
    user: env.BRI_SMTP_USER, password: env.BRI_SMTP_PASSWORD, from, support, origin } };
}

/** The setup the BRI API issued for one administrator; anything unexpected is refused (null). */
export function parseOnboardingIssue(body, { principalId, origin }) {
  const keys = ['reference', 'principal_id', 'email', 'first_name', 'last_name', 'customer_name', 'login_url', 'setup_url', 'expires_at', 'expires_in_hours'];
  if (!body || typeof body !== 'object' || Object.keys(body).length !== keys.length || !keys.every(k => Object.hasOwn(body, k))) return null;
  if (!UUID.test(String(body.reference)) || body.principal_id !== principalId || typeof body.email !== 'string' || !EMAIL.test(body.email)) return null;
  if (typeof body.setup_url !== 'string' || !body.setup_url.startsWith(`${origin}/auth/account-setup?token_hash=`)) return null;
  if (body.login_url !== `${origin}/login` || typeof body.customer_name !== 'string' || typeof body.first_name !== 'string') return null;
  if (typeof body.expires_in_hours !== 'number' || typeof body.expires_at !== 'string') return null;
  return { reference: body.reference, email: body.email, firstName: body.first_name || body.email, lastName: body.last_name ?? '',
           customerName: body.customer_name, loginUrl: body.login_url, setupUrl: body.setup_url,
           expiresAt: body.expires_at, expiresInHours: body.expires_in_hours };
}

/** Builds both emails; throws (nothing is sent) if any value is unusable. */
export function buildOnboardingEmails(issue, config) {
  const input = { ...issue, supportEmail: config.support };
  const headers = { 'Auto-Submitted': 'auto-generated', 'X-Auto-Response-Suppress': 'All' };
  return ['customer-administrator-welcome', 'customer-administrator-activation'].map(name => {
    const { subject, html, text } = renderTemplate(name, input, { origin: config.origin });
    return { from: config.from, to: issue.email, replyTo: config.support, subject, html, text, headers };
  });
}

/**
 * Sends Welcome, then Activate. 'submitted' only when the mail server accepted both; the second is not sent
 * if the first fails. Acceptance by the mail server is not delivery to the mailbox.
 */
export async function sendOnboardingEmails(issue, config, sendMail) {
  let messages;
  try { messages = buildOnboardingEmails(issue, config); } catch { return 'failed'; }
  for (const message of messages) {
    try {
      const info = await sendMail(message);
      const accepted = Array.isArray(info?.accepted) ? info.accepted.map(a => String(typeof a === 'string' ? a : a?.address).toLowerCase()) : [];
      if (!accepted.includes(issue.email.toLowerCase())) return 'failed';
    } catch { return 'failed'; }
  }
  return 'submitted';
}
