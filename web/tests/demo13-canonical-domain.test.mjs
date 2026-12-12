import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

test('DEMO-13: only the default vercel.app production alias redirects to the canonical domain', () => {
  const config = readFileSync(new URL('../next.config.ts', import.meta.url), 'utf8');
  assert.match(config, /has: \[\{ type: 'host', value: 'bri-weld\\\\\.vercel\\\\\.app' \}\]/);
  assert.match(config, /destination: 'https:\/\/bri\.brstudios\.nl\/:path\*', permanent: true/);
  assert.equal((config.match(/type: 'host'/g) ?? []).length, 1);
});
