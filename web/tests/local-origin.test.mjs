import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

// Real Next HTTP, deliberately without cookies/tokens/provider calls. A 401
// proves the same-origin/bodyless guard passed and no session was fabricated.
const enabled = process.env.BRI_LOCAL_ORIGIN_SMOKE === '1';
const origin = 'http://localhost:3103';
for (const method of ['POST', 'DELETE']) {
  test(`real canonical local ${method} Session reaches authentication, not cross-origin denial`, { skip: !enabled }, async () => {
    const response = await fetch(`${origin}/api/bri/v1/auth/session`, {
      method, headers: { origin }, redirect: 'manual', signal: AbortSignal.timeout(10000),
    });
    assert.equal(response.status, 401);
    assert.match(response.headers.get('cache-control') ?? '', /no-store/);
    await response.body?.cancel();
  });
}
test('real unrelated-origin Session remains forbidden', { skip: !enabled }, async () => {
  const response = await fetch(`${origin}/api/bri/v1/auth/session`, {
    method: 'POST', headers: { origin: 'https://unrelated.invalid' },
    redirect: 'manual', signal: AbortSignal.timeout(10000),
  });
  assert.equal(response.status, 403);
  await response.body?.cancel();
});
test('supported local launcher pins the browser canonical hostname and port', async () => {
  const pkg = JSON.parse(await readFile(new URL('../package.json', import.meta.url), 'utf8'));
  assert.equal(pkg.scripts.dev, 'next dev --hostname 127.0.0.1 --port 3103');
  assert.equal(pkg.scripts.start, 'next start --hostname 127.0.0.1 --port 3103');
});
