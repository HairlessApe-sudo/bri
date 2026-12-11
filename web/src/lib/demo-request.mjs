// BRI "Request a demo" — validation, abuse controls and message construction.
// Mirrors the BRS website enquiry pipeline (honeypot, minimum fill time, header-safe
// mailbox validation, nodemailer over TLS) without storing the submission anywhere:
// the request exists only as the notification email to Black Raven Studios.

export const DEMO_INTERESTS = Object.freeze([
  ['knowledge', 'Knowledge Intelligence'],
  ['decision-support', 'Decision Support'],
  ['organisation', 'Organisational structure'],
  ['governance', 'Governance, security and traceability'],
  ['municipal', 'Municipal use cases'],
  ['other', 'Something else'],
]);
const INTEREST_LABEL = new Map(DEMO_INTERESTS);

export const MIN_FILL_MS = 2500;
export const MAX_FILL_MS = 24 * 60 * 60 * 1000;
const EMAIL = /^[^\s<>@",;:\\()[\]]{1,64}@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,63}$/i;
const MAILBOX = /^(?:[^<>\r\n"]{1,100} )?<?[^\s<>@"]{1,64}@[a-z0-9.-]{1,253}\.[a-z]{2,63}>?$/i;
const PHONE = /^\+?[0-9 ()\-.]{6,30}$/;
// Control characters (including CR/LF) are never allowed in single-line fields.
const CONTROL = /[\u0000-\u001f\u007f\u2028\u2029]/;
const CONTROL_EXCEPT_NEWLINE = /[\u0000-\u0009\u000b-\u001f\u007f\u2028\u2029]/;

export const GENERIC_FAILURE = 'Your request could not be sent. Please try again later or email info@brstudios.nl.';
export const NOT_ENABLED = 'Online demo requests are not enabled yet. Please email info@brstudios.nl and we will arrange a demonstration.';

function text(form, name) {
  const value = form.get(name);
  return typeof value === 'string' ? value.normalize('NFC').trim() : '';
}

function singleLine(form, name, label, { min = 0, max }) {
  const value = text(form, name);
  if (CONTROL.test(value)) return { value, error: `${label} contains characters that are not allowed.` };
  if (value.length < min) return { value, error: min === 1 ? `Enter your ${label.toLowerCase()}.` : `${label} is too short.` };
  if (value.length > max) return { value, error: `${label} must be at most ${max} characters.` };
  return { value };
}

/**
 * Validates a submitted FormData. Returns { ok, values, errors } where errors maps
 * field name -> message. Never echoes the raw submission into errors.
 */
export function validateDemoRequest(form) {
  const errors = {};
  const out = {};
  for (const [name, label, rule] of [
    ['fullName', 'Full name', { min: 2, max: 120 }],
    ['organisation', 'Organisation', { min: 2, max: 160 }],
    ['jobTitle', 'Job title', { min: 2, max: 120 }],
  ]) {
    const r = singleLine(form, name, label, rule);
    out[name] = r.value;
    if (r.error) errors[name] = r.error;
  }

  const email = text(form, 'email').toLowerCase();
  out.email = email;
  if (!email) errors.email = 'Enter your business email address.';
  else if (email.length > 254 || CONTROL.test(email) || !EMAIL.test(email)) errors.email = 'Enter a valid email address.';

  const phone = text(form, 'phone');
  out.phone = phone;
  if (phone && (CONTROL.test(phone) || !PHONE.test(phone))) errors.phone = 'Enter a valid phone number, or leave it empty.';

  const interests = [...new Set(form.getAll('interests').filter(v => typeof v === 'string'))];
  out.interests = interests.filter(v => INTEREST_LABEL.has(v));
  if (out.interests.length !== interests.length) errors.interests = 'Choose from the listed areas.';
  else if (out.interests.length === 0) errors.interests = 'Choose at least one area of interest.';

  const message = text(form, 'message').replace(/\r\n?/g, '\n');
  out.message = message;
  if (message.length > 2000) errors.message = 'Additional information must be at most 2000 characters.';
  else if (CONTROL_EXCEPT_NEWLINE.test(message)) errors.message = 'Additional information contains characters that are not allowed.';

  if (form.get('privacy') !== 'accepted') errors.privacy = 'Please confirm that you have read the privacy statement.';

  return { ok: Object.keys(errors).length === 0, values: out, errors };
}

/** Bot signals: a filled honeypot or an implausible fill time. */
export function looksAutomated(form, now) {
  if (text(form, 'website') !== '') return true;
  const started = Number(text(form, 'startedAt'));
  if (!Number.isFinite(started)) return true;
  const elapsed = now - started;
  return elapsed < MIN_FILL_MS || elapsed > MAX_FILL_MS;
}

/** Delivery configuration; reported by variable name only, never by value. */
export function readDemoDeliveryConfig(env) {
  if (env.BRI_DEMO_REQUEST_DELIVERY !== 'enabled') return { state: 'disabled' };
  const required = ['BRI_SMTP_HOST', 'BRI_SMTP_PORT', 'BRI_SMTP_USER', 'BRI_SMTP_PASSWORD', 'BRI_DEMO_REQUEST_FROM', 'BRI_TURNSTILE_SECRET_KEY', 'BRI_WEB_ORIGIN'];
  const missing = required.filter(name => !env[name]?.trim());
  if (missing.length) return { state: 'incomplete', missing };
  const problems = [];
  const port = Number(env.BRI_SMTP_PORT);
  if (!Number.isInteger(port) || port < 1 || port > 65535) problems.push('BRI_SMTP_PORT');
  const secureRaw = (env.BRI_SMTP_SECURE ?? '').trim();
  if (secureRaw !== '' && secureRaw !== 'true' && secureRaw !== 'false') problems.push('BRI_SMTP_SECURE');
  const from = env.BRI_DEMO_REQUEST_FROM.trim();
  if (!MAILBOX.test(from)) problems.push('BRI_DEMO_REQUEST_FROM');
  const recipient = (env.BRI_DEMO_REQUEST_RECIPIENT ?? 'info@brstudios.nl').trim();
  if (!EMAIL.test(recipient)) problems.push('BRI_DEMO_REQUEST_RECIPIENT');
  let hostname = '';
  try { const origin = new URL(env.BRI_WEB_ORIGIN.trim()); if (origin.protocol === 'https:') hostname = origin.hostname; } catch { /* reported below */ }
  if (!hostname) problems.push('BRI_WEB_ORIGIN');
  if (problems.length) return { state: 'invalid', problems };
  return { state: 'ready', config: {
    host: env.BRI_SMTP_HOST.trim(), port, secure: secureRaw === 'true',
    user: env.BRI_SMTP_USER, password: env.BRI_SMTP_PASSWORD, from, recipient,
    turnstileSecret: env.BRI_TURNSTILE_SECRET_KEY,
    origin: env.BRI_WEB_ORIGIN.trim(), hostname,
  } };
}

/** Builds the notification. Subject and headers contain only validated single-line values. */
export function buildDemoEmail(values, { recipient, from, origin, now }) {
  const stamp = new Date(now).toISOString();
  const interests = values.interests.map(v => INTEREST_LABEL.get(v)).join(', ');
  const lines = [
    'A demonstration of BRI was requested through the BRI website.',
    '',
    `Full name:      ${values.fullName}`,
    `Organisation:   ${values.organisation}`,
    `Job title:      ${values.jobTitle}`,
    `Business email: ${values.email}`,
    `Phone:          ${values.phone || '(not provided)'}`,
    `Interests:      ${interests}`,
    '',
    'Additional information:',
    values.message || '(none)',
    '',
    '—',
    `Submitted: ${stamp} (UTC)`,
    `Origin:    BRI website request-a-demo form (${origin})`,
    'The requester acknowledged the Black Raven Studios privacy statement. Reply directly to respond.',
    'This message is the only copy of the request: BRI does not store demo requests.',
  ];
  return {
    to: recipient,
    from,
    replyTo: values.email,
    subject: `New BRI Demo Request — ${values.organisation}`,
    text: lines.join('\n'),
    headers: { 'X-BRI-Origin': 'bri-website-demo-request' },
  };
}

/** Fixed-window limiter keyed by an opaque client key. Per server instance only. */
export function createRateLimiter({ limit = 3, windowMs = 10 * 60 * 1000, maxKeys = 5000 } = {}) {
  const hits = new Map();
  return function allow(key, now) {
    const entry = hits.get(key);
    if (!entry || now - entry.start >= windowMs) {
      if (hits.size >= maxKeys) for (const [k, v] of hits) if (now - v.start >= windowMs) hits.delete(k);
      if (hits.size >= maxKeys) return false; // fail closed under a flood
      hits.set(key, { start: now, count: 1 });
      return true;
    }
    entry.count += 1;
    return entry.count <= limit;
  };
}

export async function verifyTurnstileToken(token, { secret, remoteIp, fetchImpl = fetch, expectedHostname }) {
  if (typeof token !== 'string' || !token || token.length > 2048 || !expectedHostname) return false;
  const body = new URLSearchParams({ secret, response: token });
  if (remoteIp) body.set('remoteip', remoteIp);
  try {
    const response = await fetchImpl('https://challenges.cloudflare.com/turnstile/v0/siteverify', { method: 'POST', body, signal: AbortSignal.timeout(8000) });
    if (!response.ok) return false;
    const result = await response.json();
    if (result?.success !== true) return false;
    if (expectedHostname && result.hostname !== expectedHostname) return false;
    return result.action === 'demo_request';
  } catch {
    return false;
  }
}

/**
 * Full request handling with injected dependencies. Returns a state object for the form:
 * { status: 'sent' } only after the mail server accepted the message.
 */
export async function handleDemoRequest(form, { env, now, clientKey, remoteIp, allow, verifyTurnstile = verifyTurnstileToken, sendMail, log = () => {} }) {
  const delivery = readDemoDeliveryConfig(env);
  if (delivery.state !== 'ready') {
    if (delivery.state !== 'disabled') log('demo_request_config', delivery.state, delivery.missing ?? delivery.problems);
    return { status: 'unavailable', message: NOT_ENABLED };
  }
  if (looksAutomated(form, now)) return { status: 'error', message: GENERIC_FAILURE };
  const checked = validateDemoRequest(form);
  if (!checked.ok) return { status: 'invalid', errors: checked.errors, message: 'Please check the highlighted fields.' };
  if (!allow(clientKey, now)) return { status: 'error', message: 'Too many requests from this connection. Please try again later or email info@brstudios.nl.' };
  // The hostname check is mandatory: readDemoDeliveryConfig requires an https BRI_WEB_ORIGIN.
  const human = await verifyTurnstile(form.get('cf-turnstile-response'), { secret: delivery.config.turnstileSecret, remoteIp, expectedHostname: delivery.config.hostname });
  if (!human) return { status: 'error', message: 'The security check did not complete. Please try again.' };
  const mail = buildDemoEmail(checked.values, { ...delivery.config, now });
  try {
    await sendMail(delivery.config, mail);
  } catch (error) {
    log('demo_request_delivery_failed', error?.code ?? 'unknown');
    return { status: 'error', message: GENERIC_FAILURE };
  }
  return { status: 'sent' };
}
