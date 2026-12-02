import test from 'node:test';
import assert from 'node:assert/strict';
import {consumeInviteFragment, createInviteSubmission} from '../src/lib/customer-invite-client.mjs';

const proof = 'b'.repeat(56);
const password = 'Synthetic-invite-initial-password-123';

test('fragment is cleared before proof is returned and no query proof/type/duplicates are accepted', () => {
  for (const suffix of [
    '#token_hash='+proof+'&type=invite',
    '#token_hash='+proof+'&type=recovery',
    '#token_hash='+proof+'&type=invite&type=invite',
    '#token_hash='+proof+'&token_hash='+proof+'&type=invite',
    '#token_hash='+proof+'&type=invite&email=someone',
    '?token_hash='+proof+'#type=invite', '', '#access_token=ordinary-session',
  ]) {
    const changes=[];
    const token = consumeInviteFragment({href:'https://workspace.example/auth/invite'+suffix},{replaceState:(state,title,url)=>changes.push([state,title,url])});
    assert.deepEqual(changes,[[null,'','/auth/invite']]);
    assert.equal(token,suffix==='#token_hash='+proof+'&type=invite'?proof:null);
  }
  assert.equal(consumeInviteFragment({href:'https://workspace.example/auth/invite#token_hash='+proof+'&type=invite'},{replaceState:()=>{throw new Error('not cleared');}}),null);
});

test('client validates locally then submits exactly once without cookies/type/email/redirect/session', async () => {
  const calls=[];
  let release;
  const pending = new Promise(resolve=>{release=resolve;});
  const submitter=createInviteSubmission(proof,async (url,init)=>{calls.push({url,init});await pending;return Response.json({outcome:'provider-acknowledged'});});
  assert.deepEqual(await submitter.submit('short','short'),{outcome:'invalid-password'});
  assert.equal(calls.length,0);
  const first=submitter.submit(password,password);
  const second=await submitter.submit(password,password);
  assert.deepEqual(second,{outcome:'unconfirmed'});
  assert.equal(calls.length,1);
  assert.equal(calls[0].url,'/auth/invite/complete');
  assert.equal(calls[0].init.credentials,'omit');
  assert.equal(calls[0].init.mode,'same-origin');
  assert.equal(calls[0].init.redirect,'error');
  assert.equal(calls[0].init.referrerPolicy,'no-referrer');
  assert.deepEqual(JSON.parse(calls[0].init.body),{token_hash:proof,password,password_confirmation:password});
  release();
  assert.deepEqual(await first,{outcome:'provider-acknowledged'});
  await submitter.submit(password,password);
  assert.equal(calls.length,1);
});

test('ill-formed Unicode is rejected locally rather than normalizing the chosen password during transport', async () => {
  let calls=0;
  const submitter=createInviteSubmission(proof,async()=>{calls++;return Response.json({outcome:'provider-acknowledged'});});
  assert.deepEqual(await submitter.submit('\ud800'.repeat(24),'\ud800'.repeat(24)),{outcome:'invalid-password'});
  assert.equal(calls,0);
  assert.deepEqual(await submitter.submit('😀'.repeat(24),'😀'.repeat(24)),{outcome:'provider-acknowledged'});
  assert.equal(calls,1);
});

test('network errors, rejected/invalid success envelopes stay ambiguous without retries', async () => {
  for (const response of [()=>{throw new Error('private');},()=>Response.json({outcome:'provider-acknowledged'},{status:409}),()=>Response.json({outcome:'provider-acknowledged',token:'forbidden'}),()=>new Response('invalid')]) {
    let calls=0;
    const submitter=createInviteSubmission(proof,()=>{calls++;return response();});
    assert.deepEqual(await submitter.submit(password,password),{outcome:'unconfirmed'});
    assert.deepEqual(await submitter.submit(password,password),{outcome:'unconfirmed'});
    assert.equal(calls,1);
  }
});
