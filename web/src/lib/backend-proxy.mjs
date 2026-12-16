import { parseWorkspaceContext } from './workspace-registry.mjs';
import { governedTarget, prepareGovernedBody } from './governed-workflows.mjs';
import { briAuthFailureReason } from './auth-flow.mjs';
import { DIRECTORY_FILTERS, DIRECTORY_MAX_OFFSET, DIRECTORY_MAX_QUERY, isDirectoryUserId, isHistoryCursor } from './user-directory.mjs';

// Include encoded aliases in the development log and auth-refresh exclusions.
export const backendProxyPrefix = /^\/(?:a|%61)(?:p|%70)(?:i|%69)(?:\/|%2f)(?:b|%62)(?:r|%72)(?:i|%69)(?:[/?]|%2f|$)/i;

export class BackendRequestError extends Error {
  constructor(message, status) {
    super(message);
    this.name = 'BackendRequestError';
    this.status = status;
  }
}

const READ_ROUTES = [
  /^\/health$/,
  /^\/live$/,
  /^\/ready$/,
  /^\/v1\/me\/tenants$/,
  /^\/v1\/organizations\/structure$/,
  /^\/v1\/organizations\/nodes\/[A-Za-z0-9._~-]+$/,
  /^\/v1\/knowledge$/,
  /^\/v1\/knowledge\/search$/,
  /^\/v1\/knowledge\/(?!proposals$)[A-Za-z0-9._~-]+$/,
  /^\/v1\/sources\/(?!(?:csv|csv-intake)$)[A-Za-z0-9._~-]+$/,
];

const PUBLISHED_CSV = /^(\/v1\/(?:knowledge|sources)\/)(csv:[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})$/;
const LEGACY_CSV_SOURCE = /^\/v1\/sources\/(?:csv|csv-intake)$/;
const DIRECTORY_LIST = '/v1/users';

function isCanonicalCsvRead(path, pathname) {
  const published = PUBLISHED_CSV.exec(path);
  if (published) {
    return pathname === undefined || pathname === `/api/bri${published[1]}${encodeURIComponent(published[2])}`;
  }
  // On the normal backend these exact GETs read provenance for legacy IDs.
  // Do not point the proxy at staged intake or share these paths with a future GET collection.
  return LEGACY_CSV_SOURCE.test(path) && (pathname === undefined || pathname === `/api/bri${path}`);
}

// Shared secret proving to the hosted API that the request comes from this web
// server. Server-only (never NEXT_PUBLIC_); the API refuses everything except
// /live and /ready without it.
/** @returns {Record<string, string>} */
export function edgeHeaders(env = process.env) {
  const token = env.BRI_API_EDGE_TOKEN;
  if (!token) return {};
  if (typeof token !== 'string' || !/^[A-Za-z0-9_-]{32,256}$/.test(token)) throw new Error('BRI_API_EDGE_TOKEN is malformed');
  return { 'x-bri-edge-token': token };
}

function backendOrigin(env, mode) {
  const fallback = mode === 'synthetic' ? 'http://127.0.0.1:8000' : '';
  const origin = env.BRI_API_ORIGIN || fallback;
  let base;
  try {
    base = new URL(origin);
  } catch {
    throw new Error(mode === 'synthetic' ? 'Backend origin must be loopback HTTP' : 'Backend origin must be a fixed HTTPS origin');
  }
  const hasExtraParts = base.username || base.password || base.pathname !== '/' || base.search || base.hash;
  if (hasExtraParts || base.hostname.endsWith('.')) {
    throw new Error(mode === 'synthetic' ? 'Backend origin must be loopback HTTP' : 'Backend origin must be a fixed HTTPS origin');
  }
  if (mode === 'synthetic' && (base.protocol !== 'http:' || !['127.0.0.1', 'localhost', '[::1]'].includes(base.hostname))) {
    throw new Error('Backend origin must be loopback HTTP');
  }
  const localDevelopmentHttp = env.NODE_ENV === 'development' && !env.VERCEL
    && base.protocol === 'http:' && ['127.0.0.1', 'localhost', '[::1]'].includes(base.hostname);
  if (mode === 'supabase' && ((base.protocol !== 'https:' && !localDevelopmentHttp) || !base.hostname)) {
    throw new Error('Backend origin must be HTTPS, or loopback HTTP in local development');
  }
  return base;
}

// Fixed server-side target for the dedicated initial-administrator route only.
// Not reachable through the generic browser proxy.
export function customerAdministrationUrl(tenantId, env = process.env) {
  if (resolveUiAuthMode(env) !== 'supabase') throw new BackendRequestError('Not found', 404);
  if (typeof tenantId !== 'string' || !/^tenant-[a-z0-9](?:[a-z0-9-]{1,58}[a-z0-9])$/.test(tenantId)) throw new BackendRequestError('Not found', 404);
  return new URL(`/v1/platform/customers/${tenantId}/initial-administrators`, backendOrigin(env, 'supabase')).toString();
}

// Fixed lifecycle targets for the dedicated route handlers only.
export function customerLifecycleUrl(operation, tenantId, env = process.env) {
  if (resolveUiAuthMode(env) !== 'supabase') throw new BackendRequestError('Not found', 404);
  const tenantOk = typeof tenantId === 'string' && /^tenant-[a-z0-9](?:[a-z0-9-]{1,58}[a-z0-9])$/.test(tenantId);
  const path = operation === 'create' ? '/v1/platform/customers'
    : operation === 'activate' && tenantOk ? `/v1/platform/customers/${tenantId}/activation`
    : operation === 'recover' && tenantOk ? `/v1/platform/customers/${tenantId}/recovery-administrators`
      : operation === 'confirm' ? '/v1/customer-administrator/confirmation' : null;
  if (!path) throw new BackendRequestError('Not found', 404);
  return new URL(path, backendOrigin(env, 'supabase')).toString();
}

// Release 2: fixed onboarding targets (path built by customer-onboarding-client.onboardingPath) and the
// account's own initial-password endpoint. Not reachable through the generic browser proxy.
const ONBOARDING_PATH = /^\/v1\/platform\/customers\/tenant-[a-z0-9](?:[a-z0-9-]{1,58}[a-z0-9])\/administrators(?:\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/(?:onboarding|onboarding\/outcome|temporary-password))?$/;
export function customerOnboardingUrl(path, env = process.env) {
  if (resolveUiAuthMode(env) !== 'supabase') throw new BackendRequestError('Not found', 404);
  if (path !== '/v1/account/initial-password' && !ONBOARDING_PATH.test(String(path))) throw new BackendRequestError('Not found', 404);
  return new URL(path, backendOrigin(env, 'supabase')).toString();
}

/** Fixed backend URL for a Release 4 workspace route already admitted by workspaceRoute (server-only callers). */
export function workspaceApiUrl(path, search = '', env = process.env) {
  if (resolveUiAuthMode(env) !== 'supabase') throw new BackendRequestError('Not found', 404);
  const url = new URL(path, backendOrigin(env, 'supabase'));
  if (url.pathname !== path) throw new BackendRequestError('Not found', 404);
  url.search = search;
  return url.toString();
}

export function resolveUiAuthMode(env = process.env) {
  const mode = env.BRI_UI_AUTH_MODE;
  if (!mode) {
    if (env.NODE_ENV === 'production') {
      throw new Error('BRI_UI_AUTH_MODE must explicitly use Supabase Auth in production');
    }
    return 'synthetic';
  }
  if (!['synthetic', 'supabase'].includes(mode)) {
    throw new Error('UI authentication mode must be synthetic or supabase');
  }
  if (env.NODE_ENV === 'production' && mode !== 'supabase') {
    throw new Error('BRI_UI_AUTH_MODE must explicitly use Supabase Auth in production');
  }
  return mode;
}

function validateBackendTarget(path, searchParams, mode, method, pathname = undefined, env = process.env) {
  try {
    const governed = governedTarget(path, method, searchParams, pathname, env);
    if (governed) return { normalized: path, params: searchParams, directory: false, governed };
  } catch (error) { throw new BackendRequestError(error.message, error.status); }
  const normalized = `/${String(path).replace(/^\/+|\/+$/g, '')}`;
  const directory = normalized === DIRECTORY_LIST || normalized.startsWith(`${DIRECTORY_LIST}/`);
  const userPath = normalized.slice(DIRECTORY_LIST.length + 1);
  const history = directory && userPath.endsWith('/history') && isDirectoryUserId(userPath.slice(0, -'/history'.length));
  const grants = directory && userPath.endsWith('/grants') && isDirectoryUserId(userPath.slice(0, -'/grants'.length));
  // Catch-all params are decoded; the original URL must also match the literal path.
  const isDirectoryRead = directory && mode === 'supabase' && path === normalized
    && (pathname === undefined || pathname === `/api/bri${path}`)
    && (normalized === DIRECTORY_LIST || isDirectoryUserId(userPath) || history || grants);
  const isRead = method === 'GET'
    && (isDirectoryRead || isCanonicalCsvRead(path, pathname) || READ_ROUTES.some((route) => route.test(normalized)));
  const isSessionAction = normalized === '/v1/auth/session' && ['POST', 'DELETE'].includes(method);
  const isRecovery = normalized === '/v1/auth/recovery/invalidate' && method === 'POST';
  if (!isRead && !isSessionAction && !isRecovery) throw new BackendRequestError('Not found', 404);

  if (mode === 'synthetic' && !isRead) throw new BackendRequestError('Not found', 404);
  if (mode === 'supabase' && method !== 'GET' && method !== 'POST' && method !== 'DELETE') {
    throw new BackendRequestError('Not found', 404);
  }

  const params = new URLSearchParams();
  for (const [key, value] of searchParams.entries()) {
    const filter = normalized === DIRECTORY_LIST && Object.hasOwn(DIRECTORY_FILTERS, key) ? DIRECTORY_FILTERS[key] : null;
    const allowed = normalized === DIRECTORY_LIST ? filter !== null || ['q', 'limit', 'offset'].includes(key)
      : history ? ['limit', 'cursor'].includes(key) : normalized === '/v1/knowledge/search' && key === 'q';
    if (!allowed) {
      throw new BackendRequestError('Unsupported query parameter', 400);
    }
    if (params.has(key)) throw new BackendRequestError('Duplicate query parameter', 400);
    if (history && key === 'cursor' && !isHistoryCursor(value)) {
      throw new BackendRequestError('Invalid history pagination parameter', 400);
    }
    if (filter) {
      if (!filter.includes(value)) throw new BackendRequestError('Invalid directory filter', 400);
    } else if (normalized === DIRECTORY_LIST || (history && key === 'limit')) {
      if (key === 'q') {
        if ([...value].length > DIRECTORY_MAX_QUERY || value.includes('\0')) {
          throw new BackendRequestError('Invalid directory query', 400);
        }
      } else {
        const [min, max] = key === 'limit' ? [1, 100] : [0, DIRECTORY_MAX_OFFSET];
        if (!value || /[^0-9]/.test(value) || value.length > String(max).length || Number(value) < min || Number(value) > max) {
          throw new BackendRequestError('Invalid pagination parameter', 400);
        }
      }
    }
    params.append(key, value);
  }
  if (normalized === '/v1/knowledge/search' && !params.has('q')) {
    throw new BackendRequestError('Search query is required', 400);
  }
  if (isSessionAction && params.size) throw new BackendRequestError('Session routes do not accept query parameters', 400);

  return { normalized, params, directory, history, grants };
}

function makeBackendRequest({ normalized, params }, env, mode, accessToken) {
  const base = backendOrigin(env, mode);
  const target = new URL(normalized, base);
  target.search = params.toString();

  if (mode === 'synthetic') {
    const identity = env.BRI_UI_DEV_IDENTITY;
    if (typeof identity !== 'string' || !/^[A-Za-z0-9._-]{1,120}$/.test(identity)) {
      throw new Error('A valid server-side development identity must be configured');
    }
    return { url: target.toString(), headers: new Map([['x-dev-identity', identity]]) };
  }

  if (!normalized.startsWith('/health') && (!accessToken || typeof accessToken !== 'string' || accessToken.length > 16_384 || !/^[A-Za-z0-9._-]+$/.test(accessToken))) {
    throw new BackendRequestError('Authentication required', 401);
  }
  const headers = new Map(Object.entries(edgeHeaders(env)));
  if (accessToken) headers.set('authorization', `Bearer ${accessToken}`);
  return { url: target.toString(), headers };
}

export function buildBackendRequest(path, searchParams, env = process.env, options = {}) {
  const mode = resolveUiAuthMode(env);
  const method = String(options.method || 'GET').toUpperCase();
  return makeBackendRequest(validateBackendTarget(path, searchParams, mode, method, undefined, env), env, mode, options.accessToken);
}

const exactKeys = (value, keys) => Boolean(value && typeof value === 'object' && !Array.isArray(value)
  && Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key)));

async function readAdmissionPayload(response) {
  const reader = response.body?.getReader();
  if (!reader) throw new Error('Missing workspace response');
  const bytes = new Uint8Array(1024);
  let total = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    if (total + value.length > bytes.length) {
      void reader.cancel().catch(() => {});
      throw new Error('Workspace response too large');
    }
    bytes.set(value, total);
    total += value.length;
  }
  return JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes.subarray(0, total)));
}

// Fixed server-render admission check. This path is not browser-proxied.
export async function readWorkspaceAdmission(accessToken, env = process.env, fetchImpl = fetch) {
  try {
    if (resolveUiAuthMode(env) !== 'supabase') return { reason: 'auth-unavailable' };
    const { url, headers } = makeBackendRequest({ normalized: '/v1/me/workspace', params: new URLSearchParams() }, env, 'supabase', accessToken);
    const response = await fetchImpl(url, {
      method: 'GET', headers: Object.fromEntries(headers), cache: 'no-store',
      redirect: 'manual', signal: AbortSignal.timeout(8000),
    });
    if (response.status !== 200) {
      void response.body?.cancel().catch(() => {});
      return { reason: briAuthFailureReason(response) };
    }
    const payload = await readAdmissionPayload(response);
    if (exactKeys(payload, ['workspace']) && payload.workspace === 'customer') return { workspace: 'customer' };
    if (exactKeys(payload, ['workspace', 'noordlicht']) && payload.workspace === 'platform'
        && exactKeys(payload.noordlicht, ['activation', 'eligibility'])
        && ['activated', 'not-activated'].includes(payload.noordlicht.activation)
        && ['meets-floor', 'below-floor', 'unavailable'].includes(payload.noordlicht.eligibility)) {
      return { workspace: 'platform', noordlicht: payload.noordlicht };
    }
  } catch {
    // Keep the bearer and upstream diagnostics out of redirects.
  }
  return { reason: 'auth-unavailable' };
}

// Used only by the server-rendered administration page, not a proxied route.
// Report generic dependency readiness, never upstream bodies or diagnostics.
export async function readBackendReadiness(env = process.env, fetchImpl = fetch) {
  try {
    const mode = resolveUiAuthMode(env);
    if (mode !== 'supabase') return { status: 'unavailable' };
    const base = backendOrigin(env, mode);
    const response = await fetchImpl(new URL('/ready', base).toString(), {
      method: 'GET', cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(3000),
    });
    void response.body?.cancel().catch(() => {});
    return { status: response.status === 200 ? 'ready' : 'unavailable' };
  } catch {
    return { status: 'unavailable' };
  }
}

export function assertNoSpoofedIdentityHeaders(headers) {
  for (const name of ['x-dev-identity', 'x-tenant-id', 'x-bri-tenant-context']) {
    if (headers.has(name)) {
      throw new BackendRequestError('Client identity and tenant headers are not accepted', 400);
    }
  }
}

export function assertSameOriginMutation(requestUrl, originHeader) {
  let requestOrigin;
  try {
    requestOrigin = new URL(requestUrl).origin;
  } catch {
    throw new BackendRequestError('Invalid request origin', 403);
  }
  if (typeof originHeader !== 'string' || originHeader !== requestOrigin) {
    throw new BackendRequestError('Cross-origin request denied', 403);
  }
}

async function assertBodylessSessionRequest(request) {
  const length = request.headers.get('content-length');
  const rejected = () => new BackendRequestError('Session routes do not accept a body', 400);
  if ((length !== null && length !== '0') || request.headers.has('transfer-encoding')) throw rejected();
  // Next can wrap an empty incoming POST/DELETE in a non-null stream. Do
  // not buffer it or accept even one byte before looking up the session.
  const reader = request.body?.getReader();
  if (!reader) return;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) return;
      if (value?.byteLength) {
        void reader.cancel().catch(() => {});
        throw rejected();
      }
    }
  } finally {
    reader.releaseLock();
  }
}

export async function prepareProxyRequest(request, path, env, readSessionToken) {
  const method = request.method.toUpperCase();
  const mode = resolveUiAuthMode(env);
  const { pathname, searchParams, href } = new URL(request.url);
  const target = validateBackendTarget(path, searchParams, mode, method, pathname, env);
  if (target.governed && href.includes('?') && (!searchParams.size || href.split('?')[1] !== searchParams.toString())) {
    throw new BackendRequestError('Unsupported query parameter', 400);
  }
  // URLSearchParams does not expose empty query strings or separators alone.
  if (target.grants && href.split('#', 1)[0].includes('?')) throw new BackendRequestError('Unsupported query parameter', 400);
  let accessToken;
  let governedBody;
  if (target.governed) {
    if (method !== 'GET') assertSameOriginMutation(request.url, request.headers.get('origin'));
    try { governedBody = await prepareGovernedBody(request, target.governed); }
    catch (error) { throw new BackendRequestError(error.message, error.status); }
  }
  if (mode === 'supabase') {
    assertNoSpoofedIdentityHeaders(request.headers);
    if (target.directory && ['authorization', 'x-role', 'x-bri-role'].some((name) => request.headers.has(name))) {
      throw new BackendRequestError('Client authorization headers are not accepted', 400);
    }
    if (!target.governed && (method === 'POST' || method === 'DELETE')) {
      assertSameOriginMutation(request.url, request.headers.get('origin'));
      if (target.normalized === '/v1/auth/session') await assertBodylessSessionRequest(request);
      else if (request.body !== null) throw new BackendRequestError('Session routes do not accept a body', 400);
    }
    accessToken = await readSessionToken(target.directory || Boolean(target.governed));
    if (!accessToken) throw new BackendRequestError('Authentication required', 401);
  }
  const result = makeBackendRequest(target, env, mode, accessToken);
  for (const [name, value] of governedBody?.headers ?? []) result.headers.set(name, value);
  return {...result, accessToken, directory: target.directory, grants: target.grants,
    governed: target.governed, body: governedBody?.body, input: governedBody?.input};
}

export async function readWorkspaceContext(accessToken, env = process.env, fetcher = fetch) {
  try {
    if (!accessToken || resolveUiAuthMode(env) !== 'supabase') return { reason: 'auth-unavailable' };
    const base = backendOrigin(env, 'supabase');
    const response = await fetcher(new URL('/v1/me/workspaces', base).toString(), {
      method: 'GET', headers: { ...edgeHeaders(env), authorization: `Bearer ${accessToken}` },
      cache: 'no-store', redirect: 'manual', signal: AbortSignal.timeout(15000),
    });
    if (!response.ok) {
      void response.body?.cancel().catch(() => {});
      return { reason: briAuthFailureReason(response) };
    }
    const raw = await response.text();
    if (new TextEncoder().encode(raw).byteLength > 65536) return { reason: 'auth-unavailable' };
    return parseWorkspaceContext(JSON.parse(raw));
  } catch { return { reason: 'auth-unavailable' }; }
}

export async function readProxySessionToken(auth, directory) {
  const { data: { session }, error } = await auth.getSession();
  const token = error ? undefined : session?.access_token;
  if (!token || !directory) return token;
  // Verify the exact cookie-derived token being sent; the API authorizes the resource.
  const { data, error: claimsError } = await auth.getClaims(token);
  if (!claimsError && data?.claims?.sub && data.claims.aal === 'aal2') return token;
}

/**
 * Fixed backend URL for the question-answering route (server-only callers).
 * @param {Record<string, string | undefined>} [env]
 * @returns {string}
 */
export function intelligenceAnswersUrl(env = process.env) {
  return new URL('/v1/intelligence/answers', backendOrigin(env, resolveUiAuthMode(env))).toString();
}
