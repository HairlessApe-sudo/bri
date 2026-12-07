import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
import ts from 'typescript';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
globalThis.intelligenceCreateElement=createElement;
registerHooks({resolve(s,c,n){if(s==='next/link')return {url:'data:text/javascript,export default p=>globalThis.intelligenceCreateElement("a",p)',shortCircuit:true};if(s.startsWith('@/'))return n(new URL(`../src/${s.slice(2)}${s.endsWith('.mjs')?'':s==='@/lib/api'?'.ts':'.tsx'}`,import.meta.url).href,c);return n(s,c);},load(u,c,n){if(u.endsWith('/data-state.tsx'))return {format:'module',source:`import React from 'react'; export const useRemote=()=>({data:{nodes:[{node_id:'team',display_name:'Authorized team'}]},loading:false,error:null}); export const PageHeading=p=>React.createElement('h1',null,p.title);export const StateMessage=p=>p.children;`,shortCircuit:true};if(!u.endsWith('.tsx')&&!u.endsWith('/api.ts'))return n(u,c);return {format:'module',source:ts.transpileModule(readFileSync(new URL(u),'utf8'),{compilerOptions:{jsx:ts.JsxEmit.ReactJSX,module:ts.ModuleKind.ESNext}}).outputText,shortCircuit:true};}});
test('protected intelligence offers real profile configuration and exact authorized nodes without invented report',async()=>{
 const {ProtectedIntelligenceWorkspace}=await import('../src/components/protected-intelligence-workspace.tsx');
 const html=renderToStaticMarkup(createElement(ProtectedIntelligenceWorkspace));
 for(const text of ['Decision Support','Software Portfolio Assessment','Strategic Long-Term Planning','Authorized team','Compose evidence brief','not AI'])assert.ok(html.includes(text),text);
 assert.ok(!html.includes('Analysis is not available yet'));
});
