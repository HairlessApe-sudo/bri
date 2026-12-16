// Navigation metadata only. Every operation remains independently authorized by BRI.
export const workspaceRegistry = Object.freeze([
  { id:'platform', name:'My Workspace', scope:'operational', implemented:true, requiredPermissions:[], moduleEntitlements:null, licensing:null,
    navigation:[
      {id:'overview',label:'Overview',href:'/workspace',requiredPermissions:[]},
      {id:'organisation',label:'Organisation',href:'/organization',requiredPermissions:['organisation:read']},
      {id:'knowledge',label:'Knowledge Base',href:'/knowledge',requiredPermissions:['knowledge:read']},
      // Release 10 (BRI AI). Not released to customer workspaces; the route stays independently authorized.
      {id:'decision-support',label:'Decision Support',href:'/intelligence',implemented:false,requiredPermissions:['knowledge:read','ai_question:ask']},
      {id:'process-mining',label:'Process Mining',href:null,implemented:false,requiredPermissions:[]},
      {id:'software-requests',label:'Software Requests',href:null,implemented:false,requiredPermissions:[]},
      {id:'strategic-planning',label:'Strategic Planning',href:null,implemented:false,requiredPermissions:[]},
    ]},
  { id:'platform-administration',name:'BRS Platform Administration',scope:'platform',implemented:true,requiredPermissions:[],requiredRole:'platform_superadmin',moduleEntitlements:null,licensing:null,
    navigation:[{id:'overview',label:'Overview',href:'/platform-administration',requiredPermissions:[]},
      {id:'customers',label:'Customers',href:'/platform-administration/customers',requiredPermissions:[]},
      {id:'audit',label:'Audit history',href:'/platform-administration/audit',requiredPermissions:[]}]},
  { id:'client-administration',name:'Client Administration',scope:'customer',implemented:false,requiredPermissions:[],requiredRole:'admin',navigation:[],moduleEntitlements:null,licensing:null},
  { id:'platform-audit',name:'Platform Audit',scope:'explicit-audit',implemented:false,requiredPermissions:[],plannedRole:'Scoped Platform Auditor',navigation:[],moduleEntitlements:null,licensing:null},
  { id:'brs-support',name:'BRS Support',scope:'explicit-time-limited-customer-support',implemented:false,requiredPermissions:[],plannedRole:'BRS Support Engineer',navigation:[],moduleEntitlements:null,licensing:null},
]);
function keys(value,wanted) {
  return value && typeof value==='object' && !Array.isArray(value) && Object.keys(value).sort().join(',')===[...wanted].sort().join(',');
}
export function parseWorkspaceContext(value) {
  if (!value || !['platform','customer'].includes(value.workspace)
      || !keys(value,value.workspace==='platform'?['workspace','noordlicht','authorization']:('organisation' in value?['workspace','organisation','authorization']:['workspace','authorization']))
      || !keys(value.authorization,['platform_administrator','customers'])
      || typeof value.authorization.platform_administrator!=='boolean'
      || value.authorization.platform_administrator!==(value.workspace==='platform')
      || !Array.isArray(value.authorization.customers) || value.authorization.customers.length>16) throw new Error('Invalid workspace context');
  const seen=new Set();
  const customers=value.authorization.customers.map(c=>{
    if (!keys(c,['tenant_id','administrator','permissions']) || typeof c.tenant_id!=='string' || !c.tenant_id || c.tenant_id.length>256
        || /[\x00-\x1f\x7f]/.test(c.tenant_id) || seen.has(c.tenant_id) || typeof c.administrator!=='boolean'
        || !Array.isArray(c.permissions) || c.permissions.length>256 || c.permissions.some(p=>typeof p!=='string' || p.length>128 || !/^[a-z][a-z0-9_]*(?::[a-z][a-z0-9_]*)+$/.test(p))) throw new Error('Invalid customer context');
    seen.add(c.tenant_id);
    return {tenant_id:String(c.tenant_id),administrator:c.administrator===true,permissions:[...new Set(c.permissions)]};
  });
  if (value.workspace==='customer' && customers.length!==1) throw new Error('Customer scope unavailable');
  if (value.workspace==='platform' && (!keys(value.noordlicht,['activation','eligibility']) || !['activated','not-activated'].includes(value.noordlicht.activation) || !['meets-floor','below-floor','unavailable'].includes(value.noordlicht.eligibility))) throw new Error('Invalid platform status');
  // Presentation only: the organisation's own name, read inside its guarded tenant context.
  let organisation=null;
  if ('organisation' in value) {
    const name=value.organisation?.name;
    if (!keys(value.organisation,['name']) || typeof name!=='string' || !name.trim() || name.length>160 || /[\x00-\x1f\x7f]/.test(name)) throw new Error('Invalid organisation');
    organisation={name:name.trim()};
  }
  return {workspace:value.workspace,...(organisation?{organisation}:{}),authorization:{platform_administrator:value.authorization.platform_administrator===true,customers},...(value.workspace==='platform'?{noordlicht:{activation:value.noordlicht.activation,eligibility:value.noordlicht.eligibility}}:{})};
}
export function availableWorkspaces(context) {
  const permissions=new Set(context.authorization.customers.flatMap(c=>c.permissions));
  return workspaceRegistry.filter(w=>w.implemented && (w.scope==='operational' || (w.scope==='platform' && context.authorization.platform_administrator)))
    .map(w=>({...w,navigation:w.navigation.filter(n=>n.implemented!==false && n.href && n.requiredPermissions.every(p=>permissions.has(p)))}));
}
export function workspaceForPath(path,list,previous='platform') {
  if (path==='/account' || path.startsWith('/account/')) return list.some(w=>w.id===previous)?previous:list[0]?.id;
  if (path==='/platform-administration' || path.startsWith('/platform-administration/')) return list.some(w=>w.id==='platform-administration')?'platform-administration':list[0]?.id;
  return list.some(w=>w.id==='platform')?'platform':list[0]?.id;
}
