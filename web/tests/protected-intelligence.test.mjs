import test from 'node:test';
import assert from 'node:assert/strict';
import { profiles, createBrief, loadBrief, revalidateBrief } from '../src/lib/protected-intelligence.mjs';
const record = { record_id:'r1', title:'Policy', scope_id:'team', validation_state:'approved', source_id:'s1', source_version_id:'sv1', source_version:'1', extraction_id:'e1', content_sha256:'a'.repeat(64), source_location:'row 2', content:'Review costs quarterly.' };
const structure = {nodes:[{node_id:'team',display_name:'Team'}]};
const citation = {...record, excerpt:record.content};
test('three reusable analytical configurations create deterministic cited briefs without invented recommendations',()=>{
 assert.equal(profiles.length,3);
 for (const profile of profiles) {
  for(const key of ['id','version','framework','scope','question','evidence','reportStructure','governance']) assert.ok(profile[key]);
  const input={profileId:profile.id,question:'What is supported?',scopeId:'team',structure,records:[record],citations:[citation]};
  assert.deepEqual(createBrief(input),createBrief(input));
  assert.equal(createBrief(input).evidence[0].source_version_id,'sv1');
  assert.match(createBrief(input).limitations.join(' '),/not.*snapshot/i);
 }
 assert.throws(()=>createBrief({profileId:profiles[0].id,question:'Q',scopeId:'other',structure,records:[record],citations:[citation]}),/scope/i);
});
test('request flow searches with q only, follows exact records and revalidates versions before export',async()=>{
 const paths=[];
 const read=async path=>{paths.push(path); if(path.endsWith('/structure')) return structure; if(path.endsWith('/knowledge')) return [record]; if(path.includes('/search?')) return {citations:[citation]}; return record;};
 const brief=await loadBrief({profileId:profiles[0].id,question:'cost?',scopeId:'team',read});
 assert.ok(paths.includes('/knowledge/search?q=cost%3F'));
 assert.equal(brief.evidence.length,1);
 await revalidateBrief(brief,read);
 await assert.rejects(revalidateBrief(brief,async path=>path.endsWith('/structure')?structure:path.endsWith('/knowledge')?[record]:{...record,source_version_id:'changed'}),/changed/i);
});
test('denied follow-through and withdrawn exact nodes stop composition and export',async()=>{
 const input={profileId:profiles[0].id,question:'Q',scopeId:'team',structure,records:[record],citations:[citation]};
 const brief=createBrief(input);
 let detailReads=0;
 await assert.rejects(revalidateBrief(brief,async path=>{if(path.endsWith('/structure')) return {nodes:[]};detailReads++;return record;}),/scope/i);
 assert.equal(detailReads,0);
 const denied=Object.assign(new Error('Access denied'),{status:403});
 await assert.rejects(loadBrief({...input,read:async path=>{if(path.endsWith('/structure'))return structure;if(path.endsWith('/knowledge'))return [record];if(path.includes('/search?'))return {citations:[citation]};throw denied;}}),error=>error===denied);
});
test('no citation is fabricated and changed scope, content or approval fail closed',async()=>{
 const input={profileId:profiles[0].id,question:'Q',scopeId:'team',structure,records:[record],citations:[]};
 assert.equal(createBrief(input).evidence.length,0);
 for(const change of [{scope_id:'other'},{validation_state:'pending'},{content:'changed'}]) {
  await assert.rejects(loadBrief({...input,read:async path=>path.endsWith('/structure')?structure:path.endsWith('/knowledge')?[record]:path.includes('/search?')?{citations:[citation]}:{...record,...change}}),/changed|approved|scope/i);
 }
});
