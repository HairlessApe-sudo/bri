import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { MAX_FACTORS_PER_CODE, onboardingContinuation, verifiedTotpFactors, verifyTotpChallenge, verifyTotpCode } from '../src/lib/auth-flow.mjs';

function fakeMfa(factors, accepts, calls = []) {
  return {
    calls,
    async listFactors() { return { data: { totp: factors }, error: null }; },
    async challenge({ factorId }) { calls.push(['challenge', factorId]); return { data: { id: `ch-${factorId}` }, error: null }; },
    async verify({ factorId, code }) {
      calls.push(['verify', factorId, code]);
      return accepts[factorId] === code ? { data: {}, error: null } : { data: null, error: { code: 'mfa_verification_failed', status: 422 } };
    },
  };
}

test('a code from the second registered authenticator is accepted (newest first)', async () => {
  const factors = [
    { id: 'old', status: 'verified', created_at: '2026-12-01T10:00:00Z' },
    { id: 'pending', status: 'unverified', created_at: '2026-12-17T09:00:00Z' },
    { id: 'new', status: 'verified', created_at: '2026-12-10T10:00:00Z' },
  ];
  const mfa = fakeMfa(factors, { old: '123456' });
  assert.equal(await verifyTotpChallenge(mfa, ' 123456 '), null);
  assert.deepEqual(mfa.calls.filter(c => c[0] === 'verify').map(c => c[1]), ['new', 'old']);
  assert.ok(!mfa.calls.some(c => c[1] === 'pending'));
});

test('a single authenticator is checked once; a wrong code is refused with the usual message', async () => {
  const mfa = fakeMfa([{ id: 'only', status: 'verified' }], { only: '111111' });
  await assert.rejects(verifyTotpChallenge(mfa, '222222'), /authenticator|code|verify/i);
  assert.equal(mfa.calls.filter(c => c[0] === 'verify').length, 1);
});

test('no more than the limit of authenticators is tried, and non-code errors stop at once', async () => {
  const many = Array.from({ length: 6 }, (_, i) => ({ id: `f${i}`, status: 'verified', created_at: `2026-12-0${i + 1}T00:00:00Z` }));
  assert.equal(verifiedTotpFactors({ totp: many }).length, MAX_FACTORS_PER_CODE);
  const mfa = fakeMfa(many, {});
  await assert.rejects(verifyTotpCode(mfa, '000000'));
  assert.equal(mfa.calls.filter(c => c[0] === 'verify').length, MAX_FACTORS_PER_CODE);
  const limited = fakeMfa(many, {});
  limited.verify = async ({ factorId }) => { limited.calls.push(['verify', factorId]); return { error: { code: 'over_request_rate_limit', status: 429 } }; };
  await assert.rejects(verifyTotpCode(limited, '000000'), e => e.code === 'over_request_rate_limit');
  assert.equal(limited.calls.filter(c => c[0] === 'verify').length, 1);
});

test('no verified authenticator leads to enrolment; recovery never does', async () => {
  assert.equal(await verifyTotpChallenge(fakeMfa([{ id: 'p', status: 'unverified' }], {}), '123456'), '/auth/mfa/enroll');
  await assert.rejects(verifyTotpChallenge(fakeMfa([], {}), '123456', true), /registered authenticator/);
});

test('the setup continuation only applies to the account that completed setup', () => {
  assert.equal(onboardingContinuation('user-a', 'user-a'), true);
  assert.equal(onboardingContinuation('user-a', 'user-b'), false);
  assert.equal(onboardingContinuation('1', 'user-b'), false); // the old unbound marker
  assert.equal(onboardingContinuation(null, 'user-a'), false);
  assert.equal(onboardingContinuation('user-a', undefined), false);
});

test('every unfinished sign-in page offers a way back; the logo leads to the homepage', () => {
  const read = p => readFileSync(new URL(`../src/${p}`, import.meta.url), 'utf8');
  for (const page of ['app/auth/mfa/challenge/page.tsx', 'app/auth/mfa/enroll/page.tsx', 'app/auth/account-setup/page.tsx',
    'app/auth/administrator-confirmation/page.tsx', 'app/auth/session-unavailable/page.tsx']) assert.match(read(page), /backToSignIn/, page);
  assert.match(read('components/auth-frame.tsx'), /RecoveryUnavailablePage[\s\S]*backToSignIn/);
  assert.match(read('app/auth/invite/page.tsx'), /href="\/login"/);
  assert.match(read('components/auth-frame.tsx'), /className="auth-brand" href="\/"/);
  const back = read('components/back-to-sign-in.tsx');
  assert.match(back, /signOut\(\{ scope: 'local' \}\)/);
  assert.match(back, /removeItem\(ONBOARDING_CONTINUATION_KEY\)/);
  assert.match(back, /location\.assign\('\/login'\)/);
});
