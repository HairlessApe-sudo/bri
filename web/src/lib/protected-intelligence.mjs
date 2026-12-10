// Public, versioned analytical configurations. No credentials, model or report service.
const dimension = (id, label, literals, check) => ({id, label, literals, check});
const decisionDimensions = [dimension('cost','Cost',['cost','costs','budget','price'],'Verify comparable cost figures, units and time periods with the decision owner.'),dimension('options','Options',['option','options','alternative','alternatives'],'Have the decision owner identify feasible options; mentions do not establish feasibility.'),dimension('risk','Risk',['risk','risks','security','failure'],'Ask the accountable owner to assess likelihood, impact and mitigations.'),dimension('dependencies','Dependencies',['depend','depends','dependency','dependencies','vendor'],'Confirm dependency ownership and constraints with source owners.')];
const portfolioDimensions = [decisionDimensions[0],dimension('health','Technical health',['maintenance','support','obsolete','upgrade'],'Validate lifecycle dates and technical-health measures.'),decisionDimensions[2],decisionDimensions[3]];
const strategyDimensions = [dimension('horizon','Planning horizon',['year','years','quarter','horizon'],'Agree the planning horizon and verify dates.'),dimension('drivers','Drivers',['demand','growth','regulation','change'],'Validate whether mentioned drivers matter to this planning question.'),decisionDimensions[3],dimension('signposts','Signposts',['metric','indicator','milestone','target'],'Define measurable signposts and an accountable review cadence.')];
const governance = ['Human decision owner must review original evidence.', 'No automated recommendation or approval.', 'Revalidate captured records before export.'];
export const profiles = [
 {id:'decision-support',version:'1.1.0',name:'Decision Support',dimensions:decisionDimensions,framework:'Evidence / options / uncertainty / accountable decision',scope:'One exact server-returned node; no hierarchy inference',question:'Which decision needs evidence, and which options must be compared?',evidence:['Approved search citations','Exact record and captured source versions'],reportStructure:['Decision context','Cited evidence','Options to investigate','Uncertainty and next checks'],governance},
 {id:'software-portfolio',version:'1.1.0',name:'Software Portfolio Assessment',dimensions:portfolioDimensions,framework:'Business fit / technical health / cost / risk',scope:'One exact server-returned node; portfolio coverage is not assumed',question:'Which software portfolio question should be assessed?',evidence:['Approved application, cost and lifecycle evidence','Exact record and captured source versions'],reportStructure:['Portfolio question','Cited evidence','Assessment dimensions','Missing inventory and metrics'],governance},
 {id:'strategic-planning',version:'1.1.0',name:'Strategic Long-Term Planning',dimensions:strategyDimensions,framework:'Horizon / drivers / scenarios / signposts',scope:'One exact server-returned node; scenarios require human development',question:'Which long-term planning question and horizon need evidence?',evidence:['Approved strategy and dependency evidence','Exact record and captured source versions'],reportStructure:['Planning question','Cited evidence','Scenario dimensions','Assumptions and next checks'],governance},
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
 const observations=evidence.map((item,index)=>({number:index+1,citation:`E${index+1}`,recordId:item.record_id,excerpt:item.excerpt}));
 const dimensions=profile.dimensions.map(config=>({...config,method:'Literal mentions only; not semantic conclusions.',matches:observations.flatMap(observation=>config.literals.filter(literal=>observation.excerpt.toLowerCase().split(/[^a-z0-9]+/).includes(literal)).map(literal=>({citation:observation.citation,literal})))}));
 const context={question:question.trim(),scopeId,profileId:profile.id,profileVersion:profile.version};
 const coverage={boundary:'Coverage describes captured excerpts only, not knowledge completeness or absence.',gaps:dimensions.filter(item=>!item.matches.length).map(item=>`${item.label}: no configured literal mentions in captured excerpts.`)};
 const checklist=['Assign a human decision owner and verify each original source in context.',...dimensions.map(item=>item.check),'Record assumptions, unresolved questions and the human decision rationale separately.'];
 const sections=[{title:profile.reportStructure[0],items:[`Question: ${context.question}`,`Exact scope: ${scopeId}`,`Profile: ${profile.id} v${profile.version}`]},{title:'Numbered cited observations',items:observations.length?observations.map(item=>`[${item.citation}] ${item.excerpt}`):['No verified matching excerpts captured; no observations inferred.']},{title:'Literal mentions by evidence dimension',items:dimensions.map(item=>`${item.label}: ${item.matches.length?item.matches.map(match=>`[${match.citation}] literal “${match.literal}”`).join('; '):'no configured literal mentions in captured excerpts'}. Not a semantic conclusion.`)},{title:'Visible coverage and context gaps',items:[coverage.boundary,...coverage.gaps]},{title:'Human judgment checklist',items:checklist}];
 return {schemaVersion:'1.1',context,observations,dimensions,coverage,checklist,method:'Deterministic evidence brief — not AI analysis',profile:JSON.parse(JSON.stringify(profile)),question:question.trim(),scopeId,evidence,sections,limitations:['Limited to matching citations returned by the existing authorized search; not a complete inventory.','Exact scope is a client-side evidence selection, not server-side search scope enforcement.','Separate authorized reads are not a consistent snapshot; captured versions are rechecked before export.','No recommendation, scoring, completeness claim or prediction is inferred from excerpts.']};
}
// Escape untrusted source text as text, never raw HTML/Markdown commands.
const markdownText = value => String(value).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/([\\`*_{}\[\]()#+.!|~-])/g,'\\$1');
export function formatBriefMarkdown(brief) {
 const lines=[`# ${markdownText(brief.profile.name)}`, '',markdownText(brief.method),'',`Profile: ${markdownText(brief.profile.id)} v${markdownText(brief.profile.version)}`,`Framework: ${markdownText(brief.profile.framework)}`,'','## Summary of captured evidence','',markdownText(briefSummary(brief).headline),'','_Deterministic count of verified citations; no interpretation, scoring or recommendation._'];
 for(const section of brief.sections){
  lines.push('',`## ${markdownText(section.title)}`,'');
  for(const item of section.items)lines.push(`${section.title==='Human judgment checklist'?'- [ ]':'-'} ${markdownText(item).replace(/\r?\n/g,'\n  ')}`);
 }
 lines.push('','## Captured citation provenance','');
 brief.evidence.forEach((item,index)=>{
  lines.push(`### E${index+1}: ${markdownText(item.title)}`,'',...item.excerpt.split(/\r?\n/).map(line=>`> ${markdownText(line)}`),'');
  for(const key of fields.filter(key=>key!=='content'&&key!=='title'))lines.push(`- ${key}: ${markdownText(item[key])}`);
  lines.push(`- [Protected record](${item.recordLink})`,`- [Source provenance](${item.sourceLink})`);
 });
 lines.push('','## Limitations','',...brief.limitations.map(item=>`- ${markdownText(item)}`),'','## Governance','',...brief.profile.governance.map(item=>`- ${markdownText(item)}`));
 return `${lines.join('\n')}\n`;
}
// Independent protected reads run concurrently; every check is unchanged.
// Each request is still authorized by the API on its own.
export async function loadBrief({profileId,question,scopeId,read}) {
 const [structure,listed,search]=await Promise.all([read('/organizations/structure'),read('/knowledge'),read(`/knowledge/search?q=${encodeURIComponent(question.trim())}`)]);
 exactScope(structure,scopeId);
 if(!Array.isArray(listed)) throw new Error('Invalid evidence list response.');
 // The governed CSV list is a capped first-row preview, not full evidence.
 // Resolve each search candidate independently through its protected detail.
 if(!Array.isArray(search?.citations) || search.citations.length>5) throw new Error('Invalid or unbounded evidence response.');
 const ids=[];
 for(const citation of search.citations) {
  if(typeof citation?.record_id!=='string' || !citation.record_id) throw new Error('Invalid evidence identifier.');
  if(!ids.includes(citation.record_id)) ids.push(citation.record_id);
 }
 const details=await Promise.all(ids.map(id=>read(`/knowledge/${encodeURIComponent(id)}`)));
 const records=[];
 details.forEach((record,index)=>{
  const id=ids[index];
  if(record?.record_id!==id) throw new Error('Evidence identifier changed during follow-through.');
  const preview=listed.find(item=>item.record_id===id);
  if(preview && (preview.scope_id!==record.scope_id || preview.validation_state!==record.validation_state)) throw new Error('Evidence scope or approval changed during follow-through.');
  validRecord(record,record.scope_id);
  if(record.scope_id===scopeId) records.push(record);
 });
 const brief=createBrief({profileId,question,scopeId,structure,records,citations:search.citations});
 brief.searchStatus=typeof search.status==='string'?search.status:'unknown';
 await followThrough(brief,read);
 return brief;
}
async function followThrough(brief,read) {
 const reread=await Promise.all(brief.evidence.map(captured=>read(`/knowledge/${encodeURIComponent(captured.record_id)}`)));
 brief.evidence.forEach((captured,index)=>sameRecord(captured,reread[index],brief.scopeId));
 exactScope(await read('/organizations/structure'),brief.scopeId);
}
export async function revalidateBrief(brief,read) {
 exactScope(await read('/organizations/structure'),brief.scopeId);
 await followThrough(brief,read);
 return brief;
}

// Deterministic summary of what was captured. It counts and lists; it does not
// interpret, score, recommend or claim completeness.
export function briefSummary(brief) {
 const covered=brief.dimensions.filter(item=>item.matches.length).map(item=>item.label);
 const gaps=brief.dimensions.filter(item=>!item.matches.length).map(item=>item.label);
 const n=brief.evidence.length;
 const sources=new Set(brief.evidence.map(item=>`${item.source_id}@${item.source_version}`)).size;
 const headline=n
  ? `${n} cited passage${n===1?'':'s'} from ${sources} approved source version${sources===1?'':'s'} in the selected scope. Evidence mentions ${covered.length?covered.join(', ').toLowerCase():'none of the profile dimensions'}${gaps.length?`; no captured mention of ${gaps.join(', ').toLowerCase()}`:''}.`
  : 'No approved, authorized passage in the selected scope matched this question. This is an information gap, not evidence that nothing relevant exists.';
 return {headline,citations:n,sources,covered,gaps};
}
