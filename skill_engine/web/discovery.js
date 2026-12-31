'use strict';
const discoveredKinds={agent:uiText('Agent 目录','Agent directory'),app:uiText('应用','App'),plugin:uiText('插件','Plugin')};
const discoveredStates={recommended:uiText('推荐保留','Recommended'),review:uiText('需核对','Needs review'),ready:uiText('可导入','Ready to import'),alternative:uiText('备选','Alternative'),retained:uiText('沿用既有','Kept existing'),managed:uiText('中央库','Central library'),registered:uiText('已登记','Registered'),builtin:uiText('已内置','Built in'),invalid:uiText('无效','Invalid'),blocked:uiText('已拦截','Blocked')};
const discoveryBadge=x=>chip(({recommended:'',ready:'',review:'gold',retained:'blue',blocked:'red',invalid:'red'})[x.status]??'gray',text(discoveredStates,x.status));
const discoveryAliases=x=>x.aliases||[];
// A built-in label for the shared Agent Skills directory is localized only
// in the scanner. The filter value and the registration retain the provider ID.
const discoveredProvider=x=>x.kind==='agent'&&x.provider==='共享技能'&&
 [x,...discoveryAliases(x)].some(a=>a.path?.includes('/.agents/skills/'))?
 uiText('共享技能','Shared skills'):x.provider;
const contentFilters={content:uiText('全部比对','All comparisons'),content_recommended:uiText('内容推荐','Content match'),content_review:uiText('仍需核对','Unresolved')};
const routingFilters={dynamic:uiText('可分流','Routable'),manual:uiText('仍需人工','Manual review')};
function variantInfo(v){
 if(!v)return '';
 const line=(name,items)=>items?.length?'<small>'+name+'　'+esc(items.join(' · '))+'</small>':'';
 return '<div class="variantInfo"><b>'+esc(v.label)+'</b>'+
  line(uiText('偏好宿主','Preferred agents'),v.agents?.map(agentName))+line(uiText('任务线索','Task cues'),v.intents)+line(uiText('所需能力','Required capabilities'),v.requires)+'</div>'
}
function capabilities(input){
 if(input.value.trim()==='[]')return {capabilities:[]};
 const values=input.value.toLowerCase().split(/[,，\s]+/).filter(Boolean);
 if(values.some(x=>!/^[a-z0-9][a-z0-9_.+-]{0,63}$/.test(x))||new Set(values).size>64)
  throw Error(uiText('请填写最多 64 个英文能力 ID，用逗号分隔。','Enter up to 64 comma-separated capability IDs using ASCII characters.'));
 return values.length?{capabilities:[...new Set(values)]}:{}
}
function capabilityInput(id){
 return '<div class="capabilityInput"><label for="'+id+'">'+uiText('运行能力 ','Runtime capabilities ')+'<small>'+uiText('逗号分隔，[] 表示无能力','Comma-separated IDs. Enter [] for none.')+'</small></label>'+
  '<input id="'+id+'" autocomplete="off" maxlength="1024" spellcheck="false" placeholder="'+uiText('留空时自动检测本机环境','Leave blank to detect local capabilities')+'"></div>'
}
function variantReason(reason){
 if(!uiEnglish||!reason)return reason;
 const labels={'任务匹配':'Task match','适配':'Compatible with','缺少':'Missing','环境具备':'Available'};
 return reason.split(' · ').map(part=>{
  const match=part.match(/^(任务匹配|适配|缺少|环境具备) (.+)$/);
  return match?labels[match[1]]+' '+match[2]:sourceMessage(part)
 }).join(' · ')
}
function implementationResult(r){
 if(!r)return '';
 const found=r.status==='selected';
 const outcome=found?[r.label,r.provider].filter(Boolean).join(' · '):r.status==='ambiguous'?uiText('无法唯一选择','Multiple possible matches'):uiText('无可用实现','No available variant');
 return '<div class="implementation" data-result="'+esc(r.status)+'"><div class="wrap">'+chip(found?'':'gold',found?uiText('已选实现','Variant selected'):uiText('未选实现','No variant selected'))+
  '<b>'+esc(outcome)+'</b></div><div>'+esc(variantReason(r.reason))+'</div>'+
  (r.candidates||[]).map(c=>'<div class="implementationRow" data-selected="'+!!c.selected+'"><b>'+esc(c.label)+
   '</b><small>'+esc(c.provider)+'</small><div>'+esc(variantReason(c.reason))+'</div></div>').join('')+'</div>'
}
function trialForm(agent,count){
 return '<section id="trial"><div class="wrap"><h3>'+uiText('组内试路由','Test routing within this group')+'</h3>'+chip('blue',agentName(agent))+
  '<small>'+uiText('仅模拟 ','Simulate routing across ')+count+uiText(' 个实现，不登记、不执行技能',' variants without registering or running skills')+'</small></div>'+
  '<form id="trialForm"><label for="trialQuery">'+uiText('任务描述','Task description')+'<input id="trialQuery" required maxlength="8192" autocomplete="off" placeholder="'+uiText('输入要完成的任务','Describe the task')+'"></label>'+
  capabilityInput('trialCapabilities')+
  '<div class="wrap"><button id="trialRun" type="submit">'+icon('play',15)+uiText('试路由','Test routing')+'</button>'+
  '<button class="primary" type="button" id="dynamicPreview">'+uiText('按组登记 · 预览','Preview group registration')+'</button></div></form>'+
  '<div id="trialError" class="issue" role="alert"></div><div id="trialResult" aria-live="polite"></div></section>'
}
const groupFilters=rows=>'<div class="wrap">'+rows.map(([key,label,count])=>
 '<button data-filter-state="'+esc(key)+'" '+(count?'':'disabled')+'>'+esc(label)+' '+sourceCount(esc(count),' 组','group')+'</button>').join('')+'</div>';
function contentProfile(profile){
 if(!profile)return '';
 const {cluster,chars,scripts,references,detail,summary,headings}=profile;
 const count=n=>n==null?uiText('未核实','Unverified'):esc(n);
 return '<div class="contentProfile"><div class="wrap"><b>'+uiText('正文组 ','Content group ')+esc(cluster)+'</b><span>'+sourceCount(esc(chars),' 字符','character')+'</span>'+
  '<span>'+uiText('脚本 ','Scripts · ')+count(scripts)+'</span><span>'+uiText('参考文件 ','Reference files · ')+count(references)+'</span></div>'+
  (detail?'<strong>'+esc(sourceMessage(detail))+'</strong>':'')+(summary?'<div>'+esc(summary)+'</div>':'')+
  (profile.mentions?.length?'<small>'+uiText('差异关键词　','Distinctive terms · ')+profile.mentions.map(sourceMessage).map(esc).join(' · ')+'</small>':'')+
  (headings?.length?'<small>'+uiText('章节摘选　','Sample headings · ')+headings.map(esc).join(' · ')+'</small>':'')+'</div>'
}
const disclosure=(heading,lines,cls='')=>lines?.length?'<details class="scanNotes '+cls+'"><summary>'+esc(heading)+' · '+lines.length+'</summary>'+
 lines.map(line=>'<div>'+esc(line)+'</div>').join('')+'</details>':'';

async function discoverSources(id,keep){
 const agent=state.agent;
 page.innerHTML=title(uiText('自动发现','Auto-discover'),uiText('推荐不会自动登记或删除技能。确认后仅登记到本工作区的所选 Agent，不更改部署和 Agent 配置。','Suggestions never register or delete skills automatically. Confirm to register for this agent in this workspace only. Deployments and agent settings stay unchanged.'),
  clientSelect()+'<button id="discoverRefresh" disabled>'+icon('refresh')+uiText('重新扫描','Rescan')+'</button>')+
  '<div class="sourceTabs">'+btn('resolved',uiText('生效结果','Active sources'))+btn('registry',uiText('管理登记','Registrations'))+btn('updates',uiText('更新与恢复','Updates & recovery'))+'<button class="current" aria-current="page" disabled>'+uiText('自动发现','Auto-discover')+'</button></div>'+
  '<div id="discovery"><section class="panel" role="status">'+empty('target',uiText('正在核对本机技能…','Checking local skills…'),uiText('扫描期间仅查看来源，不会登记。','The scan only reads sources. Registration requires confirmation.'))+'</section></div>';
 const target=$('#client'),refresh=$('#discoverRefresh');
 target.disabled=true;
 refresh.onclick=()=>{refresh.disabled=true;render()};
 try{
  const data=await api('discover',{agent});
  if(serial!==id)return;
  if(data.agent!==agent)throw Error(uiText('目标 Agent 已变化，请重新扫描。','The target agent has changed. Scan again.'));
  discoveryResults(id,data,keep)
 }catch(error){
  if(serial===id)$('#discovery').innerHTML='<section class="panel" id="discoverError" role="alert">'+empty('target',uiText('未能完成扫描','Scan failed'),esc(error.message))+'</section>'
 }finally{target.disabled=false;refresh.disabled=false}
}
function discoveryResults(id,data,keep){
 const {stats,limit,agent}=data;
 const ordered=Object.keys(discoveredStates);
 const items=data.items.slice().sort((a,b)=>ordered.indexOf(a.status)-ordered.indexOf(b.status)||a.name.localeCompare(b.name));
 const providers=new Map();
 for(const x of items){
  for(const location of [x,...discoveryAliases(x)]){
   if(location.provider)providers.set(location.provider,discoveredProvider(location))
  }
 }
 const byName=new Map(),byId=new Map(items.map(x=>[x.id,x]));
 const nameKey=x=>x.name.normalize('NFKC').trim().toLowerCase();
 const eligible=x=>['ready','recommended','alternative','review'].includes(x.status);
 const summary=[
  [uiText('扫描入口','Entries found'),stats.found,uiText('检查 ','Checked ')+sourceCount(stats.roots,' 个目录','directory','directories')],
  [uiText('去重后','Unique entries'),stats.unique,uiText('合并 ','Merged ')+sourceCount(stats.merged,' 个重复入口','duplicate entry','duplicate entries')],
  [uiText('可导入','Ready to import'),stats.ready,uiText('另有 ','Plus ')+(stats.recommended||0)+uiText(' 项推荐保留',' recommended')],
  [uiText('需核对来源','Sources to review'),(stats.original_review??stats.review)+' → '+stats.review,uiText('剩余 '+(stats.manual_groups||0)+' 组同名技能','Duplicate groups left · '+(stats.manual_groups||0))]];
 const contentCount=stats.content_groups||0,contentRecommended=stats.content_recommended||0,dynamicCount=stats.dynamic_groups||0;
 const breakdown=stats.original_groups?'<section id="conflictSummary"><div class="wrap"><div><b>'+uiText('同名技能 · ','Duplicate names · ')+sourceCount(esc(stats.original_groups),' 组','group')+'</b>'+
  '<small>'+uiText('已判断 ','Resolved ')+sourceCount(esc(stats.resolved_groups),' 组','group')+uiText('，额外合并 ',' and merged ')+sourceCount(esc(stats.collapsed),' 份副本','additional copy','additional copies')+'</small></div>'+
  groupFilters([['recommended',uiText('推荐保留','Recommended'),stats.recommended],['retained',uiText('沿用既有','Kept existing'),stats.retained_groups],['review',uiText('需核对','Needs review'),stats.manual_groups]])+'</div>'+
  (contentCount?'<div id="contentSummary" class="wrap"><div><b>'+uiText('其中经过内容比对 · ','Content compared · ')+sourceCount(esc(contentCount),' 组','group')+'</b>'+
   '<small>'+uiText('查看功能简介、正文差异和配套文件','Compare descriptions, guide text and supporting files')+'</small></div>'+
   groupFilters([['content',contentFilters.content,contentCount],['content_recommended',contentFilters.content_recommended,contentRecommended],
    ['content_review',contentFilters.content_review,contentCount-contentRecommended]])+'</div>':'')+
  (stats.manual_groups?'<div id="dynamicSummary" class="wrap"><div><b>'+uiText('核对中的同名技能 · ','Duplicates to review · ')+sourceCount(esc(stats.manual_groups),' 组','group')+'</b>'+
   '<small>'+uiText('打开对比，可按任务试选实现并预览整组登记','Open Compare to test routing and preview registration for the entire group')+'</small></div>'+
   groupFilters([['dynamic',routingFilters.dynamic,dynamicCount],['manual',routingFilters.manual,stats.manual_groups-dynamicCount]])+'</div>':'')+'</section>':'';
 $('#discovery').innerHTML='<section class="panel scanCounts">'+summary.map(([k,n,t])=>
  '<div><small>'+esc(k)+'</small><strong>'+esc(n)+'</strong><small>'+esc(t)+'</small></div>').join('')+'</section>'+breakdown+
  '<p class="scanHint">'+uiText('插件缓存中的技能可能尚未启用。登记仅引入技能文档，所需工具和服务仍由原应用提供。','Cached plugins may be inactive. Registration imports only the guides. The original app still supplies the required tools and services.')+'</p>'+
  disclosure(uiText('扫描提示','Scan notes'),data.warnings?.map(sourceMessage),'gold')+
  '<div class="filters scanFilters"><input type="search" id="discoverSearch" placeholder="'+uiText('搜索技能、路径或提供方','Skill, path or provider')+'" aria-label="'+uiText('搜索发现结果','Search discovery results')+'">'+
  options('discoverKind',discoveredKinds,'',uiText('全部类型','All types'),uiText('来源类型','Source type'))+
  options('discoverProvider',Object.fromEntries([...providers].sort(([a],[b])=>a<b?-1:a>b?1:0)),'',uiText('全部提供方','All providers'),uiText('提供方','Provider'))+
  options('discoverStatus',{...discoveredStates,...(contentCount?contentFilters:{}),...routingFilters,selected:uiText('已选择','Selected')},'',uiText('全部状态','All statuses'),uiText('登记状态','Registration status'))+'</div>'+
  '<div class="scanTools"><div class="btns"><button id="discoverRecommended" title="'+uiText('仅选中筛选范围内的推荐，保留手动选择','Select filtered recommendations and keep manual selections')+'">'+uiText('选择推荐','Select recommended')+'</button>'+
  '<button id="discoverSelect">'+uiText('选中筛选内可导入项','Select filtered imports')+'</button><button id="discoverClear" class="plain">'+uiText('清空','Clear')+'</button>'+
  '<span id="discoverCount" class="sub" role="status"></span></div><div class="btns"><label for="discoverPriority">'+uiText('优先级','Priority')+'</label>'+
  '<input id="discoverPriority" title="'+uiText('0 至 999，同类中数值越大越优先','0–999. Higher values take precedence within the same source type.')+'" type="number" min="0" max="999" value="0" required>'+
  '<button class="primary" id="discoverPreview">'+uiText('预览导入','Preview import')+'</button></div></div>'+
  '<div id="discoverError" role="alert" class="issue"></div><div id="discoverRows"></div>';
 const search=$('#discoverSearch'),kind=$('#discoverKind'),provider=$('#discoverProvider'),status=$('#discoverStatus');
 const list=$('#discoverRows'),select=$('#discoverSelect'),clear=$('#discoverClear'),preview=$('#discoverPreview'),rank=$('#discoverPriority'),err=$('#discoverError');
 const recommend=$('#discoverRecommended');
 if(keep){
  for(const uid of keep.ids){
   const item=byId.get(uid);
   if(item&&eligible(item))byName.set(nameKey(item),uid)
  }
  status.value=byName.size?'selected':dynamicCount?'dynamic':'';
  rank.value=keep.priority
 }
 let pageIndex=0,pending=false;
 const size=10;
 const selected=x=>byName.get(nameKey(x))===x.id;
 const update=(matches=filtered())=>{
  $('#discoverCount').textContent=uiText('已选 ','Selected ')+byName.size+' / '+limit+uiText(' 项',' items');
  preview.disabled=!byName.size||pending;
  clear.disabled=!byName.size;
  const available=category=>byName.size<limit&&matches.some(x=>x.status===category&&!byName.has(nameKey(x)));
  select.disabled=!available('ready');recommend.disabled=!available('recommended');
  for(const el of list.querySelectorAll('[data-discovery-check]'))el.checked=selected(byId.get(el.dataset.discoveryCheck));
 };
 const filtered=()=>{
  const q=search.value.toLowerCase().trim();
  return items.filter(x=>{
   const mode=status.value;
   if(Object.hasOwn(routingFilters,mode)){
    if(x.status!=='review'||(mode==='dynamic')!==!!x.decision?.dynamic)return false
   }else if(Object.hasOwn(contentFilters,mode)){
    if(!x.decision?.analysis||mode==='content_recommended'&&x.status!=='recommended'||mode==='content_review'&&x.status!=='review')return false
   }else if(mode==='selected'?!selected(x):mode&&x.status!==mode)return false;
   const locations=[x,...discoveryAliases(x)];
   if(!locations.some(a=>(!kind.value||kind.value===a.kind)&&(!provider.value||provider.value===a.provider)))return false;
   return !q||[x.name,x.version,sourceMessage(x.decision?.analysis?.category),...locations.flatMap(a=>[a.path,a.provider,discoveredProvider(a)])].join(' ').toLowerCase().includes(q)
  })
 };
 const paint=()=>{
  const matches=filtered(),pages=Math.max(1,Math.ceil(matches.length/size));
  pageIndex=Math.min(pageIndex,pages-1);
  const rows=matches.slice(pageIndex*size,(pageIndex+1)*size).map(x=>{
   const count=discoveryAliases(x).length;
   return '<div class="scanRow" data-status="'+esc(x.status)+'" data-discovery="'+esc(x.id)+'"><input type="checkbox" data-discovery-check="'+esc(x.id)+'" aria-label="'+uiText('选择 ','Select ')+esc(x.name)+'" '+
    (selected(x)?'checked ':'')+(eligible(x)?'':'disabled')+'><div><b class="code">'+esc(x.name)+'</b>'+
    '<small title="'+esc(x.path)+'">'+esc(x.path)+'</small></div><div>'+esc(discoveredProvider(x))+'<small>'+esc(text(discoveredKinds,x.kind))+
    (x.version?' · '+esc(x.version):'')+(count>1?' · '+count+uiText(' 个入口',' entries'):'')+'</small></div><div>'+discoveryBadge(x)+
    (x.decision?.dynamic?chip('blue',uiText('可分流','Routable')):x.decision?.analysis?'<span class="analysisCategory">'+esc(sourceMessage(x.decision.analysis.category))+'</span>':'')+
    '<small>'+esc(sourceMessage(x.reason))+'</small></div><button data-discovery-detail="'+esc(x.id)+'">'+(x.decision?uiText('对比','Compare'):uiText('详情','Details'))+'</button></div>'
  });
  list.innerHTML='<section class="panel flush">'+(rows.length?'<div class="scanRow scanHeader"><span></span><span>'+uiText('技能 / 目录','Skill / directory')+'</span><span>'+uiText('提供方 / 版本','Provider / version')+'</span><span>'+uiText('状态 / 依据','Status / reason')+'</span></div>'+rows.join(''):
   empty('origins',items.length?uiText('没有符合条件的来源','No matching sources'):uiText('没有发现技能','No skills found'),items.length?uiText('请调整筛选条件。','Try different filters.'):uiText('请检查本机技能目录后重新扫描。','Check your local skill folders and scan again.')))+
   '<div class="pager"><small>'+sourcePage(matches.length,pageIndex,pages)+'</small><div class="row">'+
   '<button id="discoverPrev" '+(pageIndex?'':'disabled')+'>'+uiText('上一页','Previous')+'</button><button id="discoverNext" '+(pageIndex+1<pages?'':'disabled')+'>'+uiText('下一页','Next')+'</button></div></div></section>';
  $('#discoverPrev').onclick=()=>{pageIndex--;paint()};
  $('#discoverNext').onclick=()=>{pageIndex++;paint()};
  for(const btn of document.querySelectorAll('[data-filter-state]'))btn.setAttribute('aria-pressed',String(status.value===btn.dataset.filterState));
  update(matches)
 };
 search.oninput=kind.onchange=provider.onchange=status.onchange=()=>{pageIndex=0;paint()};
 for(const btn of document.querySelectorAll('[data-filter-state]'))btn.onclick=()=>{
  status.value=status.value===btn.dataset.filterState?'':btn.dataset.filterState;
  search.value=kind.value=provider.value='';pageIndex=0;paint()
 };
 function choose(x,checked){
  if(!x||!eligible(x))return false;
  const key=nameKey(x);
  if(checked){
   if(!byName.has(key)&&byName.size>=limit){note(uiText('每批最多 ','Batch limit · ')+limit+uiText(' 项',' items'));return false}
   if(byName.has(key)&&byName.get(key)!==x.id)note(uiText('同名来源只能选择一份，已替换此前的选择。','Only one source per skill name is allowed. This replaces your previous selection.'));
   byName.set(key,x.id)
  }else byName.delete(key);
  if(status.value==='selected')paint();
  else update();
  return true
 }
 list.onchange=e=>{
  const box=e.target.closest('[data-discovery-check]');
  if(!box)return;
  if(!choose(byId.get(box.dataset.discoveryCheck),box.checked))box.checked=false
 };
 list.onclick=e=>{
  const button=e.target.closest('[data-discovery-detail]');
  if(!button)return;
  const x=byId.get(button.dataset.discoveryDetail),paths=discoveryAliases(x),d=x.decision;
  const aliases=paths.length?'<h3 class="gap">'+uiText('发现入口 · ','Discovered paths · ')+paths.length+'</h3>'+paths.map(a=>'<div class="originEntry">'+esc(text(discoveredKinds,a.kind))+' · '+esc(discoveredProvider(a))+'<code>'+esc(a.path)+'</code></div>').join(''):'';
  if(!d){
   modal(x.name+uiText(' · 发现详情',' · Discovery details'),discoveryBadge(x)+deflist([[uiText('原因','Reason'),sourceMessage(x.reason)],[uiText('提供方','Provider'),discoveredProvider(x)],[uiText('版本','Version'),x.version||uiText('未声明','Not declared')],[uiText('真实目录','Resolved directory'),x.path]])+aliases);
   dialog.scrollTop=0;return
  }
  const variants=d.dynamic?d.options.filter(o=>o.variant&&o.id):[];
  const dynamic=variants.length>=2;
  const options=d.options.map(o=>{
   const row=byId.get(o.id);
   const canPick=row&&eligible(row)&&nameKey(row)===nameKey(x);
   const picked=canPick&&selected(row);
   const mark=o.selected?chip('',row?.status==='recommended'?uiText('推荐保留','Recommended'):uiText('建议沿用','Keep existing')):'';
   const defaultEvidence=o.version?'技能版本 '+o.version:'未声明技能版本';
   const version=uiText(defaultEvidence,o.version?'Skill version '+o.version:'No skill version declared');
   const evidence=o.evidence&&o.evidence!==defaultEvidence?' · '+esc(o.role==='已登记实现'?o.evidence:sourceMessage(o.evidence)):'';
   return '<div class="compareItem" data-discovery-option="'+esc(o.id)+'" data-choice="'+!!o.selected+'">'+
    '<div class="wrap"><b>'+esc(row?discoveredProvider(row):o.provider)+'</b>'+mark+(o.path===x.path?chip('gray',uiText('当前查看','Viewing')):'')+
    (dynamic?(o.variant?chip('blue',uiText('参与分流','In group')):chip('gray',uiText('不入组','Outside group'))):'')+'</div>'+
    '<small>'+esc(sourceMessage(o.role))+' · '+esc(version)+evidence+'</small><code>'+esc(o.path)+'</code>'+
    (canPick?'<button data-use-source="'+esc(row.id)+'" '+(picked?'disabled':'')+'>'+(picked?uiText('已选此项','Selected'):dynamic?uiText('仅选此项','Select only this'):byName.has(nameKey(x))?uiText('改选此项','Switch to this'):uiText('选择此项','Select'))+'</button>':'')+
    (dynamic?variantInfo(o.variant):'')+contentProfile(o.profile)+'</div>'
  }).join('');
  const verdict=dynamic?'<b>'+uiText('可分流 · ','Routable · ')+variants.length+uiText(' 个实现',' variants')+(d.analysis?' · '+esc(sourceMessage(d.analysis.category)):'')+'</b><div>'+uiText('按组登记后，引擎按任务、Agent 和运行环境选择实现。未能确定时不会自动加载。','After group registration, the engine chooses a variant based on the task, agent and runtime. Ambiguous matches never load automatically.')+'</div>':
   d.analysis?'<b>'+(d.choice?uiText('内容推荐','Content match'):uiText('仍需核对','Unresolved'))+' · '+esc(sourceMessage(d.analysis.category))+'</b><div>'+esc(sourceMessage(d.reason))+'</div>'+
   (d.analysis.summary&&d.analysis.summary!==d.reason?'<div>'+esc(sourceMessage(d.analysis.summary))+'</div>':''):
   '<b>'+(d.choice?uiText('判断依据','Selection reason'):uiText('需要人工核对','Manual review required'))+'</b><div>'+esc(sourceMessage(d.reason))+'</div>'+(d.choice?'<code>'+esc(d.choice)+'</code>':'');
  modal(x.name+uiText(' · 同名来源对比',' · Compare sources'),'<section id="conflictComparison"><div class="callout '+(d.choice||dynamic?'':'gold ')+(d.analysis?'contentVerdict':'')+'">'+verdict+
   '</div>'+(dynamic?trialForm(agent,variants.length):'')+'<h3 class="gap">'+uiText('候选来源 · ','Candidate sources · ')+d.options.length+'</h3>'+
   (d.analysis?'<p class="contentNote">'+uiText('相同正文组表示指令正文一致。配套文件和运行环境可能不同，未执行技能。','Guides in the same content group have identical instructions. Supporting files and runtime requirements may differ. No skills were executed.')+'</p>':'')+options+
   '<p class="gap">'+(dynamic?uiText('仅选此项会按普通来源登记，不参与分流。整组登记请使用上方预览按钮。','Selecting one item registers it as a single source without task-based routing. Use the preview above to register the entire group.'):uiText('同名来源只能选一份。选择后仍需预览和确认登记。','Choose one source per skill name. Preview and confirm to register it.'))+'</p>'+aliases+'</section>');
  if(dynamic){
   const base={agent,revision:data.revision,ids:variants.map(v=>v.id)};
   const form=$('#trialForm'),query=$('#trialQuery'),caps=$('#trialCapabilities'),result=$('#trialResult');
   const trialError=$('#trialError'),dynamicPreview=$('#dynamicPreview'),run=$('#trialRun');
   const active=()=>serial===id&&dialog.open&&form.isConnected;
   form.oninput=()=>{result.replaceChildren();trialError.textContent=''};
   form.onsubmit=async e=>{
    e.preventDefault();
    if(run.disabled||!query.value.trim()){query.focus();return}
    run.disabled=dynamicPreview.disabled=query.disabled=caps.disabled=true;
    trialError.textContent='';result.textContent=uiText('正在核验候选…','Verifying candidates…');
    try{
     const r=await api('trial',{...base,query:query.value.trim(),...capabilities(caps)});
     if(active())result.innerHTML=implementationResult(r.implementation)
    }catch(error){result.replaceChildren();trialError.textContent=error.message}
    finally{run.disabled=dynamicPreview.disabled=query.disabled=caps.disabled=false}
   };
   dynamicPreview.onclick=async()=>{
    if(!rank.checkValidity()){trialError.textContent=uiText('请先将导入优先级设为 0 至 999 的整数。','Set the import priority to an integer from 0 to 999.');return}
    const payload={...base,dynamic:true,priority:rank.valueAsNumber};
    trialError.textContent='';run.disabled=dynamicPreview.disabled=true;dynamicPreview.textContent=uiText('核验中…','Verifying…');
    try{
     const review=await api('import_preview',payload);
     if(!active())return;
     const choices=new Map(variants.map(o=>[o.path,byId.get(o.id)]));
     const back=()=>{
      dialog.close();button.click();
      $('#trialQuery').value=query.value;$('#trialCapabilities').value=caps.value;
      $('#trialResult').replaceChildren(...result.childNodes)
     };
     const done=async()=>{
      const ids=[...byName.values()].filter(uid=>nameKey(byId.get(uid))!==nameKey(x));
      await render({ids,priority:rank.value})
     };
     reviewDiscovery(payload,review,choices,{back,done})
    }catch(error){trialError.textContent=error.message}
    finally{run.disabled=dynamicPreview.disabled=false;dynamicPreview.textContent=uiText('按组登记 · 预览','Preview group registration')}
   }
  }
  for(const el of dialog.querySelectorAll('[data-use-source]'))el.onclick=()=>{
   if(choose(byId.get(el.dataset.useSource),true))dialog.close()
  };
  dialog.scrollTop=0
 };
 const selectMatching=category=>{
  for(const x of filtered()){
   if(x.status!==category||byName.has(nameKey(x)))continue;
   if(byName.size>=limit){note(uiText('已选满 ','Selection limit reached · ')+limit+uiText(' 项，剩余来源可分批导入。',' items. Import the remaining sources in separate batches.'));break}
   byName.set(nameKey(x),x.id)
  }
  paint()
 };
 select.onclick=()=>selectMatching('ready');
 recommend.onclick=()=>selectMatching('recommended');
 clear.onclick=()=>{byName.clear();paint()};
 preview.onclick=async()=>{
  if(pending||!byName.size||!rank.reportValidity())return;
  const payload={agent,revision:data.revision,ids:[...byName.values()],priority:rank.valueAsNumber};
  pending=true;err.textContent='';preview.textContent=uiText('核验中…','Verifying…');update();
  const controls=$('#discovery');
  controls.inert=true;
  try{
   const review=await api('import_preview',payload);
   if(serial===id)reviewDiscovery(payload,review,new Map(payload.ids.map(uid=>[byId.get(uid).path,byId.get(uid)])))
  }catch(error){err.textContent=error.message}
  finally{controls.inert=false;pending=false;preview.textContent=uiText('预览导入','Preview import');if(serial===id)update()}
 };
 paint()
}
function reviewDiscovery(payload,review,choices,group){
 const rows=review.entries.map(e=>{
  const item=choices.get(e.path);
  const decision=item?.decision;
  const variant=group&&e.variant;
  const label=group?'':item?.status==='alternative'?uiText('手动选用备选来源，登记前请复核。','You selected an alternative source. Review it before registering.'):sourceMessage(decision?.reason);
  return '<div class="originEntry"><div class="wrap"><b class="code">'+esc(e.name)+'</b>'+esc(e.provider)+(e.version?' · '+esc(e.version):'')+
   (group?chip('blue',uiText('参与分流','In group')):decision?discoveryBadge(item):'')+'</div><code>'+esc(e.path)+'</code>'+variantInfo(variant)+(label?'<small>'+esc(label)+'</small>':'')+'</div>'
 });
 modal(group?uiText('确认按组登记','Confirm group registration'):uiText('确认批量登记','Confirm bulk registration'),'<div id="importReview"><div class="wrap">'+chip('blue',agentName(payload.agent))+chip('',group?sourceCount(rows.length,' 个实现','variant'):sourceCount(rows.length,' 项外部来源','external source'))+
  (group?'':chip('gray',uiText('优先级 ','Priority ')+payload.priority))+'</div><p class="gap">'+uiText('请核对目录并确认信任这些技能。登记仅引入技能文档，不会安装或启用插件，也不会更改部署和 Agent 配置。','Review the directories and confirm you trust these skills. Registration imports only the guides. It leaves plugins, deployments and agent settings unchanged.')+'</p>'+
  (group?'<div class="callout gap">'+uiText('本次只登记本组，其他技能的手选项会保留。每次请求最多加载一个实现。试路由的任务和能力不会写入登记。','This registers one group and preserves your other selections. Each request loads at most one variant. The registration excludes test tasks and capabilities.')+'</div>':'')+
  (review.warnings?.length?'<div class="callout gold gap">'+review.warnings.map(sourceMessage).map(esc).join('<br>')+'</div>':'')+
  disclosure(uiText('来源变化','Source changes'),review.effects?.map(sourceEffect))+'<div class="importList">'+rows.join('')+'</div><div id="importError" class="issue" role="alert"></div>'+
  '<div class="btns"><button id="importBack">'+(group?uiText('返回对比','Back to comparison'):uiText('返回选择','Back to selection'))+'</button><button class="primary" id="importSave">'+(group?uiText('确认按组登记','Confirm group registration'):uiText('确认登记 ','Register ')+sourceCount(rows.length,' 项','item'))+'</button></div></div>');
 dialog.scrollTop=0;
 const save=$('#importSave'),back=$('#importBack'),close=$('#close'),error=$('#importError');
 back.onclick=group?group.back:()=>dialog.close();
 save.onclick=async()=>{
  if(save.disabled)return;
  save.disabled=back.disabled=close.disabled=true;
  const guard=e=>e.preventDefault();dialog.addEventListener('cancel',guard);
  try{
   const result=await api('import_save',{...payload,token:review.token});
   dialog.close();
   if(group){await group.done();note(uiText('已按组登记 ','Registered group · ')+rows.length+uiText(' 个实现',' variants'));return}
   state.checked.clear();originState.discover=false;originState.manage=true;originState.find='';state.index=0;
   await render();note(uiText('已登记 ','Registered ')+sourceCount(result.count,' 项来源','source'))
  }catch(e){error.textContent=e.message;back.disabled=close.disabled=false}
  finally{dialog.removeEventListener('cancel',guard)}
 }
}
