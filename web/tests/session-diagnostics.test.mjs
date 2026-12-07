import test from 'node:test';
import assert from 'node:assert/strict';
import { sessionDiagnostic } from '../src/lib/session-diagnostics.mjs';

test('session diagnostics retain only bounded classifications, never request secrets', () => {
  const value = sessionDiagnostic({ trace:'00000000-0000-4000-8000-000000000001',stage:'guard',status:403,reason:'cross-origin',originMatches:false,canonical:true,backendPinned:true,authorization:'SECRET',body:'SECRET',token:'SECRET' });
  assert.equal(value.stage,'guard');
  assert.equal(value.reason,'cross-origin');
  assert.equal(value.status,403);
  assert.equal(JSON.stringify(value).includes('SECRET'),false);
  const bad=sessionDiagnostic({trace:'SECRET',stage:'SECRET',status:'SECRET',reason:'SECRET',backendRequestId:'SECRET'});
  assert.equal(JSON.stringify(bad).includes('SECRET'),false);
});
