// Public, versioned analytical configurations. No credentials, model or report service.
const governance = ['Human decision owner must review original evidence.', 'No automated recommendation or approval.', 'Revalidate captured records before export.'];
export const profiles = [
 {id:'decision-support',version:'1.0.0',name:'Decision Support',framework:'Evidence / options / uncertainty / accountable decision',scope:'One exact server-returned node; no hierarchy inference',question:'Which decision needs evidence, and which options must be compared?',evidence:['Approved search citations','Exact record and captured source versions'],reportStructure:['Decision context','Cited evidence','Options to investigate','Uncertainty and next checks'],governance},
 {id:'software-portfolio',version:'1.0.0',name:'Software Portfolio Assessment',framework:'Business fit / technical health / cost / risk',scope:'One exact server-returned node; portfolio coverage is not assumed',question:'Which software portfolio question should be assessed?',evidence:['Approved application, cost and lifecycle evidence','Exact record and captured source versions'],reportStructure:['Portfolio question','Cited evidence','Assessment dimensions','Missing inventory and metrics'],governance},
 {id:'strategic-planning',version:'1.0.0',name:'Strategic Long-Term Planning',framework:'Horizon / drivers / scenarios / signposts',scope:'One exact server-returned node; scenarios require human development',question:'Which long-term planning question and horizon need evidence?',evidence:['Approved strategy and dependency evidence','Exact record and captured source versions'],reportStructure:['Planning question','Cited evidence','Scenario dimensions','Assumptions and next checks'],governance},
];
const fields=['record_id','scope_id','validation_state','source_id','source_version_id','source_version','extraction_id','content_sha256','source_location','content','title'];
function exactScope(structure,id) {
 if(!id || !Array.isArray(structure?.nodes) || !structure.nodes.some(node=>node.node_id===id)) throw new Error('Exact scope is no longer available. Refresh authorized scopes.');
}
function validRecord(record,scope) {
 if(!record || record.scope_id!==scope || record.validation_state!=='approved' || fields.some(key=>typeof record[key]!=='string'||!record[key])) throw new Error('Evidence is not an approved exact-scope record. Refresh and retry.');
}
function sameRecord(before,after,scope) {
 validRecord(after,scope);
 if(fields.some(key=>before[key]!==after[key])) throw new Error('Evidence changed during follow-through. Refresh and compose again.');
}
export function createBrief({profileId,question,scopeId,structure,records,citations}) {
 const profile=profiles.find(item=>item.id===profileId);
 if(!profile || typeof question!=='string' || !question.trim() || question.length>512) throw new Error('Select a profile and enter a question (up to 512 characters).');
 exactScope(structure,scopeId);
 if(!Array.isArray(records)||!Array.isArray(citations)) throw new Error('Invalid evidence response.');
 /** @type {Array<Record<string, string>>} */
 const evidence=[];
 for(const citation of citations) {
  const record=records.find(item=>item.record_id===citation.record_id && item.scope_id===scopeId);
  if(!record || evidence.some(item=>item.record_id===record.record_id)) continue;
  validRecord(record,scopeId);
  if(['source_id','source_version_id','source_version','extraction_id','content_sha256','source_location','title'].some(key=>citation[key]!==record[key]) || typeof citation.excerpt!=='string' || !citation.excerpt || !record.content.includes(citation.excerpt)) throw new Error('Search citation changed or does not match its approved record.');
  evidence.push({...Object.fromEntries(fields.map(key=>[key,record[key]])),excerpt:citation.excerpt,recordLink:`/knowledge/${encodeURIComponent(record.record_id)}`,sourceLink:`/sources/${encodeURIComponent(record.record_id)}`});
 }
 evidence.sort((a,b)=>a.record_id.localeCompare(b.record_id));
 return {schemaVersion:'1.0',method:'Deterministic evidence brief — not AI analysis',profile:JSON.parse(JSON.stringify(profile)),question:question.trim(),scopeId,evidence,sections:profile.reportStructure.map(title=>({title,status:title==='Cited evidence'?'See captured citations':'Human assessment required; no conclusions inferred.'})),limitations:['Limited to matching citations returned by the existing authorized search; not a complete inventory.','Exact scope is a client-side evidence selection, not server-side search scope enforcement.','Separate authorized reads are not a consistent snapshot; captured versions are rechecked before export.','No recommendation, scoring, completeness claim or prediction is inferred from excerpts.']};
}
export async function loadBrief({profileId,question,scopeId,read}) {
 const structure=await read('/organizations/structure');
 exactScope(structure,scopeId);
 const records=await read('/knowledge');
 const search=await read(`/knowledge/search?q=${encodeURIComponent(question.trim())}`);
 const brief=createBrief({profileId,question,scopeId,structure,records,citations:search?.citations});
 for(const captured of brief.evidence) sameRecord(captured,await read(`/knowledge/${encodeURIComponent(captured.record_id)}`),scopeId);
 exactScope(await read('/organizations/structure'),scopeId);
 return brief;
}
export async function revalidateBrief(brief,read) {
 exactScope(await read('/organizations/structure'),brief.scopeId);
 for(const captured of brief.evidence) sameRecord(captured,await read(`/knowledge/${encodeURIComponent(captured.record_id)}`),brief.scopeId);
 exactScope(await read('/organizations/structure'),brief.scopeId);
 return brief;
}
