// Browser-only invitation transport. Never imports the ordinary auth client or
// reads/persists a session, token, password, email, return URL or provider type.
export function consumeInviteFragment(location, history) {
  let address;
  try { address = new URL(location.href); }
  catch { return null; }
  try { history.replaceState(null, '', '/auth/invite'); }
  catch { return null; }
  if (address.pathname !== '/auth/invite' || address.search || address.hash.length > 600) return null;
  const parameters = new URLSearchParams(address.hash.slice(1));
  const keys = [...parameters.keys()];
  if (keys.length !== 2 || parameters.getAll('token_hash').length !== 1
    || parameters.getAll('type').length !== 1 || parameters.get('type') !== 'invite'
    || keys.some(key => !['token_hash', 'type'].includes(key))) return null;
  const proof = parameters.get('token_hash');
  return proof && /^[A-Za-z0-9_-]{32,512}$/.test(proof) ? proof : null;
}

export function createInviteSubmission(tokenHash, fetchImpl = globalThis.fetch) {
  let proof = tokenHash;
  let attempted = false;
  return {
    async submit(password, confirmation) {
      if (attempted) return {outcome: 'unconfirmed'};
      if (typeof password !== 'string' || typeof confirmation !== 'string'
        || [...password].length < 24 || [...password].length > 1024 || /[\uD800-\uDFFF]/u.test(password)
        || password !== confirmation) return {outcome: 'invalid-password'};
      if (!proof || !/^[A-Za-z0-9_-]{32,512}$/.test(proof)) return {outcome: 'unconfirmed'};
      attempted = true; // synchronous fence, before the first await/network call
      const body = JSON.stringify({token_hash: proof, password, password_confirmation: confirmation});
      proof = null;
      try {
        const response = await fetchImpl('/auth/invite/complete', {
          method: 'POST', mode: 'same-origin', credentials: 'omit',
          cache: 'no-store', redirect: 'error', referrerPolicy: 'no-referrer',
          headers: {'content-type': 'application/json'}, body,
          signal: AbortSignal.timeout(90000),
        });
        const receipt = await response.json();
        if (response.status === 200 && receipt && Object.keys(receipt).length === 1
          && receipt.outcome === 'provider-acknowledged') return {outcome: 'provider-acknowledged'};
      } catch { /* No retry: proof consumption/password commit may have happened. */ }
      return {outcome: 'unconfirmed'};
    },
  };
}
