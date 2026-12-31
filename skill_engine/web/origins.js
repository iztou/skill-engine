'use strict';
const originKinds={managed:uiText('中央库','Central library'),external:uiText('外部来源','External'),project:uiText('项目','Project'),dynamic:uiText('多实现','Variants'),conflict:uiText('冲突','Conflict')};
const originReasons={
 managed:uiText('使用中央库版本','Uses the central library'),preferred:uiText('按来源规则选择优先版本','Selected by source priority'),project:uiText('使用当前项目版本','Uses the current project'),dynamic:uiText('根据任务、Agent 和运行环境选择实现','Chosen by task, agent and runtime'),
 untrusted_path:uiText('部署路径指向未受信任的来源','The deployment points to an untrusted source'),unverified:uiText('暂时无法核实部署路径','Cannot verify the deployment path'),
 invalid_source:uiText('来源路径或技能文件无效','Invalid source path or skill file'),duplicate_name:uiText('存在同名来源，未能确定有效版本','Cannot choose between sources with this name'),unavailable:uiText('来源不可用','Source unavailable')
};
const originReason=o=>o.kind==='dynamic'?originReasons.dynamic:o.builtin&&o.reason==='preferred'?uiText('已核验 ego lite 应用目录','Verified ego lite app directory'):text(originReasons,o.reason);
const deploymentLabels={unknown:uiText('未知','Unknown'),linked:uiText('已链接','Linked'),unobserved:uiText('未检测到部署','No deployment detected'),collision:uiText('路径冲突','Path conflict'),unverified:uiText('待核对','Needs review')};
const originProvider=o=>o.kind==='dynamic'&&o.provider==='按任务分流'?uiText('按任务分流','Task-based routing'):o.provider;
const originName=o=>[text(originKinds,o.kind),originProvider(o)].filter(Boolean).join(' · ')||'—';
const originSummary=o=>[originName(o),o.version].filter(Boolean).join(' · ');
const originLine=o=>o?.kind?'<small class="originLine">'+esc(originSummary(o))+'</small>':'';
const originBadge=({kind},suffix='')=>chip(({external:'blue',conflict:'red',project:'gold'})[kind]||'',text(originKinds,kind)+suffix);
const originFilters={multiple:uiText('多个来源','Multiple sources'),changed:uiText('版本有变更','Version changed')};
const originState={query:'',kind:'',status:'',manage:false,find:'',discover:false,updates:false};
let registry;
const multiple=o=>o.entries.length>1;
const priority=o=>o.kind==='conflict'?0:o.changed?1:multiple(o)?2:3;

async function origins(id,keep){
 if(originState.updates)return updatesView.render(id);
 if(originState.discover)return discoverSources(id,keep);
 const [data,settings]=await Promise.all([api('skills',{agent:state.agent}),api('registry')]);
 if(serial!==id)return;
 registry=settings;
 const manage=originState.manage;
 const heading=title(uiText('技能来源','Skill Sources'),manage?uiText('管理所有自定义登记，包括其他 Agent 和当前项目外的来源。','Manage custom registrations across agents and projects.'):uiText('按 Agent 查看实际采用的版本和部署路径。添加来源只修改本工作区。','See which version and deployment path each agent uses. New sources apply only to this workspace.'),
  clientSelect()+btn('source-add',uiText('添加来源','Add source'),'plus')+btn('discover',uiText('自动发现','Auto-discover'),'target','primary'))+
  '<div class="sourceTabs">'+btn('resolved',uiText('生效结果','Active sources'),'',manage?'':'current')+
  btn('registry',uiText('管理登记 · ','Registrations · ')+settings.entries.length,'',manage?'current':'')+btn('updates',uiText('更新与恢复','Updates & recovery'))+'</div>';
 if(manage){
  page.innerHTML=heading+'<div class="filters"><input id="registrySearch" type="search" placeholder="'+uiText('搜索技能、提供方、路径或 Agent','Skill, provider, path or agent')+'" aria-label="'+uiText('搜索登记','Search registrations')+'" value="'+esc(originState.find)+'">'+
   '<span class="sub">'+uiText('所选 Agent 用于新建登记和批量导入','New registrations and bulk imports use the selected agent')+'</span></div><div id="registrations"></div>'+
   '<p class="muted gap">'+uiText('中央库和内置来源由各自的应用管理。这里的操作不会更改部署链接或 Agent 配置。','The host apps manage the central library and built-in sources. Changes here leave deployment links and agent settings intact.')+'</p>';
  $('#registrySearch').oninput=e=>{originState.find=e.target.value;registryTable()};
  registryTable();
  return
 }
 if(data.items.some(x=>!x.origin)){
  page.innerHTML=title(uiText('技能来源','Skill Sources'),uiText('当前服务尚未提供来源信息，请更新并重启控制台。','This service cannot report sources. Update and restart the console.'));
  return
 }
 library=data;
 const counts=Object.keys(originKinds).map(kind=>originBadge({kind},' '+data.items.filter(x=>x.origin.kind===kind).length)).join('');
 page.innerHTML=heading+
 '<div class="filters">'+counts+chip('gray',uiText('版本有变更 ','Changed ')+data.items.filter(x=>x.origin.changed).length)+'</div>'+
 '<div class="filters"><input id="originSearch" type="search" placeholder="'+uiText('搜索技能、提供方或路径','Skill, provider or path')+'" aria-label="'+uiText('搜索技能来源','Search skill sources')+'" value="'+esc(originState.query)+'">'+
 options('originKind',originKinds,originState.kind,uiText('全部来源类型','All source types'),uiText('来源类型','Source type'))+
 options('originStatus',originFilters,originState.status,uiText('全部情况','All statuses'),uiText('来源情况','Source status'))+'</div><div id="originResults"></div>';
 const filter=(key,value)=>{originState[key]=value;state.index=0;originTable()};
 $('#originSearch').oninput=e=>filter('query',e.target.value);
 $('#originKind').onchange=e=>filter('kind',e.target.value);
 $('#originStatus').onchange=e=>filter('status',e.target.value);
 originTable()
}

function originTable(){
 const q=originState.query.toLowerCase().trim();
 const all=library.items.filter(({name,origin:o})=>{
  if(originState.kind&&originState.kind!==o.kind)return false;
  if(originState.status==='multiple'&&!multiple(o)||originState.status==='changed'&&!o.changed)return false;
  return !q||[name,originProvider(o),o.path,o.version,...o.entries.flatMap(e=>[e.provider,e.path,e.version]),
   ...o.links.flatMap(l=>[l.path,l.target])].join(' ').toLowerCase().includes(q)
 }).sort((a,b)=>priority(a.origin)-priority(b.origin)||a.name.localeCompare(b.name));
 const pages=Math.max(1,Math.ceil(all.length/12));
 state.index=Math.min(state.index,pages-1);
 const rows=all.slice(state.index*12,state.index*12+12).map(({name,id,origin:o})=>
  '<div class="originRow" data-origin="'+esc(name)+'"><div><b class="code">'+esc(name)+'</b><small>'+
  esc(originReason(o))+'</small></div><div class="wrap">'+originBadge(o)+
  (multiple(o)?chip('gray',o.entries.length+uiText(' 个来源',' sources')):'')+'</div><div>'+esc(originProvider(o)||'—')+
  '<small>'+esc(o.version||'—')+(o.changed?uiText(' · 版本有变更',' · version changed'):'')+'</small></div><small>'+
  (o.links.length?sourceCount(o.links.length,' 条部署路径','deployment path'):uiText('未检测到部署路径','No path detected'))+'</small>'+btn('origin',uiText('详情','Details'),'','',id)+'</div>');
 $('#originResults').innerHTML='<section class="panel flush">'+(rows.length?
  '<div class="originRow originHeader"><span>'+uiText('技能 / 判断依据','Skill / selection reason')+'</span><span>'+uiText('生效来源','Active source')+'</span><span>'+uiText('提供方 / 版本','Provider / version')+'</span><span>'+uiText('部署情况','Deployment')+'</span></div>'+rows.join(''):
  empty('origins',uiText('没有符合条件的来源','No matching sources'),uiText('请修改筛选条件。','Try different filters.')))+
  '<div class="pager"><small>'+sourcePage(all.length,state.index,pages)+'</small><div class="row"><button id="prev" '+(!state.index?'disabled':'')+'>'+uiText('上一页','Previous')+'</button><button id="next" '+(state.index+1>=pages?'disabled':'')+'>'+uiText('下一页','Next')+'</button></div></div></section>';
 $('#prev').onclick=()=>{state.index--;originTable()};
 $('#next').onclick=()=>{state.index++;originTable()}
}
function originDetail({name,mode,deployment,origin:o}){
 const entries=o.entries.map(e=>{
  return '<div class="originEntry"><div class="wrap">'+
   (e.selected?chip('',uiText('已选用','Selected')):chip('gray',uiText('候选','Candidate')))+esc(originSummary(e))+
   (e.priority>=0&&!e.variant?chip('gray',uiText('优先级 ','Priority ')+e.priority):'')+
   (Number.isInteger(e.registry_id)&&!e.dynamic&&!e.variant&&o.kind!=='dynamic'?btn('source-edit',uiText('编辑','Edit'),'','plain',e.registry_id):'')+'</div><code>'+esc(e.path)+'</code>'+variantInfo(e.variant)+'</div>'
 }).join('');
 const links=o.links.map(l=>'<div class="originEntry"><code>'+esc(l.path)+'</code><small>'+uiText('指向','Points to')+'</small><code>'+esc(l.target||uiText('目标不可用','Target unavailable'))+'</code></div>').join('');
 modal(name+uiText(' · 技能来源',' · Skill Sources'),'<div class="wrap">'+originBadge(o)+esc(agentName(state.agent))+chip(mode,stateLabels[mode])+'</div>'+
  deflist([[uiText('部署状态','Deployment status'),text(deploymentLabels,deployment)||uiText('未知','Unknown')],[uiText('判断依据','Selection reason'),originReason(o)],[uiText('有效路径','Active path'),o.kind==='dynamic'?uiText('按请求确定','Chosen per request'):o.path||uiText('无','None')],[uiText('提供方','Provider'),originProvider(o)||'—'],[uiText('当前版本','Current version'),o.version||'—']])+
  (o.kind==='dynamic'?'<div class="callout">'+uiText('可在检索调试中查看实际选择。请在管理登记中整组移除。','Check the selected variant in Routing Debugger. To remove variants, delete the entire group in Registrations.')+'</div>':'')+
  (o.kind==='conflict'?'<div class="callout gold">'+uiText('来源冲突，已暂停使用此技能。请核对部署目标与工作区的信任规则。','A source conflict has paused this skill. Check the deployment target and workspace trust settings.')+'</div>':'')+
  (o.previous_version&&o.version?'<div class="callout '+(o.changed?'gold':'')+'">'+uiText('参考版本 ','Reference version ')+esc(o.previous_version)+
   (o.changed?uiText(' → 当前版本 ',' → current version ')+esc(o.version):uiText(' · 与当前版本一致',' · matches the current version'))+'</div>':'')+
  '<h3 class="gap">'+uiText('来源清单 · ','Sources · ')+o.entries.length+'</h3>'+(entries||'<p>'+uiText('没有可用的来源。','No sources available.')+'</p>')+
  '<h3 class="gap">'+uiText('部署路径 · ','Deployment paths · ')+o.links.length+'</h3>'+(links||'<p>'+uiText('未检测到此 Agent 的部署路径。','No deployment path detected for this agent.')+'</p>'))
}
const scopeLabel=agents=>agents===null?uiText('全部 Agent','All agents'):agents.map(agentName).join(uiJoin)||uiText('无','None');
function registryTable(){
 const q=originState.find.trim().toLowerCase();
 const rows=registry.entries.filter(e=>!q||[e.name,e.provider,e.root,e.path,e.resolved,scopeLabel(e.agents),...(e.agents||[])].join(' ').toLowerCase().includes(q))
  .sort((a,b)=>a.name.localeCompare(b.name)||b.priority-a.priority)
  .map(e=>'<div class="registryRow" data-registration="'+esc(e.id)+'"><div><div class="wrap"><b class="code">'+esc(e.name)+'</b>'+originBadge(e)+
    (e.dynamic?chip('blue',uiText('按任务分流','Task-based routing')):'')+(!e.valid?chip('red',uiText('需修复','Needs repair')):'')+'</div><small>'+esc(e.provider)+(e.current_version?' · '+esc(e.current_version):'')+'</small>'+
    '<code>'+esc(e.path)+'</code>'+(e.variant?'<small>'+esc(e.variant.label)+'</small>':'')+(!e.valid?'<small class="issue">'+esc(sourceMessage(e.error))+'</small>':'')+'</div>'+
    '<div><small>'+uiText('适用范围','Scope')+'</small>'+esc(scopeLabel(e.agents))+'</div>'+
    '<div><small>'+uiText('优先级','Priority')+'</small><b>'+esc(e.dynamic?uiText('按条件','Rule-based'):e.priority)+'</b></div>'+
    '<div class="row">'+(e.dynamic?'':btn('source-edit',uiText('编辑','Edit'),'','',e.id))+btn('source-delete',e.dynamic?uiText('删除整组','Remove group'):uiText('删除','Remove'),'','plain issue',e.id)+'</div></div>');
 $('#registrations').innerHTML='<section class="panel flush">'+(rows.length?rows.join(''):
  empty('origins',q?uiText('没有符合条件的登记','No matching registrations'):uiText('尚未添加自定义来源','No custom sources yet'),q?uiText('请调整搜索条件。','Try a different search.'):uiText('添加本地应用或项目中的技能目录，核验后再保存。','Add a skill directory from a local app or project and verify it before saving.')))+'</section>'
}
async function editSource(id,button){
 // The index in an origin detail belongs to the revision observed by the skill resolver.
 if(dialog.contains(button)){
  button.disabled=true;
  try{
   const fresh=await api('registry');
   if(!button.isConnected||!dialog.open)return;
   if(library.registry_revision!==fresh.revision)throw Error(uiText('来源登记已变更，请关闭详情并刷新后重试。','Sources have changed. Close the details and refresh before trying again.'));
   registry=fresh;
  }catch(err){
   const error=document.createElement('p');error.className='issue';error.textContent=err.message;
   button.parentNode.append(error);
   return
  }finally{button.disabled=false}
 }
 const item=registry.entries.find(x=>x.id===id);
 if(!item)throw Error(uiText('来源登记已变更，请刷新。','Sources have changed. Refresh to continue.'));
 if(item.dynamic)throw Error(uiText('多实现来源需整组管理。','Manage variants as a group.'));
 sourceEditor(item)
}
const sourceError='<div id="sourceError" class="issue" role="alert"></div>';
function sourceEditor(existing,draft){
 const entry=draft||existing||{name:'',kind:'external',provider:'',path:'',root:'',version:'',agents:[state.agent],priority:0};
 const optionsById=new Set([...Object.keys(clients()),...(entry.agents||[])]);
 const scope=Array.from(optionsById,a=>'<label class="check"><input type="checkbox" name="sourceAgent" value="'+esc(a)+'" '+
  ((entry.agents??[state.agent]).includes(a)?'checked':'')+'>'+esc(agentName(a))+'</label>').join('');
 const field=(id,label,value,placeholder,attrs='required')=>
  '<div><label class="label" for="source'+id+'">'+label+'</label><input id="source'+id+'" '+attrs+' placeholder="'+esc(placeholder)+'" value="'+esc(value)+'"></div>';
 modal(existing?uiText('编辑来源','Edit source'):uiText('添加来源','Add source'),'<form id="sourceForm" autocomplete="off"><div class="sourceGrid">'+
  field('Name',uiText('技能名称','Skill name'),entry.name,uiText('与 SKILL.md 的 name 一致','Match the name in SKILL.md'),'required maxlength="120"')+
  field('Provider',uiText('提供方','Provider'),entry.provider,uiText('应用或项目名称','App or project name'),'required maxlength="120"')+
  '<div><label class="label" for="sourceKind">'+uiText('来源类型','Source type')+'</label>'+options('sourceKind',{external:uiText('外部应用','External app'),project:uiText('项目','Project')},entry.kind,null,uiText('来源类型','Source type'))+'</div>'+
  field('Priority',uiText('优先级（0 – 999）','Priority (0–999)'),entry.priority,'0 – 999','required type="number" min="0" max="999" step="1"')+
  '</div><small>'+uiText('同名技能先选项目，再选外部应用，最后选中央库。同类中数值越大越优先，最高分并列会拦截。','For duplicate names, project sources come first, then external apps, then the central library. Within each type, the highest priority wins. A tie at the top blocks routing.')+'</small>'+
  field('Path',uiText('技能目录','Skill directory'),entry.path,uiText('包含 SKILL.md 的目录，支持绝对路径和 ~/','Directory containing SKILL.md (absolute path or ~/)'))+
  field('Root',uiText('信任根目录','Trusted root'),entry.root,uiText('填写真实目录，不使用软链接','Real directory path without symlinks'))+
  '<small id="rootHint"></small>'+
  field('Version',uiText('参考版本（选填）','Reference version (optional)'),entry.version,uiText('用于提示版本变化，不固定版本','Flags version changes without pinning the version'),'maxlength="80"')+
  '<fieldset class="sourceScope"><legend>'+uiText('适用范围','Scope')+'</legend><label class="check"><input type="checkbox" id="sourceAll" '+(entry.agents===null?'checked':'')+'>'+uiText('全部 Agent（含以后新增）','All agents, including future ones')+'</label>'+
  '<div id="sourceAgents" class="wrap">'+scope+'</div></fieldset>'+sourceError+
  '<div class="btns"><button type="button" data-action="ok">'+uiText('取消','Cancel')+'</button><button type="submit" class="primary" id="sourcePreview">'+uiText('核验并预览','Verify & preview')+'</button></div></form>');
 dialog.scrollTop=0;
 const form=$('#sourceForm'),all=$('#sourceAll'),path=$('#sourcePath'),root=$('#sourceRoot'),kind=$('#sourceKind');
 const boxes=Array.from(form.querySelectorAll('[name=sourceAgent]'));
 const updateScope=()=>{boxes.forEach(box=>box.disabled=all.checked)};
 all.onchange=updateScope;updateScope();
 const hints=()=>{
  $('#rootHint').textContent=kind.value==='project'?uiText('仅在此项目目录及其子目录中生效。控制台当前目录为 ','Applies only inside the project directory. Current console directory · ')+registry.project:
   uiText('技能目录解析后必须位于此范围内。信任范围越小越好。','The skill directory must resolve inside this root. Keep the trusted area as narrow as possible.')
 };
 kind.onchange=hints;hints();
 // Suggest a narrow trust boundary only for new external sources. Never broaden edited roots.
 let suggested='';
 path.oninput=()=>{
  if(!existing&&!draft&&kind.value==='external'&&root.value===suggested){
   suggested=path.value.trim();root.value=suggested
  }
 };
 form.onsubmit=async event=>{
  event.preventDefault();
  const agents=all.checked?null:boxes.filter(b=>b.checked).map(b=>b.value);
  const err=$('#sourceError');
  if(agents&&agents.length===0){err.textContent=uiText('请至少选择一个 Agent。','Select at least one agent.');return}
  err.textContent='';
  const data={name:$('#sourceName').value.trim(),kind:kind.value,provider:$('#sourceProvider').value.trim(),
   path:path.value.trim(),root:root.value.trim(),priority:$('#sourcePriority').valueAsNumber,
   version:$('#sourceVersion').value.trim(),agents};
  const payload={revision:registry.revision,op:existing?'edit':'add',entry:data};
  if(existing)payload.id=existing.id;
  const submit=$('#sourcePreview');
  submit.disabled=true;
  try{
   const preview=await api('source_preview',payload);
   if(dialog.open&&form.isConnected)reviewSource(payload,preview,existing)
  }catch(error){err.textContent=error.message;err.scrollIntoView({block:'nearest'})}
  finally{submit.disabled=false}
 }
}
async function deleteSource(entry,button){
 const payload={revision:registry.revision,op:'delete',id:entry.id};
 button.disabled=true;
 try{
  const preview=await api('source_preview',payload);
  if(button.isConnected)reviewSource(payload,preview,entry)
 }finally{button.disabled=false}
}
function reviewSource(payload,preview,existing){
 const deleting=payload.op==='delete',item=preview.entry;
 const group=deleting&&existing?.dynamic;
 const members=group?registry.entries.filter(e=>e.dynamic&&e.name.toLowerCase()===existing.name.toLowerCase()&&
  JSON.stringify(e.agents)===JSON.stringify(existing.agents)):[];
 const summary=[[uiText('技能名称','Skill name'),item.name],[uiText('提供方','Provider'),item.provider],[uiText('技能目录','Skill directory'),item.path],
  [uiText('信任根目录','Trusted root'),item.root],[uiText('解析路径','Resolved path'),item.resolved||uiText('不可用','Unavailable')],[uiText('当前版本','Current version'),item.current_version||uiText('未声明','Not declared')],
  [uiText('参考版本','Reference version'),item.version||uiText('未设置','Not set')],[uiText('优先级','Priority'),item.priority],[uiText('适用范围','Scope'),scopeLabel(item.agents)]];
 const details=summary.map(([k,v])=>[k,k===uiText('优先级','Priority')&&existing&&!deleting&&existing.priority!==v?existing.priority+' → '+v:
  k===uiText('适用范围','Scope')&&existing&&!deleting&&scopeLabel(existing.agents)!==v?scopeLabel(existing.agents)+' → '+v:v]);
 modal(group?uiText('确认删除整组登记','Remove all registrations in this group?'):deleting?uiText('确认删除来源','Remove this source?'):uiText('核对来源登记','Review source registration'),'<div id="sourceReview"><div class="wrap">'+originBadge(item)+
  (deleting?'':chip('',uiText('路径与名称已核验','Path and name verified')))+'</div>'+
  (group?'<h3 class="gap">'+esc(existing.name)+' · '+esc(scopeLabel(existing.agents))+'</h3>'+
   '<p>'+uiText('将同时移除本组 ','This removes all ')+members.length+uiText(' 个实现，停止按任务分流。',' variants in this group and stops task-based routing.')+'</p>'+
   members.map(e=>'<div class="originEntry">'+esc(e.provider)+'<code>'+esc(e.path)+'</code></div>').join(''):deflist(details))+
  (preview.effects?.length?'<div class="callout">'+preview.effects.map(sourceEffect).map(esc).join('<br>')+'</div>':'')+
  (preview.warnings?.length?'<div class="callout gold gap">'+preview.warnings.map(sourceMessage).map(esc).join('<br>')+'</div>':'')+
  '<p class="gap">'+(deleting?uiText('只移除此工作区的来源登记。原技能文件和部署链接会保留。','Only the registration in this workspace will be removed. Skill files and deployment links stay in place.'):uiText('请确认你信任该目录内的技能内容。保存后下次路由生效，无需重启。','Make sure you trust the skills in this directory. Saving takes effect on the next request without a restart.'))+'</p>'+
  sourceError+'<div class="btns"><button id="sourceBack">'+(deleting?uiText('取消','Cancel'):uiText('返回编辑','Back to editor'))+'</button>'+
  '<button id="sourceSave" class="'+(deleting?'remove':'primary')+'">'+(group?uiText('确认删除整组','Remove group'):deleting?uiText('确认删除','Remove source'):uiText('保存来源','Save source'))+'</button></div></div>');
 dialog.scrollTop=0;
 const save=$('#sourceSave'),back=$('#sourceBack'),err=$('#sourceError');
 back.onclick=()=>deleting?dialog.close():sourceEditor(existing,payload.entry);
 save.onclick=async()=>{
  save.disabled=true;back.disabled=true;err.textContent='';
  const close=$('#close');close.disabled=true;
  const guard=e=>e.preventDefault();dialog.addEventListener('cancel',guard);
  try{
   await api('source_save',{...payload,token:preview.token})
  }catch(error){
   err.textContent=error.message;save.disabled=false;back.disabled=false;return
  }finally{dialog.removeEventListener('cancel',guard);close.disabled=false}
  dialog.close();state.checked.clear();state.view='origins';originState.manage=true;originState.find='';state.index=0;
  await render();note(deleting?uiText('已删除来源登记，原文件和部署未变','Source removed. Files and deployments are unchanged.'):uiText('来源已保存','Source saved'))
 }
}

// Only call this on diagnostics emitted by the source API. Provider names,
// paths, guide text, variant labels and other user input stay in the original language.
const sourceMessages={
 // Registration and validation
 '技能目录必须位于可信根目录内。根目录请填写真实路径，不能使用软链接。':'The skill must be inside the trusted root. Use the real path to the root without symlinks.',
 '目录内需要普通文件 SKILL.md，不能使用文件软链接。':'The directory must contain a regular SKILL.md file. Symlinks are not allowed.',
 '技能名称与 SKILL.md 文件头中的 name 不一致，或文件头缺失。':'The name does not match the name in the SKILL.md header, or the header is missing.',
 '未找到可核对的技能版本，请检查 SKILL.md 或清空参考版本。':'Cannot verify the skill version. Check SKILL.md or clear the reference version.',
 '优先级必须是 0 到 999 的整数。':'Priority must be an integer from 0 to 999.',
 '目录请使用绝对路径或 ~/ 开头的路径，不能使用根目录或 ..。':'Use an absolute path or start with ~/. Avoid the root directory and parent references (..).',
 '来源登记文件超过 1 MiB。':'The source registry exceeds 1 MiB.',
 'Agent 标识无效。':'Invalid agent ID.',
 'SKILL.md 文件头含有重复字段。':'The SKILL.md header contains duplicate fields.',
 '找不到技能目录或可信根目录，请检查路径。':'Cannot find the skill directory or trusted root. Check both paths.',
 '没有权限访问该目录。':'Permission denied for this directory.',
 '请检查来源类型、技能名称、目录和 SKILL.md 文件头。':'Check the source type, skill name, directory and SKILL.md header.',
 '来源字段不完整。':'Required source fields are missing.',
 '请检查文本字段，去除首尾空格和控制字符。':'Remove leading and trailing spaces and control characters from text fields.',
 '参考版本请使用字母、数字或 . _ - + ~ 。':'The reference version may contain letters, digits and . _ - + ~ only.',
 '请至少选择一个 Agent，或明确选择全部。':'Select at least one agent or choose all agents.',
 '无法安全保存登记文件。':'Cannot safely save the registry.',
 '登记文件和备份均不能使用软链接。':'Neither the registry nor its backup may be a symlink.',
 '试路由参数无效。':'Invalid test routing parameters.',
 '查看登记无需参数。':'Viewing the registry takes no parameters.',
 '操作无效。':'Invalid operation.',
 '批量登记参数不完整或含未授权的字段。':'The bulk registration has missing or unsupported fields.',
 '请先核验要保存的来源变更。':'Verify the source changes before saving.',
 '来源编号无效。':'Invalid source ID.',
 '多实现来源只能整组移除后重新登记。':'Remove the entire variant group before registering it again.',
 '参考版本与当前版本不同，保存后将显示版本变化。':'The reference and current versions differ. A version change will appear after saving.',
 '此项目在控制台当前目录之外。预览采用登记的项目根目录。':'The project is outside the current console directory. The preview uses the registered project root.',
 '当前生效来源保持不变。':'The active source will stay the same.',
 // Content and version checks
 '该指南不能确认是原实现。请核对提供方与用途，必要时重新发现。':'Cannot verify this guide against the original variant. Check its provider and purpose, then rescan if needed.',
 '请选择已有的 Agent。':'Select an existing agent.',
 '请检查扫描选项。':'Check the scan options.',
 '只接受目标 Agent 已登记的多实现来源。':'Select a variant already registered for the target agent.',
 '历史查询参数无效。':'Invalid history query.',
 '更新请求无效。':'Invalid update request.',
 '无法核验此版本，请检查源文件、快照与授权。':'Cannot verify this version. Check the source file, snapshot and permissions.',
 '当前策略、部署或暂停状态不允许启用此来源。':'The current policy, deployment or agent status prevents enabling this source.',
 '实现已禁用，请先明确恢复。':'Re-enable this variant before continuing.',
 '未找到唯一、有效的新位置，请重新检查路径。':'Cannot identify a unique valid location. Recheck the paths.',
 '内容未变化，无需拒绝。':'The content is unchanged. There is no update to reject.',
 '该更新将继续隔离，不移除、覆盖原文件，也不切换到其他实现。':'This update will stay isolated. The original file stays intact and routing will not switch variants.',
 '缺少原始指南快照。以下为新版全文，无法还原此前的差异。':'The original snapshot is missing. The full new guide appears below because a comparison is unavailable.',
 '此历史版本已过期。':'This version has expired.',
 '仅切换引擎使用的 SKILL.md，不会更改上游。旧版指南可能与当前应用不兼容，附件读取将被禁用。':'Only the SKILL.md used by the engine will change. Upstream files stay intact. Older guides may be incompatible with the current app, so attachments will be disabled.',
 '暂停使用这一实现，其他用途保持可用。':'This pauses one variant. The others will remain available.',
 '此实现未被禁用。':'This variant is already enabled.',
 '恢复对已批准版本的访问，上游变化仍需另行核对。':'Restore access to the approved version. Upstream changes still require a separate review.',
 '目标版本不满足当前策略、宿主或来源限制。':'The requested version fails policy, host or source checks.',
 '--- 当前批准版本':'--- Approved version',
 '+++ 待核对版本':'+++ Version under review',
 '仅换行格式发生变化。':'Only line endings changed.',
 // Discovery and import
 '已由 Skills Manager 管理':'Managed by Skills Manager',
 '目标 Agent 已登记此来源':'Already registered for the target agent',
 '已由内置适配器管理':'Managed by a built-in adapter',
 '未登记，可加入当前工作区':'Available to register in this workspace',
 '存在同名来源，请核对版本并只选一份':'Multiple sources share this name. Review versions and choose one.',
 '来源或目标策略不允许导入':'Import blocked by source or target policy',
 'SKILL.md 超过单次读取上限 96 KiB':'SKILL.md exceeds the 96 KiB read limit',
 '已达到入口数量上限，扫描结果可能不完整。':'Entry limit reached. Scan results may be incomplete.',
 '已达到扫描目录上限，结果可能不完整。':'Directory limit reached. Scan results may be incomplete.',
 '链接指向扫描范围外的目录，需手动核验':'The link points outside the scan area and needs manual verification',
 '链接失效或无法核验':'Broken or unverifiable link',
 'SKILL.md 缺少可识别的 name':'SKILL.md has no recognizable name field',
 '请选择已存在的目标 Agent。':'Select an existing target agent.',
 '包含已登记、无法核实或未发现的来源，请重新选择。':'Choose sources again. Some are already registered, unverifiable or missing from the scan.',
 '仅可一次登记一个完整的多实现组。':'Register one complete variant group at a time.',
 '同名技能只能选择一个来源。':'Choose one source per skill name.',
 '存在已登记来源，不能自动转换为多实现组。':'An existing registration cannot automatically become a variant group.',
 '当前 Agent 已暂停，登记不会自动恢复路由。':'The agent is paused. Registration will not resume routing.',
 '插件缓存不代表插件已启用。登记不会安装或启用依赖。':'Cached plugins may be inactive. Registration does not install or enable dependencies.',
 '同名实现按组管理。优先级不用于组内选择。正文变化后需重新核对。':'Manage same-name variants as a group. Priority has no effect within the group. Review the guides again after content changes.',
 '当前 Agent 已暂停。':'The current agent is paused.',
 // Comparisons and recommendations
 '本地文档 MCP':'Local document MCP',
 '智能表格':'Smart sheets',
 '列表数据绑定':'List data binding',
 '错误后续指引':'Error recovery instructions',
 '双向排版':'Bidirectional text',
 '演示导航':'Presentation navigation',
 '仅导出 PNG':'PNG-only export',
 '按作品命名':'Artifact naming',
 '交互式澄清':'Interactive clarification',
 '包含工作说明':'Includes workflow instructions',
 '配套目录无法完整核验':'Could not fully verify the supporting directories',
 '仅提供发现和安装指引，原工作流未随附':'Discovery and installation instructions only. No workflow included.',
 '以示例页面为基础的工作流':'Workflow based on a sample page',
 '涉及 MCP 工具，需核实当前环境可用性':'Uses MCP tools. Check availability in this environment.',
 '正文相同':'Identical instructions',
 '同一应用的工作正文一致，展示信息或触发描述有差异，优先正式目录，保留示例附件':'The instructions match across this app, but display or trigger details differ. Prefer the main directory and keep the example assets.',
 '引用脚本齐全':'All referenced scripts present',
 '两份指南引用相同脚本，只有正式目录提供全部入口，未执行脚本':'Both guides reference the same scripts. Only the main directory contains them all. No scripts were run.',
 '正文换行差异':'Line wrapping differs',
 '同一应用的普通段落合并软换行后相同，优先正式目录':'The paragraphs in this app match after joining soft line breaks. Prefer the main directory.',
 '示例身份保护':'Example identity safeguards',
 '正式版明确禁止将示例姓名当作当前用户，保留原有简报流程':'The main guide preserves the briefing workflow and explicitly prevents treating sample names as the current user.',
 '宿主交互说明':'Host integration instructions',
 '正式版保留原流程，并补充 OpenDesign 工具栏与页面间的通信要求':'The main guide preserves the workflow and adds communication requirements between the OpenDesign toolbar and the page.',
 '正文引用目标 Agent 部署路径，登记后仍需核实该路径':'The guide references a deployment path for the target agent. Verify it after registration.',
 '同插件专用适配':'Agent-specific plugin variant',
 'Codex 运行时清单与正文中的文件引用协议匹配':'The Codex runtime manifest matches the file reference protocol in the guide',
 '目标运行时适配':'Runtime match',
 '唯一匹配 Codex 主运行时插件清单与文件引用协议的版本，仅推荐给 Codex':'This is the only version matching the primary Codex runtime manifest and file reference protocol. Recommended for Codex only.',
 '声明 disable-model-invocation，需手动触发':'The guide sets disable-model-invocation and requires manual activation',
 '调用限制':'Invocation restrictions',
 '存在明确限制模型自动调用的来源，需先核对触发方式和宿主要求':'A source restricts automatic invocation by the model. Check the trigger and host requirements first.',
 '工作流与目录指引':'Workflow vs. catalog entry',
 '一方仅指引安装，另一方提供同主题的实际步骤，优先工作流，外部依赖仍需核实':'Prefer the full workflow over the installation instructions for the same task. External dependencies still need verification.',
 '正文相同，配套待核对':'Matching text, assets unverified',
 '正文一致，但插件、触发条件或配套文件未证实等价，不能直接替换':'The text matches, but you still need to verify plugins, triggers and supporting files before replacing a guide.',
 '工作步骤有差异':'Different steps',
 '正式版与示例版有不同的操作要求，需根据运行环境和预期输出选择':'The main and example guides have different requirements. Choose based on the runtime and expected output.',
 '适用对象不同':'Different targets',
 '配套文件未核实':'Unverified supporting files',
 '发现链接、特殊文件或扫描超限，无法完整核实脚本及参考目录':'Links, special files or scan limits prevented complete checks of scripts and reference directories.',
 '工作流证据不足':'Insufficient workflow evidence',
 '存在目录指引，但无法确认另一份指南是否完整覆盖所述任务':'A catalog entry exists, but it is unclear whether the other guide covers the entire task.',
 '存在多份工作流':'Multiple workflows',
 '可排除仅提供安装说明的目录，但仍需核实其他版本的功能和依赖':'Set aside installation-only directories. Compare features and dependencies across the remaining versions.',
 '部分正文重复':'Some instructions match',
 '功能或环境待确认':'Check features and runtime',
 '存在不同的操作流程，无法根据正文长度或文件数量判断优劣，请对照简介、章节和依赖':'The workflows differ. Compare descriptions, sections and dependencies before deciding. Text length and file counts cannot establish quality.',
 '同一插件同一技能，技能版本最高且无并列':'This skill has the single highest version within the plugin.',
 '同一插件同一技能，插件目录版本最高且无并列':'This skill has the single highest plugin directory version.',
 '同仓库、作者与插件，目标 Agent 的插件清单版本更高':'The repository, author and plugin match. The plugin manifest for the target agent has a newer version.',
 '应用内置版与当前缓存的插件标识、版本和正文一致，优先应用目录':'The built-in and cached copies match on plugin ID, version and guide text. Prefer the app directory.',
 '现有来源受策略限制或路径冲突，需核对':'Review the existing source for a policy restriction or path conflict.',
 '已登记实现':'Registered variant',
 '沿用已有多实现组，其他来源不会自动加入':'Keep the registered group. New sources require manual registration.',
 '当前生效':'Currently active',
 '已由引擎管理':'Managed by the engine',
 '沿用已核验的部署，不重复登记':'Keep the verified deployment and avoid duplicate registration.',
 '沿用当前生效来源，避免覆盖已有策略':'Keep the active source to preserve existing policies.',
 '另有同名来源受限制，需核对':'Another source with this name has restrictions. Review it first.',
 'Codex 系统目录已有同名技能，保留原入口':'Keep the existing entry in the Codex system directory.',
 '优先目标 Agent 的本地技能入口':'Prefer the local skill entry for the target agent.',
 '目标 Agent 有多个同名入口，需核对':'The target agent has several entries with this name. Review them first.',
 '正式目录':'Main directory',
 '示例目录':'Example directory',
 '正式目录和示例的说明或指令不同，需核对':'The main and example directories differ in description or instructions. Review both.',
 '指令和配套文件一致，已折叠同应用的示例入口':'The instructions and supporting files match. The example entry was merged with the main entry.',
 '同一应用的指令一致，优先正式目录，配套文件仍需区分':'The instructions match within this app. Prefer the main directory and check supporting files separately.',
 '来源不同或缺少可比较的唯一版本，需核对':'Sources differ or no unique version stands out. Review before registering.',
 '插件缓存':'Plugin cache',
 'Agent 目录':'Agent directory',
 '应用内置':'Bundled with app',
 '目标 Agent 入口':'Target agent entry',
 '已折叠示例':'Merged example',
 '无法核实完整来源，需核对':'Cannot verify the complete source. Review it first.',
 '无法核实技能内容，需核对':'Cannot verify the guide. Review it first.',
 // Variant selection
 '任务已排除此用途':'Task excludes this use',
 '没有明确偏好':'No clear preference',
 '没有可执行的正向任务':'No actionable request detected',
 '候选用途包含不可用的实现，不能自动替换':'A matching variant is unavailable. Automatic substitution is blocked.',
 '任务命中多种用途，请明确本次使用的实现':'The task matches multiple uses. Specify the intended variant.',
 '无法确认目标实现是否可用':'Cannot verify that the target variant is available',
 '组内有待核对的实现，请明确本次用途':'Some variants need review. Specify the intended use.',
 '目标实现已隔离，请前往更新与恢复核对':'The target variant is isolated. Review it in Updates & recovery.',
 '目标实现缺少运行能力，不切换到其他用途':'The target variant lacks required capabilities. No alternative will be loaded.',
 '可用实现不唯一，需明确任务或运行环境':'Several variants are available. Specify the task or runtime.',
 '没有足够的任务或环境依据':'Insufficient task or runtime evidence',
};
const sourcePatterns=[
 [/^(.+) 的最高优先级并列或中央库重名，路由将被拦截。$/, '$1 · Routing will be blocked by a priority tie or a duplicate name in the central library.'],
 [/^(.+) 的来源校验失败或现有部署指向其他目录，路由将被拦截。$/, '$1 · Routing will be blocked. Source verification failed or the deployment points elsewhere.'],
 [/^(.+) 的来源或部署路径无法核实，路由将被拦截。$/, '$1 · Routing will be blocked because the source or deployment path could not be verified.'],
 [/^将移除此 Agent 下该组全部 (\d+) 个实现的登记，不删除原文件。$/, 'All $1 variants in this group will be unregistered for this agent. Original files stay intact.'],
 [/^部分目录不可读，已跳过（(.+)）。$/, 'Skipped unreadable directories for $1.'],
 [/^一次请选择 1 至 (\d+) 个不同的来源，优先级为 0 至 999 的整数。$/, 'Select 1 to $1 distinct sources with an integer priority from 0 to 999.'],
 [/^(.+) 选择了备选目录，请确认要跳过推荐来源。$/, '$1 · Confirm that you want the alternative directory instead of the recommended source.'],
 [/^(.+) 的最高优先级并列，请调整优先级或取消选择。$/, '$1 · Priorities tied at the top. Adjust the priority or deselect this source.'],
 [/^(.+) 的策略或部署路径不允许本次登记，请取消选择并核对详情。$/, '$1 · The policy or deployment path blocks registration. Deselect this source and review the details.'],
 [/^(.+) 按任务分流，共 (\d+) 个实现。匹配不唯一时不加载。$/, '$1 · Task-based routing across $2 variants. Ambiguous matches will not load.'],
 [/^(.+) 将作为候选，当前仍使用 (.+)。$/, '$1 will remain a candidate. $2 is still active.'],
 [/^本目录未找到 (.+)$/, 'Missing from this directory · $1'],
 [/^正文引用的 (\d+) 个 scripts\/ 文件均存在$/, 'All referenced files in scripts/ are present ($1)'],
 [/^提供具体操作步骤，与目录简介共有主题词 (.+)$/, 'Includes instructions and shares these catalog terms · $1'],
 [/^同一插件同时提供通用版和 (.+) 专版，目录及正文路径均匹配目标 Agent$/, 'This plugin also has a generic variant. The $1 directory and guide paths match the target agent.'],
 [/^同一应用提供了面向不同对象的入口，请按目标选择 (.+)$/, 'The app offers several targets. Choose among $1'],
 [/^(\d+) 个来源包含 (\d+) 种正文，正文相同的来源仍可能搭配不同脚本$/, '$1 sources have $2 distinct guides. Identical instructions may still ship with different scripts.'],
 [/^(.+) · ([\w.-]+) 插件版本 (.+)$/, '$1 · $2 plugin version $3'],
 [/^插件目录 (.+) · 有旧缓存标记$/, 'Plugin directory $1 · stale cache marker'],
 [/^插件目录 (.+)$/, 'Plugin directory $1'],
 [/^内置插件 (.+)$/, 'Bundled plugin $1']
];
function sourceMessage(value){
 if(!uiEnglish||typeof value!=='string')return value;
 if(Object.hasOwn(sourceMessages,value))return sourceMessages[value];
 for(const [pattern,format] of sourcePatterns){
  if(pattern.test(value))return value.replace(pattern,format);
 }
 return value
}
function sourceEffect(line){
 if(!uiEnglish)return line;
 const pair=line.match(/^(.+?)　(.+?) → (.+)$/);
 if(!pair)return sourceMessage(line);
 const label=s=>s==='未登记'?'Unregistered':s==='冲突'?'Conflict':s.replace(/（优先级 (\d+)）$/,' (priority $1)');
 return pair[1]+' · '+label(pair[2])+' → '+label(pair[3])
}
function sourceCount(n,zh,unit,plural=unit+'s'){
 return n+uiText(zh,' '+(Number(n)===1?unit:plural))
}
function sourcePage(total,index,pages){
 return uiText(total+' 项 · 第 '+(index+1)+' / '+pages+' 页',sourceCount(total,' 项','item')+' · Page '+(index+1)+' of '+pages)
}
