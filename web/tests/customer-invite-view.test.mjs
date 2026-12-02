import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
import ts from 'typescript';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
registerHooks({resolve(specifier, context, next) {
  return next(specifier === '../../../components/customer-invite-setup' ? specifier + '.tsx' : specifier, context);
}, load(url, context, next) {
  if (!url.endsWith('.tsx')) return next(url,context);
  return {format:'module',shortCircuit:true,source:ts.transpileModule(readFileSync(new URL(url),'utf8'),{compilerOptions:{jsx:ts.JsxEmit.ReactJSX,module:ts.ModuleKind.ESNext}}).outputText};
}});

test('invitation SSR does not expose a proof or password form before browser fragment consumption',async()=>{
  const {CustomerInviteSetup}=await import('../src/components/customer-invite-setup.tsx');
  const html=renderToStaticMarkup(createElement(CustomerInviteSetup,{enabled:true}));
  assert.ok(html.includes('Preparing private invitation setup'));
  assert.ok(!html.includes('type="password"'));
  assert.ok(!html.includes('token_hash'));
});

test('GET defaults to a safe unavailable view until the exact server-only qualified flag is present',async()=>{
  const page=await import('../src/app/auth/invite/page.tsx');
  const old=process.env.BRI_CUSTOMER_INVITE_SETUP;
  try {
    for(const flag of [undefined,'true','QUALIFIED','qualified ']) {
      if(flag===undefined)delete process.env.BRI_CUSTOMER_INVITE_SETUP;else process.env.BRI_CUSTOMER_INVITE_SETUP=flag;
      const html=renderToStaticMarkup(createElement(page.default));
      assert.ok(html.includes('Initial invitation setup is unavailable'));
      assert.ok(!html.includes('Preparing private invitation setup'));
      assert.ok(!html.includes('type="password"'));
    }
    process.env.BRI_CUSTOMER_INVITE_SETUP='qualified';
    const html=renderToStaticMarkup(createElement(page.default));
    assert.ok(html.includes('Preparing private invitation setup'));
  } finally {if(old===undefined)delete process.env.BRI_CUSTOMER_INVITE_SETUP;else process.env.BRI_CUSTOMER_INVITE_SETUP=old;}
});

test('invitation page is dynamic, no-referrer, noindex and clearly not ordinary recovery or native access',async()=>{
  const page=await import('../src/app/auth/invite/page.tsx');
  assert.equal(page.dynamic,'force-dynamic');
  assert.equal(page.metadata.referrer,'no-referrer');
  assert.equal(page.metadata.robots.index,false);
  const html=renderToStaticMarkup(createElement(page.default));
  assert.ok(html.includes('Initial customer account setup'));
  assert.ok(html.includes('does not enroll MFA or grant workspace access'));
});
