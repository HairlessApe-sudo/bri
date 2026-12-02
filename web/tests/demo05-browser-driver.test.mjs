import test from 'node:test';
import assert from 'node:assert/strict';
import {validateJourney} from './demo05-product-browser.mjs';
const base={baseUrl:'http://localhost:3199',cdpPort:9222,step:'organization',node:'exact-unit'};
test('isolated driver accepts only loopback fixture targets, never hosted resources',()=>{
 assert.equal(validateJourney(base).baseUrl,'http://localhost:3199');
 for(const baseUrl of ['https://example.com','http://localhost.evil:3199','http://user:pass@localhost:3199','http://localhost:3199/preview','http://localhost:3199?x=1'])assert.throws(()=>validateJourney({...base,baseUrl}));
});
test('fixture mutations require explicit per-run consent and exact identifiers',()=>{
 assert.throws(()=>validateJourney({...base,step:'submission'}),/allowMutation/);
 assert.throws(()=>validateJourney({...base,step:'review',format:'csv',allowMutation:true,job:'repaired-id'}),/job/);
 assert.equal(validateJourney({...base,step:'review',allowMutation:true,format:'csv',job:'11111111-1111-4111-8111-111111111111'}).step,'review');
});
test('driver requires exported evidence expectations rather than treating empty reports as acceptance',()=>{
 assert.throws(()=>validateJourney({...base,step:'intelligence',question:'cost'}),/record/);
 assert.throws(()=>validateJourney({...base,step:'knowledge',record:'r',question:''}),/question/);
});
