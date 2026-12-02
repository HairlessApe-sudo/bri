import test from 'node:test';
import assert from 'node:assert/strict';
import {loadBrief, revalidateBrief, formatBriefMarkdown, profiles} from '../src/lib/protected-intelligence.mjs';
const record={record_id:'csv:accepted',scope_id:'unit',validation_state:'approved',source_id:'source',source_version_id:'version',source_version:'v1',extraction_id:'extract',content_sha256:'a'.repeat(64),source_location:'rows 1–3',title:'Governed cost evidence',content:'{"headers":["subject","detail"],"rows":[["first","preview"],["later","cost budget risk"]]}'};
const citation={...record,excerpt:'cost budget risk'};
const structure={nodes:[{node_id:'unit'}]};
function reader(list,changes={}){const calls=[];return {calls,read:async path=>{calls.push(path);if(path==='/organizations/structure')return structure;if(path==='/knowledge')return list;if(path.startsWith('/knowledge/search?'))return {citations:[citation]};return {...record,...changes};}};}
test('later-row governed CSV citations compose from exact authorized detail, not first-row list preview',async()=>{
 for(const profile of profiles){
  const {read,calls}=reader([{...record,content:'first · preview'}]);
  const brief=await loadBrief({profileId:profile.id,question:'cost',scopeId:'unit',read});
  assert.equal(brief.evidence[0].excerpt,'cost budget risk');
  assert.equal(brief.evidence[0].content,record.content);
  assert(calls.includes('/knowledge/csv%3Aaccepted'));
  assert(formatBriefMarkdown(await revalidateBrief(brief,read)).includes('cost budget risk'));
  assert.equal(JSON.parse(JSON.stringify(brief)).evidence[0].record_id,record.record_id);
 }
});
test('a citation omitted by the capped list is resolved through authorized detail without a completeness claim',async()=>{
 const {read}=reader([]);
 const brief=await loadBrief({profileId:profiles[0].id,question:'cost',scopeId:'unit',read});
 assert.equal(brief.evidence[0].record_id,record.record_id);
 assert.match(brief.limitations.join(' '),/not a complete inventory/);
});
test('at most five candidates are resolved and denied exact detail aborts composition',async()=>{
 const input={profileId:profiles[0].id,question:'cost',scopeId:'unit'};
 let details=0;
 const read=async path=>path.endsWith('/structure')?structure:path==='/knowledge'?[]:path.includes('/search?')?{citations:Array(6).fill(citation)}:(details++,record);
 await assert.rejects(loadBrief({...input,read}),/unbounded/);
 assert.equal(details,0);
 const denied=Object.assign(new Error('Denied exact record'),{status:403});
 const normal=reader([]).read;
 await assert.rejects(loadBrief({...input,read:async path=>path==='/knowledge/csv%3Aaccepted'?Promise.reject(denied):normal(path)}),error=>error===denied);
});
test('exact detail cannot substitute record identity, provenance, approval or excerpt',async()=>{
 for(const changes of [{record_id:'other'},{source_version_id:'changed'},{validation_state:'proposed'},{content:'not the cited excerpt'}]){
  const {read}=reader([],changes);
  await assert.rejects(loadBrief({profileId:profiles[0].id,question:'cost',scopeId:'unit',read}),/identifier|changed|approved/);
 }
});
test('fresh follow-through and both export formats retain exact version checks',async()=>{
 const {read}=reader([]);
 const brief=await loadBrief({profileId:profiles[0].id,question:'cost',scopeId:'unit',read});
 await assert.rejects(revalidateBrief(brief,reader([],{source_version_id:'changed'}).read),/changed/);
 assert.match(formatBriefMarkdown(await revalidateBrief(brief,read)),/Captured citation provenance/);
});
