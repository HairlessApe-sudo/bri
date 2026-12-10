import test from 'node:test';
import assert from 'node:assert/strict';
import {existsSync, readFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
import ts from 'typescript';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
// Render the shipped components at explicit failed-read states. These seams
// exercise recovery controls, not browser/native/auth acceptance.
let states=[];
globalThis.demo05State=()=>[states.shift(),()=>{}];
const linkHrefs=[];
globalThis.demo05Create=(type,props,...children)=>{if(type==='a')linkHrefs.push(props.href);return createElement(type,props,...children);};
const structure={nodes:[{node_id:'unit',display_name:'Exact unit'}],relationships:[]};
let baseDenied=false;
globalThis.demo05Remote=path=>({loading:false,error:baseDenied?new Error('Base authorization denied'):path?.includes('/search?')?new Error('Search temporarily unavailable'):null,data:baseDenied?null:path?.endsWith('/structure')?structure:path?.endsWith('/knowledge')?[]:null});
registerHooks({resolve(s,c,n){
 if(s==='next/link')return {url:'data:text/javascript,export default p=>globalThis.demo05Create("a",p)',shortCircuit:true};
 if(s.startsWith('@/'))return n(new URL(`../src/${s.slice(2)}${s.endsWith('.mjs')?'':s==='@/lib/api'?'.ts':'.tsx'}`,import.meta.url).href,c);
 if(s.startsWith('.')&&c.parentURL)for(const suffix of ['.tsx','.ts']){const u=new URL(s+suffix,c.parentURL);if(existsSync(u))return n(u.href,c);}
 return n(s,c);
},load(u,c,n){
 if(u.endsWith('/data-state.tsx'))return {format:'module',source:`import React from 'react'; export const useRemote=globalThis.demo05Remote; export const PageHeading=p=>React.createElement('h1',null,p.title); export const StateMessage=p=>p.loading?'Loading':p.error?React.createElement('p',{role:'alert'},p.error.message):p.children;`,shortCircuit:true};
 if(!u.endsWith('.tsx')&&!u.endsWith('.ts'))return n(u,c);
 let source=readFileSync(new URL(u),'utf8');
 if(u.endsWith('/protected-knowledge-workspace.tsx')||u.endsWith('/protected-intelligence-workspace.tsx'))source=source.replace(/\buseState(?=\s*[<(])/g,'globalThis.demo05State');
 return {format:'module',source:ts.transpileModule(source,{compilerOptions:{jsx:ts.JsxEmit.ReactJSX,module:ts.ModuleKind.ESNext}}).outputText,shortCircuit:true};
}});
const {ProtectedKnowledgeWorkspace}=await import('../src/components/protected-knowledge-workspace.tsx');
test('failed legacy search leaves an explicit search retry enabled when base reads remain authorized',()=>{
 states=['retry question','failed question','',0];
 const html=renderToStaticMarkup(createElement(ProtectedKnowledgeWorkspace,{apiBase:'/api/bri/v1'}));
 assert.match(html,/Search temporarily unavailable/);
 assert.match(html,/<button type="submit">Search/);
});
const {ProtectedIntelligenceWorkspace}=await import('../src/components/protected-intelligence-workspace.tsx');
test('failed brief does not remove question and exact-scope controls needed for correction',()=>{
 states=['decision-support','correctable question','unit',0,null,false,new Error('Evidence changed during follow-through')];
 const html=renderToStaticMarkup(createElement(ProtectedIntelligenceWorkspace));
 assert.match(html,/<h1>Decision Support<\/h1>/);
 assert.match(html,/Evidence changed during follow-through/);
 assert.match(html,/id="intelligence-question"/);
 assert.match(html,/>correctable question<\/textarea>/);
 assert.match(html,/<button type="submit"[^>]*>Compose evidence brief/);
});
test('decision evidence uses framework navigation to retain the application shell',async()=>{
 const {createBrief}=await import('../src/lib/protected-intelligence.mjs');
 const record={record_id:'fixture-record',scope_id:'unit',validation_state:'approved',source_id:'fixture-source',source_version_id:'fixture-version',source_version:'v1',extraction_id:'fixture-extraction',content_sha256:'a'.repeat(64),source_location:'line 1',content:'risk',title:'Fixture evidence'};
 const brief=createBrief({profileId:'decision-support',question:'risk',scopeId:'unit',structure,records:[record],citations:[{...record,excerpt:'risk'}]});
 states=['decision-support','risk','unit',0,brief,false,null];linkHrefs.length=0;
 const html=renderToStaticMarkup(createElement(ProtectedIntelligenceWorkspace));
 assert.match(html,/Fixture evidence/);
 assert.deepEqual(linkHrefs,['/knowledge/fixture-record','/sources/fixture-record']);
 assert.match(html,/Revalidate and export \(JSON\)/);
 assert.match(html,/Revalidate and export report \(Markdown\)/);
});
test('base read denial still disables search and hides intelligence inputs',()=>{
 baseDenied=true;
 try {
  states=['question','','',0];
  const knowledge=renderToStaticMarkup(createElement(ProtectedKnowledgeWorkspace,{apiBase:'/api/bri/v1'}));
  assert.match(knowledge,/<button type="submit" disabled="">Search/);
  states=['decision-support','question','unit',0,null,false,null];
  const intelligence=renderToStaticMarkup(createElement(ProtectedIntelligenceWorkspace));
  assert.match(intelligence,/Base authorization denied/);
  assert.doesNotMatch(intelligence,/id="intelligence-question"/);
 } finally {baseDenied=false;}
});
