// Fixed classifications only; never log request/response payloads, headers or URLs.
const uuid = value => typeof value === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value) ? value : null;
export function sessionDiagnostic(event = {}) {
  return {
    build: 'demo07-session-diag-20261207-1',
    trace: uuid(event.trace),
    stage: ['guard','upstream','transport'].includes(event.stage) ? event.stage : 'unknown',
    status: Number.isInteger(event.status) && event.status >= 100 && event.status <= 599 ? event.status : null,
    reason: ['cross-origin','request-rejected','mfa-required','session-inactive','account-ineligible','no-tenant-access','auth-unavailable','unclassified','timeout'].includes(event.reason) ? event.reason : 'unclassified',
    originMatches: event.originMatches === true,
    canonical: event.canonical === true,
    backendPinned: event.backendPinned === true,
    backendRequestId: uuid(event.backendRequestId),
  };
}
