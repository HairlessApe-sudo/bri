import { createClient } from '@supabase/supabase-js';

const PROVIDER = 'https://bwqdyibvuecgthtatrtv.supabase.co';
const CUSTOMERS = new Set(['blackravenstudios@outlook.com', 'ray.fluffy@outlook.com']);
const PLATFORM = '0b7ebbdb-dadd-4ede-91df-4cc5243aac80';
const BODY_LIMIT = 8192;

function reply(status, outcome) {
  return Response.json({outcome}, {status, headers: {
    'cache-control': 'no-store, max-age=0',
    'referrer-policy': 'no-referrer',
    'x-content-type-options': 'nosniff',
    'content-security-policy': "default-src 'none'; frame-ancestors 'none'",
  }});
}

// This endpoint accepts only a flat three-string JSON object. Parse decoded
// keys individually, so duplicate/escaped duplicate proof keys cannot disappear
// through JSON.parse's last-key-wins behaviour. No general nested payloads.
function parseInput(text) {
  const atom = /"(?:[^"\\\u0000-\u001f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"/y;
  let position = 0;
  const space = () => { while (/[ \t\r\n]/.test(text[position] ?? 'x')) position++; };
  const consume = expected => { space(); if (text[position++] !== expected) throw new Error(); };
  const string = () => {
    space(); atom.lastIndex = position;
    const found = atom.exec(text);
    if (!found) throw new Error();
    position = atom.lastIndex;
    return JSON.parse(found[0]);
  };
  const fields = Object.create(null);
  consume('{');
  for (let index = 0; index < 3; index++) {
    if (index) consume(',');
    const key = string();
    if (!['token_hash', 'password', 'password_confirmation'].includes(key) || Object.hasOwn(fields, key)) throw new Error();
    consume(':'); fields[key] = string();
  }
  consume('}'); space();
  if (position !== text.length || !/^[A-Za-z0-9_-]{32,512}$/.test(fields.token_hash)
    || [...fields.password].length < 24 || [...fields.password].length > 1024 || !fields.password.isWellFormed()
    || fields.password !== fields.password_confirmation) throw new Error();
  return fields;
}

async function readInput(request) {
  if (!/^application\/json(?:;\s*charset=utf-8)?$/i.test(request.headers.get('content-type') ?? '')
    || request.headers.has('content-encoding')) throw new Error();
  const declared = request.headers.get('content-length');
  if (declared !== null && (!/^(0|[1-9][0-9]*)$/.test(declared) || Number(declared) > BODY_LIMIT)) throw new Error();
  const reader = request.body?.getReader();
  if (!reader) throw new Error();
  let timedOut = false;
  const timeout = setTimeout(() => { timedOut = true; void reader.cancel().catch(() => {}); }, 10000);
  const chunks = [];
  let size = 0;
  try {
    while (true) {
      const {done, value} = await reader.read();
      if (timedOut) throw new Error();
      if (done) break;
      size += value.byteLength;
      if (size > BODY_LIMIT) { void reader.cancel().catch(() => {}); throw new Error(); }
      chunks.push(value);
    }
    if (declared !== null && Number(declared) !== size) throw new Error();
    const bytes = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
    return parseInput(new TextDecoder('utf-8', {fatal: true}).decode(bytes));
  } finally { clearTimeout(timeout); reader.releaseLock(); }
}

// A fresh SDK instance with memory-only storage. No SSR cookies, setSession,
// external session input, admin key, native API or native grants exist here.
export async function completeCustomerInvite(request, config, {fetchImpl = globalThis.fetch} = {}) {
  // OFF is the deployed default. Check before any other configuration/body read.
  if (config?.enabled !== 'qualified') return reply(503, 'unavailable');
  let approved;
  try {
    approved = new URL(config.origin);
    if (config.mode !== 'supabase' || config.provider !== PROVIDER
      || typeof config.publishableKey !== 'string' || !/^sb_publishable_[A-Za-z0-9_-]+$/.test(config.publishableKey)
      || approved.origin !== config.origin
      || !(approved.protocol === 'https:' || (config.nodeEnv === 'development' && !config.vercel && approved.protocol === 'http:' && ['127.0.0.1', 'localhost', '[::1]'].includes(approved.hostname)))) throw new Error();
  } catch { return reply(503, 'unavailable'); }
  const target = new URL(request.url);
  if (request.method !== 'POST' || target.origin !== approved.origin || target.pathname !== '/auth/invite/complete' || target.search || target.hash
    || request.headers.get('origin') !== approved.origin
    || request.headers.has('authorization') || request.headers.has('cookie')
    || (request.headers.has('sec-fetch-site') && request.headers.get('sec-fetch-site') !== 'same-origin')) return reply(403, 'rejected');
  let input;
  try { input = await readInput(request); }
  catch { return reply(400, 'rejected'); }
  let token = null;
  let transportFailed = false;
  let logoutAcknowledged = false;
  const counts = new Map();
  const safeFetch = async (url, init) => {
    try {
      const outgoing = new Request(url, {...init, credentials: 'omit', redirect: 'error', cache: 'no-store', referrerPolicy: 'no-referrer', signal: AbortSignal.timeout(15000)});
      const target = new URL(outgoing.url);
      const operation = outgoing.method + ' ' + target.pathname;
      const allowed = new Map([
        ['POST /auth/v1/verify', 1], ['GET /auth/v1/user', 2],
        ['PUT /auth/v1/user', 1], ['POST /auth/v1/logout', 1],
      ]);
      const count = (counts.get(operation) ?? 0) + 1;
      if (target.origin !== PROVIDER || count > (allowed.get(operation) ?? 0)
        || (target.search && !(operation === 'POST /auth/v1/logout' && target.search === '?scope=local'))
        || (operation !== 'POST /auth/v1/verify' && (!token || outgoing.headers.get('authorization') !== 'Bearer ' + token))) throw new Error();
      counts.set(operation, count);
      const response = await fetchImpl(outgoing);
      if (response.status >= 300 && response.status < 400) throw new Error();
      if (operation === 'POST /auth/v1/logout' && response.status === 204) logoutAcknowledged = true;
      return response;
    } catch {
      // Do not leak fetch exception URLs/bodies through SDK console diagnostics.
      // This is a local failure envelope, never a simulated provider success.
      transportFailed = true;
      return Response.json({msg: 'Invitation request unavailable', code: 'invite_transport_unavailable'}, {status: 400});
    }
  };
  const client = createClient(config.provider, config.publishableKey, {
    auth: {persistSession: false, autoRefreshToken: false, detectSessionInUrl: false, debug: false, storageKey: 'bri-invite-' + crypto.randomUUID()},
    global: {fetch: safeFetch},
  });
  let acknowledged = false;
  try {
    const verified = await client.auth.verifyOtp({token_hash: input.token_hash, type: 'invite'});
    if (verified.error || !verified.data.session?.access_token || !verified.data.user) throw new Error();
    token = verified.data.session.access_token;
    const eligible = candidate => candidate && typeof candidate.id === 'string'
      && /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(candidate.id)
      && candidate.id !== PLATFORM && CUSTOMERS.has(candidate.email)
      && typeof candidate.email_confirmed_at === 'string' && Number.isFinite(Date.parse(candidate.email_confirmed_at));
    const subject = verified.data.user.id;
    const checked = await client.auth.getUser(token);
    if (!eligible(verified.data.user) || checked.error || !eligible(checked.data.user)
      || checked.data.user.id !== subject || checked.data.user.email !== verified.data.user.email) throw new Error();
    const updated = await client.auth.updateUser({password: input.password});
    if (updated.error || !eligible(updated.data.user) || updated.data.user.id !== subject
      || updated.data.user.email !== checked.data.user.email) throw new Error();
    const readback = await client.auth.getUser(token);
    if (readback.error || !eligible(readback.data.user) || readback.data.user.id !== subject
      || readback.data.user.email !== checked.data.user.email) throw new Error();
    acknowledged = true;
  } catch {
    // Any failure after verification starts can have consumed the single-use
    // proof or committed the password. Never retry or claim rollback.
  } finally {
    try {
      const signedOut = await client.auth.signOut({scope: 'local'});
      if (signedOut.error) logoutAcknowledged = false;
    } catch { logoutAcknowledged = false; }
    token = null;
  }
  return acknowledged && logoutAcknowledged && !transportFailed
    ? reply(200, 'provider-acknowledged') : reply(409, 'unconfirmed');
}
