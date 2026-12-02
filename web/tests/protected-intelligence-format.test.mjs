import test from 'node:test';
import assert from 'node:assert/strict';
import {createBrief,profiles,formatBriefMarkdown} from '../src/lib/protected-intelligence.mjs';
const record={record_id:'fixture-approved',title:'Fixture policy',scope_id:'team',validation_state:'approved',source_id:'source',source_version_id:'version',source_version:'v1',extraction_id:'extraction',content_sha256:'a'.repeat(64),source_location:'fixture://row1',content:'Review costs quarterly. Alternative options depend on vendor support.'};
function brief(profileId=profiles[0].id,excerpt=record.content){return createBrief({profileId,question:'What evidence supports a decision?',scopeId:'team',structure:{nodes:[{node_id:'team'}]},records:[record],citations:excerpt?[{...record,excerpt}]:[]});}
test('literal configured dimensions cite only captured excerpts and identify visible gaps',()=>{
 for(const profile of profiles){
  const result=brief(profile.id);
  assert.ok(profile.dimensions.length);
  assert.deepEqual(result.observations,[{number:1,citation:'E1',recordId:record.record_id,excerpt:record.content}]);
  assert.equal(result.context.question,result.question);
  for(const dimension of result.dimensions){
   assert.equal(dimension.method,'Literal mentions only; not semantic conclusions.');
   for(const match of dimension.matches){assert.equal(match.citation,'E1');assert.ok(record.content.toLowerCase().includes(match.literal));}
  }
  assert.ok(result.checklist.length);
  assert.ok(result.sections.every(section=>section.items.length));
 }
 const empty=brief(profiles[0].id,'');
 assert.equal(empty.observations.length,0);
 assert.ok(empty.coverage.gaps.every(gap=>gap.includes('captured excerpts')));
 assert.match(empty.coverage.boundary,/not.*completeness/i);
});
test('dimension matching uses whole literal tokens in captured excerpt, not uncited record text',()=>{
 const result=brief(profiles[0].id,'Review costs quarterly.');
 assert.ok(result.dimensions.find(item=>item.id==='cost').matches.some(item=>item.literal==='costs'));
 assert.equal(result.dimensions.find(item=>item.id==='options').matches.length,0);
 const hostile={...result,sections:[{title:'Source text',items:['<script>alert(1)</script> [click](javascript:bad)']}],evidence:[]};
 const text=formatBriefMarkdown(hostile);
 assert.ok(!text.includes('<script>'));
 assert.ok(!text.includes('[click](javascript:bad)'));
});
test('Markdown renders actual numbered quotations, literal mentions, context, provenance and human checklist safely',()=>{
 const result=brief();
 const text=formatBriefMarkdown(result);
 for(const expected of ['# Decision Support','E1','Review costs quarterly','fixture-approved','source_version_id','version','Literal mentions','Human judgment checklist','Exact scope','not AI'])assert.ok(text.includes(expected),expected);
 assert.match(text,/\[ \]/);
 assert.equal(text,formatBriefMarkdown(result));
 assert.ok(!text.includes('Recommended option'));
});
