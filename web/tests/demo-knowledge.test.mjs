import test from 'node:test';
import assert from 'node:assert/strict';
import { filterKnowledge, validateSubmission, reviewSubmission, csvMetadataCell } from '../src/lib/demo-knowledge-state.mjs';

test('knowledge filters combine keyword, classification, status and unit', () => {
 const records = [{id:'a',title:'Resident intake',description:'Handover',content:'Coordinator',classification:'Process',status:'Published',nodeId:'team'}, {id:'b',title:'Policy',classification:'Policy',status:'Pending review',nodeId:'other'}];
 assert.deepEqual(filterKnowledge(records,{keyword:'coordinator',classification:'Process',status:'Published',unit:'team'}).map(r=>r.id),['a']);
 assert.deepEqual(filterKnowledge(records,{keyword:'missing'}),[]);
 assert.equal(filterKnowledge(records,{}).length,2);
});

test('metadata intake rejects missing values and unsupported file formats', () => {
 assert.ok(validateSubmission({}).title);
 const valid = {title:'Intake',description:'Source context',nodeId:'team',classification:'Process',source:'intake.csv',location:'Rows 2–5',reviewDate:'2027-01-01',content:'Fictional content'};
 assert.deepEqual(validateSubmission(valid),{});
 assert.ok(validateSubmission({...valid,source:'intake.pdf'}).source);
 assert.ok(validateSubmission({...valid,reviewDate:'not-date'}).reviewDate);
 assert.ok(validateSubmission({...valid,reviewDate:'2027-02-31'}).reviewDate);
});

test('downloaded metadata is quoted and formula-like input is a spreadsheet literal', () => {
 assert.equal(csvMetadataCell('Normal "title"'), '"Normal ""title"""');
 for(const value of ['=1+1','+1','-1','@SUM(A1)','  =1','\t=1']) assert.ok(csvMetadataCell(value).startsWith('"\''));
});

test('review requires independent fictional actor and never publishes', () => {
 const record = {author:'Demo contributor',status:'Pending review',history:[]};
 assert.throws(()=>reviewSubmission(record,'Demo contributor','validate','Checked'),/independent/i);
 assert.throws(()=>reviewSubmission(record,'Demo reviewer','publish','Checked'),/decision/i);
 assert.throws(()=>reviewSubmission(record,'Demo reviewer','validate',''),/note/i);
 assert.equal(reviewSubmission(record,'Demo reviewer','validate','Checked source').status,'Validated');
 assert.equal(reviewSubmission(record,'Demo reviewer','return','Clarify owner').status,'Changes requested');
 assert.equal(record.status,'Pending review');
 assert.throws(()=>reviewSubmission({...record,status:'Published'},'Demo reviewer','validate','Checked'),/pending/i);
});
