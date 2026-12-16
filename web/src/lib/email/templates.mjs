// BRI transactional email templates (server only). One branded layout and a registry of templates; each
// template returns { subject, text, html } from validated values. Every value is escaped for HTML; subjects
// and headers carry single-line values only. No images, tracking or external resources.
//
// Registry: templates are added here as features need them (customer user onboarding, password recovery,
// account security notifications, administrator recovery). This release implements the two customer
// administrator onboarding templates only.

const BRAND = Object.freeze({ navy: '#020618', accent: '#1d4ed8', ink: '#20242c', muted: '#5d626d', line: '#e3e4e8', tint: '#eff6ff' });
const CONTROL = /[\u0000-\u001f\u007f\u2028\u2029]/;

export class TemplateInputError extends Error {}

export function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch]);
}

function line(value, name, max = 200) {
  if (typeof value !== 'string' || !value.trim() || value.length > max || CONTROL.test(value)) throw new TemplateInputError(`invalid ${name}`);
  return value.trim();
}

function httpsUrl(value, name, origin) {
  let url;
  try { url = new URL(line(value, name, 2048)); } catch { throw new TemplateInputError(`invalid ${name}`); }
  if (url.protocol !== 'https:' || (origin && url.origin !== origin)) throw new TemplateInputError(`invalid ${name}`);
  return url.toString();
}

// The shared BRI layout. blocks: [{ heading?, paragraphs?: string[], steps?: string[], button?: { label, url }, note? }]
// Strings are plain text; the layout escapes them.
export function renderLayout({ preheader, title, blocks, footer }) {
  const p = text => `<p style="margin:0 0 14px;font-size:15px;line-height:1.6;color:${BRAND.ink}">${escapeHtml(text)}</p>`;
  const body = blocks.map(block => [
    block.heading ? `<h2 style="margin:22px 0 10px;font-size:17px;font-weight:600;color:${BRAND.ink}">${escapeHtml(block.heading)}</h2>` : '',
    ...(block.paragraphs ?? []).map(p),
    block.steps ? `<ol style="margin:0 0 16px;padding-left:22px;font-size:15px;line-height:1.6;color:${BRAND.ink}">${block.steps.map(s => `<li style="margin:0 0 8px">${escapeHtml(s)}</li>`).join('')}</ol>` : '',
    block.button ? `<p style="margin:22px 0"><a href="${escapeHtml(block.button.url)}" style="display:inline-block;padding:13px 22px;background:${BRAND.accent};color:#ffffff;text-decoration:none;font-weight:600;font-size:15px;border-radius:5px">${escapeHtml(block.button.label)}</a></p>` : '',
    block.note ? `<p style="margin:0 0 14px;padding:12px 14px;background:${BRAND.tint};font-size:13px;line-height:1.55;color:${BRAND.muted}">${escapeHtml(block.note)}</p>` : '',
  ].join('')).join('');
  const html = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escapeHtml(title)}</title></head>
<body style="margin:0;padding:0;background:#f1f2f5;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif">
<span style="display:none;max-height:0;overflow:hidden;opacity:0">${escapeHtml(preheader)}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f1f2f5"><tr><td align="center" style="padding:28px 12px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background:#ffffff;border:1px solid ${BRAND.line}">
<tr><td style="background:${BRAND.navy};padding:20px 28px;color:#ffffff"><strong style="font-size:18px;letter-spacing:.13em">BRI</strong><span style="display:block;margin-top:3px;font-size:11px;color:#a6abb8">Black Raven Intelligence · Black Raven Studios</span></td></tr>
<tr><td style="padding:28px">
<h1 style="margin:0 0 18px;font-size:24px;font-weight:500;color:${BRAND.ink}">${escapeHtml(title)}</h1>
${body}
</td></tr>
<tr><td style="padding:18px 28px;border-top:1px solid ${BRAND.line};font-size:12px;line-height:1.55;color:${BRAND.muted}">${footer.map(escapeHtml).join('<br>')}</td></tr>
</table></td></tr></table></body></html>`;
  const text = [title, '', ...blocks.flatMap(block => [
    ...(block.heading ? [block.heading.toUpperCase()] : []),
    ...(block.paragraphs ?? []),
    ...(block.steps ?? []).map((s, i) => `${i + 1}. ${s}`),
    ...(block.button ? [`${block.button.label}: ${block.button.url}`] : []),
    ...(block.note ? [block.note] : []),
    '',
  ]), '--', ...footer].join('\n');
  return { html, text };
}

function administratorValues(input, origin) {
  return {
    firstName: line(input.firstName, 'first name', 80),
    lastName: typeof input.lastName === 'string' && input.lastName.trim() ? line(input.lastName, 'last name', 80) : '',
    customerName: line(input.customerName, 'customer name', 120),
    email: line(input.email, 'email', 254),
    loginUrl: httpsUrl(input.loginUrl, 'login address', origin),
    supportEmail: line(input.supportEmail, 'support address', 254),
  };
}

const FOOTER = support => [
  'This email was sent by BRI, Black Raven Studios, because a BRS platform administrator prepared an administrator account for you.',
  `Questions? Contact BRI support: ${support}. BRI and Black Raven Studios will never ask for your password or authenticator code.`,
];

// Email 1 — Welcome to BRI (no link that grants access, no password).
function customerAdministratorWelcome(input, { origin } = {}) {
  const v = administratorValues(input, origin);
  const subject = `Welcome to BRI — administrator account for ${v.customerName}`;
  const { html, text } = renderLayout({
    preheader: `Your BRI administrator account for ${v.customerName} is ready to be set up.`,
    title: 'Welcome to BRI',
    blocks: [
      { paragraphs: [`Dear ${v.firstName}${v.lastName ? ` ${v.lastName}` : ''},`,
        `An administrator account has been prepared for you in BRI (Black Raven Intelligence) for ${v.customerName}. As a customer administrator you manage your organisation’s administrators, users and access in BRI.`] },
      { heading: 'Your account', paragraphs: [`Organisation: ${v.customerName}`, `Account email address: ${v.email}`, `BRI sign-in address: ${v.loginUrl}`] },
      { heading: 'Setting up your account', paragraphs: ['A separate email, “Activate your BRI account”, contains your personal setup link. Then:'],
        steps: [
          'Open the setup link from the “Activate your BRI account” email and choose Continue.',
          'Choose your own password of at least 12 characters, with upper- and lower-case letters and a digit. Do not reuse a password from another service.',
          'Set up an authenticator app (for example Microsoft Authenticator, Google Authenticator or 1Password): scan the QR code BRI shows and enter the 6-digit code. BRI asks for a code from this app every time you sign in.',
          'Confirm your administrator access on the confirmation page. This makes your account eligible as an administrator of your organisation.',
        ] },
      { heading: 'After setup', paragraphs: [`Sign in at ${v.loginUrl} with your email address, your password and a code from your authenticator app. Your organisation becomes available in BRI once at least two of its administrators have completed these steps and Black Raven Studios has activated it.`] },
      { note: 'Keep your authenticator app safe. If you lose access to it, contact BRI support; nobody at Black Raven Studios can see or reset your password.' },
    ],
    footer: FOOTER(v.supportEmail),
  });
  return { subject, html, text };
}

// Email 2 — Activate your BRI account (single-use, expiring setup link; never a password).
function customerAdministratorActivation(input, { origin } = {}) {
  const v = administratorValues(input, origin);
  const setupUrl = httpsUrl(input.setupUrl, 'setup link', origin);
  const setup = new URL(setupUrl);
  if (setup.pathname !== '/auth/account-setup' || setup.searchParams.get('type') !== 'recovery'
      || !/^[A-Za-z0-9_-]{16,256}$/.test(setup.searchParams.get('token_hash') ?? '')) throw new TemplateInputError('invalid setup link');
  const hours = Number(input.expiresInHours);
  if (!Number.isFinite(hours) || hours <= 0 || hours > 24) throw new TemplateInputError('invalid expiry');
  const expires = new Date(String(input.expiresAt));
  if (Number.isNaN(expires.getTime())) throw new TemplateInputError('invalid expiry');
  const until = `${new Intl.DateTimeFormat('en-GB', { dateStyle: 'long', timeStyle: 'short', timeZone: 'Europe/Amsterdam' }).format(expires)} (Amsterdam time)`;
  const lifetime = hours >= 1 ? `${Number.isInteger(hours) ? hours : hours.toFixed(1)} hour${hours === 1 ? '' : 's'}` : `${Math.round(hours * 60)} minutes`;
  const { html, text } = renderLayout({
    preheader: `Your personal BRI setup link for ${v.customerName}. Valid for ${lifetime}.`,
    title: 'Activate your BRI account',
    blocks: [
      { paragraphs: [`Dear ${v.firstName},`, `Use the button below to set up your BRI administrator account for ${v.customerName} (${v.email}).`] },
      { button: { label: 'Set up my account', url: setupUrl } },
      { paragraphs: [`This link is personal, works once and expires after ${lifetime}, on ${until}. Opening it shows a Continue button; your link is used only when you choose Continue.`] },
      { heading: 'Link expired or already used?', paragraphs: [`Ask your Black Raven Studios contact or BRI support (${v.supportEmail}) to send new onboarding instructions. A new link replaces this one; this one then no longer works.`] },
      { note: 'This email contains no password. Do not forward it: anyone with this link can set up your account until it is used or expires.' },
    ],
    footer: FOOTER(v.supportEmail),
  });
  return { subject: `Activate your BRI account — ${v.customerName}`, html, text };
}

// Organisation users (invited by their own organisation's administrator): same layout and setup steps, without the
// administrator confirmation and activation steps.
const USER_FOOTER = support => [
  'This email was sent by BRI, Black Raven Studios, because an administrator of your organisation created a BRI account for you.',
  `Questions? Contact your organisation’s BRI administrator or BRI support: ${support}. BRI and Black Raven Studios will never ask for your password or authenticator code.`,
];

function customerUserWelcome(input, { origin } = {}) {
  const v = administratorValues(input, origin);
  const { html, text } = renderLayout({
    preheader: `Your BRI account for ${v.customerName} is ready to be set up.`,
    title: 'Welcome to BRI',
    blocks: [
      { paragraphs: [`Dear ${v.firstName}${v.lastName ? ` ${v.lastName}` : ''},`,
        `An administrator of ${v.customerName} has created a BRI (Black Raven Intelligence) account for you. BRI is your organisation’s environment for its knowledge and decision support.`] },
      { heading: 'Your account', paragraphs: [`Organisation: ${v.customerName}`, `Account email address: ${v.email}`, `BRI sign-in address: ${v.loginUrl}`] },
      { heading: 'Setting up your account', paragraphs: ['A separate email, “Activate your BRI account”, contains your personal setup link. Then:'],
        steps: [
          'Open the setup link from the “Activate your BRI account” email and choose Continue.',
          'Choose your own password of at least 12 characters, with upper- and lower-case letters and a digit. Do not reuse a password from another service.',
          'Set up an authenticator app (for example Microsoft Authenticator, Google Authenticator or 1Password): scan the QR code BRI shows and enter the 6-digit code. BRI asks for a code from this app every time you sign in.',
        ] },
      { heading: 'After setup', paragraphs: [`Sign in at ${v.loginUrl} with your email address, your password and a code from your authenticator app. What you can see in BRI is decided by your organisation’s administrators.`] },
      { note: 'Keep your authenticator app safe. If you lose access to it, contact your organisation’s BRI administrator.' },
    ],
    footer: USER_FOOTER(v.supportEmail),
  });
  return { subject: `Welcome to BRI — your account for ${v.customerName}`, html, text };
}

function customerUserActivation(input, options = {}) {
  const rendered = customerAdministratorActivation(input, options);
  const v = administratorValues(input, options.origin);
  const swap = value => value
    .replaceAll(`set up your BRI administrator account for ${v.customerName}`, `set up your BRI account for ${v.customerName}`)
    .replaceAll('Ask your Black Raven Studios contact or BRI support', 'Ask your organisation’s BRI administrator or BRI support')
    .replaceAll(FOOTER(v.supportEmail)[0], USER_FOOTER(v.supportEmail)[0]);
  return { subject: rendered.subject, html: swap(rendered.html), text: swap(rendered.text) };
}

export const TEMPLATES = Object.freeze({
  'customer-user-welcome': customerUserWelcome,
  'customer-user-activation': customerUserActivation,
  'customer-administrator-welcome': customerAdministratorWelcome,
  'customer-administrator-activation': customerAdministratorActivation,
});

export function renderTemplate(name, input, options) {
  const template = Object.hasOwn(TEMPLATES, name) ? TEMPLATES[name] : null;
  if (!template) throw new TemplateInputError('unknown template');
  return template(input, options);
}
