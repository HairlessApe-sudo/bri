import test from 'node:test';
import assert from 'node:assert/strict';
import { readSelection } from '../local-workspace/app/classification/client.mjs';
import { productTransport, uploadClassifiedFile, readSubmissionStatus } from '../src/lib/product-workflows.mjs';
const key = '11111111-1111-4111-8111-111111111111';
const metadata = {version:1, title:'Evidence', description:null, primary_classification_id:'policy',additional_classification_ids:[],effective_date:null,review_date:null,expiry_date:null};
test('existing classification client uses native same-origin transport without a fixture origin', async () => {
 let seen;
 const transport = productTransport(async (url, init) => {seen={url,init};return Response.json([]);});
 assert.deepEqual(await readSelection(transport,'csv_submit','unit-1',new AbortController().signal),[]);
 assert.equal(seen.url,'/api/bri/v1/knowledge-metadata/catalogue/selection/csv_submit/unit-1');
 assert.equal(seen.init.credentials,'same-origin');
 await assert.rejects(transport('https://outside.test/v1'), /Unsupported/);
});
test('CSV submission preserves immutable metadata and idempotency key across an ambiguous replay', async () => {
 const seen=[]; let first=true;
 const transport=async (url,init) => {seen.push({url,init}); if(first){first=false;throw new Error('interrupted');} return Response.json({id:key,state:'ready'},{status:202});};
 const file=new File(['title\nrow'],'evidence.csv',{type:'text/csv'});
 const send=()=>uploadClassifiedFile(transport,'csv',file,'unit-1',key,metadata,new AbortController().signal);
 await assert.rejects(send(),/interrupted/);
 assert.deepEqual(await send(),{id:key,state:'ready'});
 assert.equal(seen.length,2);
 for(const row of seen){assert.equal(row.url,'/api/bri-local/v1/knowledge-metadata/csv/uploads');assert.equal(row.init.headers['idempotency-key'],key);assert.equal(row.init.body,file);}
 assert.equal(seen[0].init.headers['x-bri-metadata'],seen[1].init.headers['x-bri-metadata']);
});
test('submission status uses the accepted exact format endpoint and receipt decoder', async () => {
 const transport=async url => {assert.equal(url,`/api/bri-local/v1/sources/csv/${key}`);return Response.json({id:key,state:'proposed'});};
 assert.deepEqual(await readSubmissionStatus(transport,'csv',key,new AbortController().signal),{id:key,state:'proposed'});
 await assert.rejects(readSubmissionStatus(transport,'csv','changed',new AbortController().signal));
});
