import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { nextCooldownSeconds, captchaSiteKey } from '../src/lib/login-throttle.mjs';

test('cooldown honours provider rate limits and grows after repeated wrong passwords', () => {
  assert.equal(nextCooldownSeconds(1, 'invalid-credentials'), 0);
  assert.equal(nextCooldownSeconds(3, 'invalid-credentials'), 15);
  assert.equal(nextCooldownSeconds(5, 'invalid-credentials'), 60);
  assert.equal(nextCooldownSeconds(20, 'invalid-credentials'), 300);
  assert.equal(nextCooldownSeconds(0, 'rate-limited'), 60);
  assert.equal(nextCooldownSeconds(9, 'auth-unavailable'), 0);
});

test('captcha is off unless a well-formed site key is configured, and the token goes to Supabase', () => {
  assert.equal(captchaSiteKey(undefined), '');
  assert.equal(captchaSiteKey('"><script>'), '');
  assert.equal(captchaSiteKey('0x4AAAAAAAexampleKey'), '0x4AAAAAAAexampleKey');
  const form = readFileSync(new URL('../src/components/auth-forms.tsx', import.meta.url), 'utf8');
  assert.match(form, /options: \{ captchaToken \}/);
  assert.match(form, /setCaptchaReset/);
});
