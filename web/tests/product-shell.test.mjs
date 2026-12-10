import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
const read = p => readFileSync(new URL('../src/' + p, import.meta.url), 'utf8');
test('public preview is explicit, data-free and independent of authenticated shell', () => {
  assert.ok(existsSync(new URL('../src/app/preview/page.tsx', import.meta.url)), 'public preview route exists');
  const preview = read('components/product-preview.tsx');
  assert.match(preview, /Interactive fictional demonstration/);
  assert.match(preview, /No account is signed in/);
  assert.doesNotMatch(preview, /fetch\(|useRemote|supabase|authMode|\/api\//);
  assert.match(read('app/preview/[section]/page.tsx'), /notFound/);
});
test('persistent product navigation includes all six destinations and login preview entry', () => {
  const nav = read('components/workspace-navigation.tsx');
  for (const label of ['Dashboard', 'Organisation', 'Knowledge Base', 'Decision Support', 'Administration', 'Account']) assert.ok(nav.includes(label), label);
  assert.match(nav, /aria-current/);
  assert.match(read('app/login/page.tsx'), /href="\/preview"/);
  for (const route of ['intelligence', 'administration']) assert.ok(existsSync(new URL(`../src/app/(authenticated)/(workspace)/(customer)/${route}/page.tsx`, import.meta.url)), route);
  assert.ok(existsSync(new URL('../src/app/(authenticated)/(identity)/account/page.tsx', import.meta.url)), 'account');
});
