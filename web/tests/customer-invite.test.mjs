import test from 'node:test';
import assert from 'node:assert/strict';
import { completeCustomerInvite } from '../src/lib/customer-invite.mjs';

const origin = 'http://127.0.0.1:3103';
const provider = 'https://bwqdyibvuecgthtatrtv.supabase.co';
const config = { enabled: 'qualified', mode: 'supabase', nodeEnv: 'development', origin, provider, publishableKey: 'sb_publishable_fixture' };
const proof = 'a'.repeat(56);
const password = 'Synthetic-password-fixture-12345';
const uid = 'a1111111-1111-4111-8111-111111111111';
const user = { id: uid, email: 'blackravenstudios@outlook.com', email_confirmed_at: '2026-01-01T00:00:00Z' };
const bearer = Buffer.from('{}').toString('base64url') + '.' + Buffer.from(JSON.stringify({sub: uid, exp: Math.floor(Date.now()/1000)+3600})).toString('base64url') + '.fixture';
function request(body = { token_hash: proof, password, password_confirmation: password }, headers = {}) {
  return new Request(origin + '/auth/invite/complete', {method: 'POST', headers: {origin, 'content-type': 'application/json', ...headers}, body: typeof body === 'string' ? body : JSON.stringify(body)});
}
function providerFixture(overrides = {}) {
  const calls = [];
  const fetchImpl = async (input, init) => {
    const req = new Request(input, init);
    const path = new URL(req.url).pathname;
    const entry = { method: req.method, path, authorization: req.headers.get('authorization'), body: req.method === 'GET' ? null : await req.text() };
    calls.push(entry);
    assert.equal(new URL(req.url).origin, provider);
    assert.equal(req.redirect, 'error');
    assert.equal(req.credentials, 'omit');
    if (overrides.respond) {
      const value = await overrides.respond(entry, calls.length);
      if (value) return value;
    }
    if (path.endsWith('/verify')) {
      assert.deepEqual(JSON.parse(entry.body), {token_hash: proof, type: 'invite', gotrue_meta_security: {}});
      return Response.json({access_token: bearer, token_type: 'bearer', refresh_token: 'fixture-refresh', expires_in: 3600, user: overrides.user ?? user});
    }
    assert.equal(entry.authorization, 'Bearer ' + bearer, 'must use this request\'s verified invite bearer');
    if (path.endsWith('/logout')) {
      assert.equal(new URL(req.url).search, '?scope=local');
      return new Response(null, {status: 204});
    }
    assert.equal(path, '/auth/v1/user');
    if (req.method === 'PUT') assert.equal(JSON.parse(entry.body).password, password);
    return Response.json(overrides.user ?? user);
  };
  return {calls, fetchImpl};
}

test('server-only default-OFF gate precedes configuration/credential lookup, body reads and ALL provider access', async () => {
  for(const enabled of [undefined, '', 'true', 'QUALIFIED', 'qualified ']) {
    const fixture=providerFixture();
    let configurationReads=0;
    const cfg={...config,enabled,get mode(){configurationReads++;return config.mode;},get publishableKey(){configurationReads++;return config.publishableKey;}};
    const req=request();
    const response=await completeCustomerInvite(req,cfg,fixture);
    assert.equal(response.status,503);
    assert.equal(configurationReads,0);
    assert.equal(req.bodyUsed,false);
    assert.equal(fixture.calls.length,0);
  }
  const {POST}=await import('../src/app/auth/invite/complete/route.ts');
  const old=process.env.BRI_CUSTOMER_INVITE_SETUP;
  const oldFetch=globalThis.fetch;
  const fixture=providerFixture();
  try {
    delete process.env.BRI_CUSTOMER_INVITE_SETUP;
    globalThis.fetch=fixture.fetchImpl;
    const req=request();
    assert.equal((await POST(req)).status,503);
    assert.equal(req.bodyUsed,false);
    assert.equal(fixture.calls.length,0);
  } finally {
    globalThis.fetch=oldFetch;
    if(old===undefined)delete process.env.BRI_CUSTOMER_INVITE_SETUP;else process.env.BRI_CUSTOMER_INVITE_SETUP=old;
  }
});

test('hosted configurations reject loopback HTTP before provider access', async () => {
  for (const extra of [{nodeEnv: 'production'}, {vercel: '1'}, {nodeEnv: undefined}]) {
    const fixture = providerFixture();
    const result = await completeCustomerInvite(request(), {...config, ...extra}, fixture);
    assert.equal(result.status, 503);
    assert.equal(fixture.calls.length, 0);
  }
});

test('origin, exact path/method, explicit mode/project/key gates precede ALL provider access', async () => {
  const cases = [
    [request(), {...config, mode: 'development'}],
    [request(), {...config, origin: undefined}],
    [request(), {...config, origin: '*'}],
    [request(), {...config, origin: origin + '/'}],
    [request(), {...config, provider: 'https://other.supabase.co'}],
    [request(), {...config, publishableKey: 'sb_secret_forbidden'}],
    [request(), {...config, publishableKey: ''}],
    [request(undefined, {origin: 'https://evil.invalid'}), config],
    [request(undefined, {origin: 'null'}), config],
    [request(undefined, {authorization: 'Bearer ordinary-session'}), config],
    [request(undefined, {cookie: 'ordinary=session'}), config],
    [new Request(origin + '/auth/invite/complete'), config],
    [new Request(origin + '/auth/invite/complete?token_hash=forbidden', {method:'POST', headers:{origin}}), config],
    [new Request('http://127.0.0.1:3104/auth/invite/complete', {method:'POST', headers:{origin}}), config],
    [new Request(origin + '/auth/invite/%63omplete', {method:'POST', headers:{origin}}), config],
    [request(undefined, {'sec-fetch-site':'cross-site'}), config],
  ];
  for (const [req, cfg] of cases) {
    const fixture = providerFixture();
    const response = await completeCustomerInvite(req, cfg, fixture);
    assert.ok(response.status >= 400);
    assert.equal(fixture.calls.length, 0, 'must reject before SDK/provider access');
  }
});

test('bounded strict JSON, unique decoded proof keys and existing 24-character password policy precede provider', async () => {
  const valid = {token_hash: proof, password, password_confirmation: password};
  const cases = [
    request({...valid, email: user.email}), request({...valid, type: 'recovery'}),
    request({...valid, returnURL: '/workspace'}), request({...valid, access_token: bearer}),
    request({...valid, token_hash: ''}), request({...valid, token_hash: 'x'.repeat(513)}),
    request({...valid, token_hash: proof + ' '}), request({...valid, password: 'a'.repeat(23), password_confirmation: 'a'.repeat(23)}),
    request({...valid, password_confirmation: password + '!'}), request({...valid, password: 123}),
    request({...valid, password: '😀'.repeat(23), password_confirmation:'😀'.repeat(23)}),
    request({...valid, password: '\ud800'.repeat(24), password_confirmation:'\ud800'.repeat(24)}),
    request({...valid, password: 'a'.repeat(1025), password_confirmation:'a'.repeat(1025)}),
    request('null'), request('[]'), request('{bad'),
    request('{"token_hash":"' + proof + '","token_hash":"' + proof + '","password":"' + password + '","password_confirmation":"' + password + '"}'),
    request('{"token_hash":"' + proof + '","token_\\u0068ash":"' + proof + '","password":"' + password + '","password_confirmation":"' + password + '"}'),
    request(JSON.stringify(valid), {'content-type':'text/plain'}),
    request(JSON.stringify(valid), {'content-encoding':'gzip'}),
    request(' '.repeat(8193)), request(JSON.stringify(valid), {'content-length':'8193'}),
    request(JSON.stringify(valid), {'content-length':'bogus'}),
  ];
  for (const req of cases) {
    const fixture = providerFixture();
    const response = await completeCustomerInvite(req, config, fixture);
    assert.ok(response.status >= 400);
    assert.equal(fixture.calls.length, 0, 'malformed input must never consume invitation');
  }
  const fixture = providerFixture();
  const stream = new ReadableStream({start(controller) {controller.enqueue(new TextEncoder().encode(' '.repeat(8193))); controller.close();}});
  const response = await completeCustomerInvite(new Request(origin + '/auth/invite/complete', {method:'POST', headers:{origin,'content-type':'application/json'},body:stream,duplex:'half'}),config,fixture);
  assert.equal(response.status, 400);
  assert.equal(fixture.calls.length,0);
});

test('only two provider-confirmed exact customers can be changed; platform UUID/email and mismatched current subjects never update', async () => {
  for (const email of ['blackravenstudios@outlook.com', 'ray.fluffy@outlook.com']) {
    const fixture = providerFixture({user:{...user,email}});
    assert.equal((await completeCustomerInvite(request(),config,fixture)).status,200);
  }
  for (const bad of [
    {...user,email:'ray@blackravenstudios.nl'},
    {...user,email:'other@example.invalid'},
    {...user,email:'BLACKRAVENSTUDIOS@outlook.com'},
    {...user,id:'0b7ebbdb-dadd-4ede-91df-4cc5243aac80'},
    {...user,id:'not-a-native-uuid'},
    {...user,email_confirmed_at:null},
  ]) {
    const fixture = providerFixture({user:bad});
    const response = await completeCustomerInvite(request(),config,fixture);
    assert.equal(response.status,409);
    assert.equal(fixture.calls.filter(c=>c.method==='PUT').length,0);
    assert.equal(fixture.calls.at(-1).path,'/auth/v1/logout');
  }
  const fixture = providerFixture({respond: entry => entry.method==='GET' ? Response.json({...user,id:'b2222222-2222-4222-8222-222222222222'}) : undefined});
  assert.equal((await completeCustomerInvite(request(),config,fixture)).status,409);
  assert.equal(fixture.calls.filter(c=>c.method==='PUT').length,0);
});

test('post-write target/email drift never becomes an acknowledged completion', async () => {
  for (const stage of [3,4]) {
    const fixture=providerFixture({respond: (_entry,count)=>count===stage?Response.json({...user,email:'other@example.invalid'}):undefined});
    const response=await completeCustomerInvite(request(),config,fixture);
    assert.equal(response.status,409);
    assert.equal(fixture.calls.filter(c=>c.method==='PUT').length,1);
    assert.equal(fixture.calls.at(-1).path,'/auth/v1/logout');
  }
});

test('all provider/network/post-verification failures are ambiguous, never replay a write or expose details', async () => {
  for (const stage of [1,2,3,4,5]) {
    for (const kind of ['network','http','invalid-json']) {
      const messages = [];
      const originalError = console.error;
      console.error = (...parts) => messages.push(parts.join(' '));
      try {
        const fixture = providerFixture({respond: (_entry,count) => {
          if (count !== stage) return;
          if (kind==='network') throw new Error('PRIVATE-SENTINEL-' + password);
          if (kind==='http') return Response.json({msg:'PRIVATE-SENTINEL-'+password}, {status:503});
          return new Response('PRIVATE-SENTINEL-'+password, {status:200,headers:{'content-type':'application/json'}});
        }});
        const response = await completeCustomerInvite(request(),config,fixture);
        assert.equal(response.status,409, 'must not claim completion at failed stage '+stage);
        assert.deepEqual(await response.json(),{outcome:'unconfirmed'});
        assert.ok(fixture.calls.filter(c=>c.method==='PUT').length<=1);
        assert.equal(fixture.calls.filter(c=>c.path.endsWith('/verify')).length,1);
        assert.equal(messages.length,0,'SDK must not log raw transport/provider failures');
      } finally {console.error=originalError;}
    }
  }
});

test('lost acknowledgement after fixture password commit stays ambiguous and never resubmits; SDK-ignored logout denials are not success', async () => {
  let committed=false;
  const fixture=providerFixture({respond: entry=> {
    if(entry.method==='PUT') {committed=true;throw new Error('fixture lost acknowledgement after commit');}
  }});
  assert.equal((await completeCustomerInvite(request(),config,fixture)).status,409);
  assert.equal(committed,true);
  assert.equal(fixture.calls.filter(c=>c.method==='PUT').length,1);
  for(const status of [401,403,404]) {
    const denied=providerFixture({respond:entry=>entry.path.endsWith('/logout')?Response.json({msg:'denied'},{status}):undefined});
    assert.equal((await completeCustomerInvite(request(),config,denied)).status,409);
  }
});

test('expired invite cannot silently refresh to another bearer before password update', async () => {
  const fixture=providerFixture({respond: entry=>entry.path.endsWith('/verify')?Response.json({access_token:bearer,refresh_token:'fixture-refresh',token_type:'bearer',expires_in:3600,expires_at:Math.floor(Date.now()/1000)-30,user}):undefined});
  const response=await completeCustomerInvite(request(),config,fixture);
  assert.equal(response.status,409);
  assert.equal(fixture.calls.filter(c=>c.method==='PUT').length,0);
  assert.equal(fixture.calls.filter(c=>c.path.endsWith('/token')).length,0);
});

test('real Next route export runs same real SDK ceremony with server-owned configuration only', async () => {
  const {POST} = await import('../src/app/auth/invite/complete/route.ts');
  const keys = ['NODE_ENV','VERCEL','BRI_CUSTOMER_INVITE_SETUP','BRI_UI_AUTH_MODE','BRI_WEB_ORIGIN','NEXT_PUBLIC_SUPABASE_URL','NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY'];
  const old = Object.fromEntries(keys.map(key=>[key,process.env[key]]));
  const oldFetch = globalThis.fetch;
  const fixture = providerFixture();
  try {
    process.env.NODE_ENV = config.nodeEnv;
    delete process.env.VERCEL;
    process.env.BRI_CUSTOMER_INVITE_SETUP = config.enabled;
    process.env.BRI_UI_AUTH_MODE = config.mode;
    process.env.BRI_WEB_ORIGIN = config.origin;
    process.env.NEXT_PUBLIC_SUPABASE_URL = config.provider;
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY = config.publishableKey;
    globalThis.fetch = fixture.fetchImpl;
    assert.equal((await POST(request())).status,200);
    assert.equal(fixture.calls.filter(c=>c.method==='PUT').length,1);
    delete process.env.BRI_WEB_ORIGIN;
    assert.equal((await POST(request())).status,503);
    assert.equal(fixture.calls.filter(c=>c.method==='PUT').length,1);
  } finally {
    globalThis.fetch=oldFetch;
    for (const key of keys) {if (old[key]===undefined) delete process.env[key]; else process.env[key]=old[key];}
  }
});

test('real SDK verifies invite, confirms exact subject, updates same session, reads back and signs out locally without cookies', async () => {
  const fixture = providerFixture();
  const response = await completeCustomerInvite(request(), config, fixture);
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), {outcome: 'provider-acknowledged'});
  assert.deepEqual(fixture.calls.map(c => c.method + ' ' + c.path), ['POST /auth/v1/verify', 'GET /auth/v1/user', 'PUT /auth/v1/user', 'GET /auth/v1/user', 'POST /auth/v1/logout']);
  assert.equal(response.headers.get('set-cookie'), null);
  assert.equal(response.headers.get('cache-control'), 'no-store, max-age=0');
});
