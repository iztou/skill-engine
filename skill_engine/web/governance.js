'use strict';
// This page only consumes scan results. Decisions stay in memory unless downloaded.
const governanceView=(()=>{
 const action={
  keep:uiText('保留', 'Keep'),
  on_demand:uiText('按需', 'On demand'),
  combine:uiText('共用入口', 'Share an entry'),
  restore:uiText('恢复来源', 'Restore source'),
  replace:uiText('主技能承接', 'Use parent skill'),
  archive:uiText('归档候选', 'Consider archiving'),
  remove:uiText('移除候选', 'Consider removal'),
  review:uiText('需核对', 'Review')
 };
 const compositionRoles={
  entry:uiText('组合入口', 'Combined entry'),
  member:uiText('组合来源', 'Source skill'),
  inactive:uiText('已解除组合', 'Restored'),
  invalid:uiText('组合待核对', 'Check composition')
 };
 const upstream={
  matched:uiText('匹配', 'Matched'),
  moved:uiText('已迁移', 'Moved'),
  merged:uiText('已合并', 'Merged'),
  removed:uiText('上游撤下', 'Removed upstream'),
  missing:uiText('路径缺失', 'Missing path'),
  unknown:uiText('未核实', 'Unverified'),
  unreachable:uiText('无法连接', 'Unreachable'),
  conflict:uiText('来源冲突', 'Conflicting sources')
 };
 const relation={
  duplicate:uiText('重复', 'Duplicate'),
  covers:uiText('单向覆盖', 'One-way coverage'),
  overlap:uiText('部分重叠', 'Partial overlap'),
  complement:uiText('互补', 'Complementary'),
  conflict:uiText('规则冲突', 'Conflicting rules'),
  independent:uiText('未检出关联', 'No link detected')
 };
 const origin={
  git:'Git',import:uiText('导入', 'Imported'),
  local:uiText('本地', 'Local'),
  unknown:uiText('未知', 'Unknown')
 };
 const confidence={
  unverified:uiText('未核实', 'Unverified'),
  candidate:uiText('候选来源', 'Possible source'),
  high:uiText('内容一致', 'Content matches'),
  confirmed:uiText('有来源记录', 'Source recorded')
 };
 const sourceKinds={
  lock:uiText('安装锁', 'Lockfile'),
  bound:uiText('已绑定', 'Linked'),
  vendor:uiText('原作者', 'Author'),
  sync:uiText('同步文件', 'Sync file'),
  mention:uiText('文档线索', 'Documentation'),
  family:uiText('同系列线索', 'Related skill'),
  namespace:uiText('插件标识', 'Plugin ID'),
  marketplace:uiText('插件市场', 'Marketplace'),
  tree:uiText('仓库反查', 'Repository lookup'),
  checkout:uiText('本地仓库', 'Local repository'),
  search:uiText('公开仓库检索', 'Public repository search')
 };
 const codex={
  linked:uiText('已关联', 'Linked'),
  unlinked:uiText('未关联', 'Unlinked'),
  disabled:uiText('已禁用', 'Disabled'),
  collision:uiText('路径冲突', 'Path conflict'),
  unknown:uiText('未核实', 'Unverified')
 };
 const deployment={
  linked:uiText('链接一致', 'Link matches'),
  recorded:uiText('仅登记', 'Registered only'),
  collision:uiText('路径冲突', 'Path conflict'),
  broken:uiText('链接失效', 'Broken link'),
  missing:uiText('路径缺失', 'Missing path'),
  copy_equal:uiText('副本一致', 'Copy matches'),
  copy_changed:uiText('副本不同', 'Copy differs'),
  unknown:uiText('未核实', 'Unverified')
 };
 const decisions={
  keep:uiText('已保留', 'Kept'),
  ignore:uiText('已忽略', 'Ignored'),
  none:uiText('未标记', 'Unmarked')
 };
 const status={matched:'',review:'gold',restore:'gold',unknown:'gray',unreachable:'gray',unlinked:'gray',disabled:'gray',missing:'gold',remove:'red',conflict:'red',collision:'red',removed:'red',moved:'blue',merged:'blue',combine:'blue',on_demand:'gray',archive:'gold',replace:'gold'};
 const list=v=>Array.isArray(v)?v:[];
 const pill=(dict,k,prefix='')=>chip(Object.hasOwn(status,k)?status[k]:'',prefix+(text(dict,k)||uiText('未核实', 'Unverified')));
 const percent=v=>typeof v==='number'?Math.round(100*v)+'%':'—';
 const count=n=>Number(n||0).toLocaleString(uiLocale);
 const quantity=(n,zh,one,many=one+'s')=>count(n)+uiText(zh,' '+(Number(n)===1?one:many));
 const agentCount=n=>quantity(n,' 个 Agent 标识','agent');
 const pathCount=n=>quantity(n,' 条路径','path');
 const pairCount=n=>quantity(n,' 组','pair');
 const lines=a=>list(a).length?'<ul>'+a.map(v=>'<li>'+esc(v)+'</li>').join('')+'</ul>':'';
 const messages=a=>lines(list(a).map(explainMessage));
 // The report API also returns generated sentences containing skill names and
 // counts. Match complete templates only, keeping source excerpts unchanged.
 const reportPatterns=[
  [/^与 (.+) 的要求或适用条件不同，需先确定例外范围。$/, 'Requirements or conditions differ from $1. Check the exceptions first.'],
  [/^与 (.+) 的完整文件指纹相同$/, 'The full file hash matches $1.'],
  [/^包含 (\d+) 个脚本，静态相似度不能替代工具$/, 'Scripts included ($1). Text similarity cannot establish that the tools are replaceable.'],
  [/^请先确认仍未核实的依赖，包括 (.+)。$/, 'Verify outstanding dependencies first, including $1.'],
  [/^仍有依赖待核实，包括 (.+)$/, 'Unverified dependencies include $1.'],
  [/^本工作区曾在正常流量中选择 (\d+) 次，变更前应复核用途$/, 'Regular selections in this workspace · $1. Review usage before changing this skill.'],
  [/^上游缺少本地文件，如 (.+)$/, 'Files missing upstream include $1.'],
  [/^新版新增宿主依赖，如 (.+)$/, 'New host dependencies include $1.'],
  [/^与撤下前完整目录的差异包括 (.+)$/, 'Differences from the last upstream directory include $1.'],
  [/^入口由应用 (.+) 提供，保留应用文件和链接，只核对旧登记$/, 'Entry provided by $1. Keep the app files and links. Review only the old registration.'],
  [/^主技能尚未确认在这些 Agent 上可用 · (.+)$/, 'Parent skill availability is unverified for $1.'],
  [/^上游主技能 (.+) 已接收 (.+)$/, 'The upstream parent skill $1 now includes $2.'],
  [/^先核对主技能版本、部署和 (.+)，当前不能直接清理旧入口$/, 'Check the parent skill version, deployments and $1 before removing the old entry.'],
  [/^主技能 (.+) 存在未核实的依赖，包括 (.+)$/, 'The parent skill $1 has unverified dependencies, including $2.'],
  [/^主技能 (.+) 的原版本已标记保留或忽略，不能依赖更新后的资料$/, 'The original version of $1 was marked to keep or ignore. Do not rely on updated material.'],
  [/^主技能 (.+) 的版本或可用性尚未核实$/, 'The version or availability of $1 is unverified.'],
  [/^调用方 (.+) 不能随本组一起迁移，须保留原入口$/, '$1 depends on this entry and cannot move with the group. Keep the original entry.'],
  [/^(.+) 保留完整同指纹副本。入口名称和部署仍需单独核对。$/, '$1 retains an identical copy. Verify the entry name and deployments separately.'],
  [/^(.+) 包含原正文。触发条件与工具可用性未验证，暂不认定可替代。$/, '$1 includes the original guide. Check triggers and tool availability before relying on it.'],
  [/^(.+) 有相近任务和共同步骤，可供对照。未确认能接手全部要求。$/, 'Compare related tasks and shared steps in $1. Full coverage remains unverified.'],
  [/^(.+) 与 (.+) 可共用入口，仍由各原技能分别处理任务。$/, '$1 and $2 can share an entry while handling their own tasks.'],
  [/^若取消 (.+)，可能丢失独立参数、适用范围和原更新路径。$/, 'Removing $1 could lose its parameters, scope and update path.'],
  [/^取消 (.+) 后，通过该名称调用速查或帮助的方式会失效。$/, 'Removing $1 will disable the shortcut or help command under that name.'],
  [/^撤下 (.+) 入口后，按旧名称或旧路径发起的调用可能失效。$/, 'Removing $1 could break calls using the original name or path.'],
  [/^涉及 (\d+) 条部署登记和 (\d+) 个路径，须核对实际指向。$/, 'Deployment records · $1. Paths · $2. Verify where each path points.'],
  [/^独立目录有 (\d+) 个不合规入口被跳过。$/, 'Skipped invalid entries in the standalone directory · $1.'],
  [/^(.+) 的应用入口未通过路径或身份校验，未计入应用来源。$/, 'Excluded the app entry for $1 because the path or identity check failed.'],
  [/^已跳过 (\d+) 个指纹过期或不属于本次扫描的偏好。$/, 'Skipped $1 choices with outdated hashes or absent skills.'],
  [/^(.+) 无法在技能目录内安全核实$/, 'Could not safely verify $1 within the skill directory.'],
  [/^双向引用 (.+)，调整入口前需核查两边引用路径$/, 'Mutual references with $1. Check both paths before changing entries.'],
  [/^共用部署工具 (.+)，区分默认操作与认证边界$/, 'Shared deployment tools · $1. Check default actions and authentication requirements.'],
  [/^测试范围交叉于 (.+)，核对通用运行器和框架专用用例$/, 'Testing overlaps for $1. Compare generic runners with framework-specific cases.'],
  [/^同属 (.+) 组件开发，区分接口设计与性能优化$/, 'Both cover $1 components. Distinguish API design from performance tuning.'],
  [/^(.+) 含对方完整正文，仍需核对触发范围$/, '$1 includes the entire other guide. Check its triggers.'],
  [/^同仓同类任务共享脚本引用，需分别保留参数与调用条件：(.+)$/, 'Related tasks in the same repository share $1. Preserve their individual parameters and triggers.'],
  [/^正文有 (\d+) 个在库中少见的共同词对，需对照具体操作和范围$/, 'Uncommon word pairs shared by both guides · $1. Compare actions and scope.'],
  [/^简介语义相似度 ([\d.]+)，仅供候选召回$/, 'Description similarity · $1. Used only to find candidates.'],
  [/^随附脚本 (.+)$/, 'Bundled script · $1'],
  [/^随附文件 (.+)$/, 'Bundled file · $1'],
  [/^数值要点「(.+)」$/, 'Numeric requirement · “$1”'],
  [/^正文约束「(.+)」$/, 'Constraint · “$1”'],
  [/^正文要点「(.+)」$/, 'Guide excerpt · “$1”'],
  [/^适用任务「(.+)」$/, 'Applicable task · “$1”'],
  [/^正文主题「(.+)」$/, 'Guide topic · “$1”']
 ];
 function explainMessage(value){
  if(!uiEnglish||typeof value!=='string'||!value||value.length>4096)return value;
  const translated=uiMessage(value);
  if(translated!==value)return translated;
  const referenced=value.match(/^存在调用或用户指令依赖，被 (.+) 引用$/u);
  if(referenced)return 'Required by '+referenced[1].split('、').join(uiJoin)+'. Keep this entry available.';
  const retained=value.match(/^继续由 (.+) 提供，不需要替换入口。$/u);
  if(retained)return 'Continue using '+retained[1]+'. No replacement is needed.';
  const required=value.match(/^需维持这些调用方的访问路径：(.+)$/u);
  if(required)return 'Preserve access for '+required[1].split('、').join(uiJoin)+'.';
  const topic=value.match(/^可按任务启用，未发现足以替代「(.+)」的完整副本$/u);
  if(topic)return 'Load on demand. No complete replacement found for “'+topic[1]+'”.';
  const evidence=value.match(/^SKILL\.md 第 (\d+) 行 引用 (.+)，(已定位|未找到或不可读|宿主依赖待核实)$/u);
  if(evidence)return 'SKILL.md line '+evidence[1]+' references '+evidence[2]+' · '+uiMessage(evidence[3]);
  const shared=value.match(/^(共同用语|共同章节)：(.+)$/u);
  if(shared)return (shared[1]==='共同用语'?'Shared terms · ':'Shared sections · ')+shared[2].split('、').join(uiJoin);
  const history=value.match(/^正在核对 (.+) 的(本地提交|公开 Git 历史)$/u);
  if(history)return 'Checking '+(history[2]==='本地提交'?'local commits':'public Git history')+' for '+history[1]+'…';
  const linked=value.match(/^(.+) 的 (SKILL\.md 第 \d+ 行 引用 .+)，需保留调用链$/u);
  if(linked)return linked[1]+' · '+explainMessage(linked[2])+'. Keep the reference chain intact.';
  const removed=value.match(/^上游已撤下该入口，未发现必须保留原名的强引用。(目录与撤下前一致。)?(另有附件，先复核其中的约定和用途，暂缓归档。|本地仅有主指南，可复核是否仍需要独立入口。)$/u);
  if(removed)return 'Upstream removed the entry. No references requiring its original name were found. '+
   (removed[1]?'The directory matches the last upstream version. ':'')+
   (removed[2].startsWith('另有')?'Check additional assets before archiving.':'Only the main guide remains. Decide whether it needs its own entry.');
  const merged=value.match(/^上游主技能 (.+) 的 (.+) 承接该主题。(组内仍有调用，须连同主入口一起迁移。)?(先核实本地主技能版本、资料和部署。|本地已核对文件与部署，仍需确认触发方式。)$/u);
  if(merged)return 'The upstream skill '+merged[1]+' covers this topic in '+merged[2]+'. '+
   (merged[3]?'Internal references require moving the entire group together. ':'')+
   (merged[4].startsWith('先')?'Check the local version, files and deployments.':'Local files and deployments verified. Check the trigger.');
  for(const [pattern,format] of reportPatterns){
   if(pattern.test(value))return value.replace(pattern,format);
  }
  return value;
 }
 const part=(heading,body)=>body?'<section class="govPart"><h3>'+esc(heading)+'</h3>'+body+'</section>':'';
 const control=(label,k,value='',cls='')=>'<button data-gov="'+k+'" data-key="'+esc(value)+'" class="'+cls+'">'+esc(label)+'</button>';
 const limit=20;
 let report,skills=[],byId=new Map(),bySkill=new Map(),prefs=new Map(),offset=0,jobRunning=false,online=false,error='',message='';
 const initial=()=>({query:'',agent:'',action:'',status:'',kind:'',source:'',codex:'',choice:'',flag:''});
 let filters=initial();
 const active=()=>state.view==='governance';
 const problems=s=>list(s.requires).filter(x=>!x.optional&&x.available!==true);
 const neighbors=s=>bySkill.get(s.id)||[];
 const pending=s=>!s.advice?.ignored&&!s.preference&&!prefs.has(s.id);
 const candidate=s=>{
  const a=s.advice||{};
  const intent=a.assessment?.intent||(a.optional_entry?'optional':a.retention||a.action);
  return pending(s)&&['replace','archive','remove','combine','optional'].includes(intent);
 };
 const needsAssets=s=>pending(s)&&s.advice?.assessment?.asset_review===true;
 function install(result){
  if(!Array.isArray(result?.skills)||!result.summary||result.skills.some(s=>!s?.id||!s.name))throw Error(uiText('核查报告缺少技能清单或汇总。', 'The report is missing a skill list or summary.'));
  report=result;
  skills=result.skills;
  byId=new Map(skills.map(s=>[s.id,s]));
  bySkill=new Map(skills.map(s=>[s.id,[]]));
  for(const r of list(result.relations)){
   bySkill.get(r.left)?.push(r);
   bySkill.get(r.right)?.push(r);
  }
  for(const [id,d] of prefs){
   if(!d.hash||byId.get(id)?.hash!==d.hash)prefs.delete(id);
  }
  filters=initial();
  offset=0;
 }
 function summary(){
  const m=report.summary;
  const historical=report.mode==='snapshot';
  const metric=(label,value,sub,symbol)=>'<section class="metric"><div class="between">'+label+'<span class="badge">'+icon(symbol)+'</span></div><strong>'+value+'</strong><small>'+sub+'</small></section>';
  return '<div class="metrics">'+
   metric(report.mode==='directory'?uiText('独立目录', 'Standalone directory'):uiText('中央库', 'Central library'),count(m.total),uiText('Git 已绑定 '+count(m.git)+' 项',count(m.git)+' linked to Git')+
    (m.central_only?uiText(' · 未部署 '+count(m.central_only), ' · '+count(m.central_only)+' undeployed'):''),'layers')+
   metric(uiText('部署记录', 'Deployments'),count(m.deployments),agentCount(m.agents)+' · '+pathCount(m.paths),'agent')+
   metric(uiText('Codex 已关联', 'Linked to Codex'),historical?'—':count(m.linked),historical?uiText('备份不含实时状态', 'Live status unavailable in backups'):uiText('以入口与开关为准', 'Based on entries and settings'),'route')+
   metric(uiText('部署冲突', 'Deployment conflicts'),historical?'—':count(m.conflicts),uiText('共享路径 '+count(m.shared_paths)+' 条',quantity(m.shared_paths,' 条共享路径','shared path')),'origins')+'</div>';
 }
 function matrix(){
  const entries=list(report.matrix);
  const apps=list(report.applications);
  if(!entries.length&&!apps.length)return '';
  return '<details class="panel govMatrix" id="govMatrix"><summary>'+uiText('Agent 部署明细 · '+entries.length+' 个登记标识','Agent deployments · '+agentCount(entries.length))+
   (apps.length?' · '+uiText(apps.length+' 个应用自带入口','Bundled entries '+apps.length):'')+'</summary>'+
   (apps.length?'<p>'+uiText('应用自带入口独立统计，不计入中央库。', 'Bundled entries are counted separately from the central library.')+'</p>'+lines(apps.map(a=>a.provider+' · '+a.name+' '+a.version+' · '+a.path)):'')+
   '<p>'+uiText('点击标识筛选清单。共享目录可能影响其他客户端，同一路径在各标识下分别计数。', 'Select an agent to filter the list. A shared directory can affect other clients. A shared path counts once per agent.')+'</p>'+
   entries.map(m=>'<div class="govMatrixRow">'+control(agentName(m.agent),'agent',m.agent,'plain')+
    '<span>'+quantity(list(m.ids).length,' 项技能','skill')+'</span><span>'+quantity(m.deployments,' 条登记','record')+'</span>'+
    '<span>'+pathCount(m.paths)+uiText('，含共享 '+count(m.shared_paths)+' 条',' · '+count(m.shared_paths)+' shared')+'</span>'+
    '<small>'+Object.entries(m.states||{}).map(([k,v])=>esc(text(deployment,k))+' '+count(v)).join(' · ')+'</small></div>').join('')+
   '</details>';
 }

 function shortcutButtons(){
  const counts=Object.entries(report.summary.actions||{}).filter(([,n])=>n>0);
  const buttons=[];
  for(const [key,label,match] of [['candidates',uiText('精简候选', 'Cleanup candidates'),candidate],['assets',uiText('优先复核附件', 'Review assets first'),needsAssets]]){
   const n=skills.filter(match).length;
   if(n)buttons.push(control(label+' '+count(n),'flag',key,'plain'));
  }
  for(const [k,n] of counts)buttons.push(control(text(action,k)+' '+count(n),'focus',k,'plain'));
  return buttons.join('');
 }
 function highlights(){
  const pairs=list(report.relations).filter(r=>r.review_together||r.combination);
  const m=report.summary;
  const chosen=pairs.filter(r=>r.combination).length;
  const shortcuts='<div class="govShortcuts wrap">'+shortcutButtons()+'</div>';
  if(!pairs.length)return shortcuts;
  return shortcuts+'<details class="panel govMatrix" id="govPairs"><summary>'+
   uiText('联合评审 · '+count(pairs.length)+' 组，其中 '+count(chosen)+' 组可考虑共用入口',
    'Review together · '+pairCount(pairs.length)+' · '+count(chosen)+' eligible for a shared entry')+
   '</summary><p>'+uiText('共比较 '+count(m.pairs)+' 对。这里只列需一起核对的关系，普通文字重叠可在技能详情查看。',
    'Compared '+pairCount(m.pairs)+'. Only pairs that need joint review appear here. See skill details for other text overlaps.')+'</p>'+
   pairs.map(compare).join('')+'</details>';
 }
 function filterFields(){
  const agents=Array.from(new Set([...skills.flatMap(s=>list(s.agents)),...list(report.matrix).map(m=>m.agent)])).sort();
  const select=(k,label,options)=>'<select data-field="'+k+'" aria-label="'+label+'" id="gov'+k[0].toUpperCase()+k.slice(1)+'">'+opts(options,filters[k],label)+'</select>';
  return '<div class="filters govFilters">'+
   '<input type="search" id="govQuery" aria-label="'+uiText('搜索技能', 'Search skills')+'" placeholder="'+uiText('搜索技能、仓库或能力', 'Search skills, repos or capabilities')+'" value="'+esc(filters.query)+'">'+
   select('action',uiText('全部建议', 'All suggestions'),action)+select('source',uiText('所有来源', 'All sources'),origin)+select('status',uiText('上游状态', 'Upstream status'),upstream)+
   select('agent',uiText('登记 Agent', 'Agent'),Object.fromEntries(agents.map(a=>[a,agentName(a)])))+
   select('codex',uiText('Codex 状态', 'Codex status'),codex)+select('kind',uiText('功能关系', 'Relationships'),relation)+
   select('flag',uiText('特别关注', 'Focus areas'),{
    candidates:uiText('精简候选', 'Cleanup candidates'),
    assets:uiText('优先复核附件', 'Review assets first'),
    protected:uiText('依赖保护', 'Protected'),
    missing:uiText('依赖待核实', 'Unverified dependencies'),
    combine:uiText('可共用入口', 'Can share an entry'),
    review:uiText('一起审阅', 'Review together'),
    optional:uiText('简化展示入口', 'Optional display entry'),
    changed:uiText('新版新增宿主依赖', 'New host requirements'),
    warning:uiText('存在提醒', 'Warnings'),
    undeployed:uiText('未登记部署', 'No deployments')
   })+
   select('choice',uiText('我的偏好', 'My choices'),decisions)+control(uiText('重置筛选', 'Reset filters'),'reset','','plain')+'</div>';
 }
 function matches(s){
  const f=filters,a=s.advice?.assessment;
  if(f.query.trim()&&![s.name,s.description,s.id,s.repo,s.path,s.upstream?.repo,...list(s.capabilities),...list(s.advice?.reasons),
   a?.why,a?.successor?.answer,...list(a?.successor?.targets).flatMap(t=>[t.name,t.reference]),
   ...list(a?.losses).flatMap(loss=>[loss.path,loss.text]),
   ...list(s.candidates).map(x=>x.repo),
   ...(uiEnglish?[a?.why,a?.successor?.answer,...list(s.advice?.reasons),...list(a?.losses).map(loss=>loss.text)].map(explainMessage):[])
  ].join(' ').toLowerCase().includes(f.query.trim().toLowerCase()))return false;
  if(f.agent&&!list(s.agents).includes(f.agent)||f.action&&f.action!==s.advice?.action||f.codex&&f.codex!==s.codex||
     f.kind&&(f.kind==='independent'?(!s.readable||neighbors(s).length>0||report.summary.readable>512):
      !neighbors(s).some(r=>r.kind===f.kind))||f.source&&f.source!==s.source_type||
     f.status&&f.status!==(s.upstream?.status||'unknown')||f.choice&&f.choice!==(prefs.get(s.id)?.value||'none'))return false;
  if(f.flag==='candidates')return candidate(s);
  if(f.flag==='assets')return needsAssets(s);
  if(f.flag==='protected')return s.protected;
  if(f.flag==='optional')return s.advice?.optional_entry;
  if(f.flag==='changed')return s.upstream?.host_requirements?.length;
  if(f.flag==='missing')return problems(s).length>0;
  if(f.flag==='combine')return neighbors(s).some(r=>r.combination);
  if(f.flag==='review')return neighbors(s).some(r=>r.review_together);
  if(f.flag==='warning')return list(s.warnings).length>0;
  if(f.flag==='undeployed')return !list(s.deployments).length;
  return true;
 }
 function row(s){
  const value=prefs.get(s.id)?.value;
  const problem=problems(s).length;
  const data=s.advice||{};
  return '<article class="govLine"><div><button class="plain code" data-gov-open="'+esc(s.id)+'" '+(jobRunning?'disabled':'')+'>'+esc(s.name)+'</button>'+
   '<small>'+esc(text(origin,s.source_type))+' · '+esc(s.repo||s.upstream?.repo||uiText('未登记仓库', 'No repository linked'))+'</small></div>'+
   '<div>'+pill(upstream,s.upstream?.status||'unknown')+'<small>'+uiText(count(list(s.agents).length)+' 个登记标识',agentCount(list(s.agents).length))+' · Codex '+esc(text(codex,s.codex))+'</small></div>'+
   '<div class="govReason"><div class="wrap">'+pill(action,data.action||'review')+
    (s.composition_role?chip('blue',compositionRoles[s.composition_role]):s.protected?chip('blue',uiText('依赖保护', 'Protected')):'')+
    (data.assessment?.asset_review?chip('gold',uiText('优先复核附件', 'Review assets first')):'')+
    (data.optional_entry?chip('blue',uiText('可简化展示入口', 'Optional display entry')):'')+
    (problem?chip('gold',uiText(problem+' 项依赖待核实','Unverified dependencies · '+problem)):'')+(value?chip('gray',decisions[value]):'')+'</div>'+
    '<small>'+esc(explainMessage(data.assessment?.why||data.reasons?.[0]||s.warnings?.[0])||uiText('查看详情核对依据', 'Open the details to review the evidence'))+'</small></div>'+
   '<div>'+pairCount(neighbors(s).length)+'<small>'+quantity(list(s.requires).length,' 项依赖','dep.','deps.')+'</small></div></article>';
 }
 function rows(){
  const subset=skills.filter(matches);
  if(offset>=subset.length)offset=0;
  $('#govRows').innerHTML=subset.length?
   '<div class="govLine govHead"><span>'+uiText('技能与来源', 'Skill and source')+'</span><span>'+uiText('上游与部署', 'Upstream and deployment')+'</span><span>'+uiText('建议与依据', 'Recommendation and evidence')+'</span><span>'+uiText('关系', 'Relations')+'</span></div>'+
   subset.slice(offset,offset+limit).map(row).join('')+
   '<div class="pager"><small aria-live="polite">'+
    uiText('共 '+subset.length+' 项 · 第 ',quantity(subset.length,'','skill')+' · Page ')+(1+offset/limit)+' / '+Math.ceil(subset.length/limit)+
    uiText(' 页', '')+'</small><div class="row">'+
   '<button data-gov="prev" '+(!offset?'disabled':'')+'>'+uiText('上一页', 'Previous')+'</button><button data-gov="next" '+(offset+limit>=subset.length?'disabled':'')+'>'+uiText('下一页', 'Next')+'</button></div></div>':
   empty('layers',skills.length?uiText('没有符合条件的技能', 'No matching skills'):uiText('当前库没有技能', 'This library is empty'),skills.length?uiText('试试其他关键词或重置筛选。', 'Try another search or reset the filters.'):uiText('未找到可以核对的技能。', 'No skills to review.'));
 }
 function draw(){
  if(!active())return;
  const disabled=jobRunning?' disabled':'';
  const header='<button data-gov="local" class="primary"'+disabled+'>'+icon('refresh')+uiText('本地分析', 'Scan locally')+'</button>'+
   '<button data-gov="online"'+disabled+'>'+uiText('联网核验', 'Verify online')+'</button>';
  page.innerHTML='<div id="governance">'+title(uiText('技能治理', 'Skill Governance'),uiText('只读核查来源、部署和功能重叠。所有建议均需人工判断。', 'Review sources, deployments and overlapping skills. Scans are read-only. You decide which changes to make.'),header)+
   '<div role="status" id="govStatus">'+(error?'<p class="callout gold">'+esc(error)+(report?uiText(' 仍显示上次成功报告。', ' The last successful report is still shown.'):'')+'</p>':'')+
    (jobRunning?'<div class="callout">'+esc(message)+(report?uiText(' · 下方为上次成功报告', ' · The previous report is shown below'):'')+'</div>':'')+'</div>'+
   (report?'<div class="govContext wrap">'+chip('blue',({snapshot:uiText('历史备份', 'Backup'),directory:uiText('独立目录', 'Standalone directory'),live:uiText('本机中央库', 'Local central library')})[report.mode]||uiText('未知模式', 'Unknown mode'))+
    chip('gray',online?uiText('联网核验结果', 'Online verification'):uiText('本地分析结果', 'Local scan'))+
    '<small>'+(report.mode==='snapshot'?uiText('备份只含登记记录，不能代表当前 Codex 可见状态。', 'This backup contains registrations only. It cannot show what Codex can access now.'):uiText('部署记录可共享路径。登记 Agent 与 Codex 当前可见状态分别统计。', 'Deployments can share paths. Agent registrations and current Codex visibility are counted separately.'))+'</small></div>'+
    summary()+highlights()+matrix()+(report.warnings?.length?'<details class="callout gold"><summary>'+uiText('核查提醒 · '+report.warnings.length+' 项','Scan warnings · '+report.warnings.length)+'</summary>'+messages(report.warnings)+'</details>':'')+
    '<section class="panel flush govCard"><div class="govTools"><div class="panelhead"><div><h2>'+uiText('逐项清单', 'Skill inventory')+'</h2><small>'+uiText('点击技能名查看详情 · 发现 '+count(list(report.relations).length)+' 组关系','Select a skill for details · '+pairCount(list(report.relations).length)+' found')+'</small></div>'+
     '<div class="wrap">'+control(uiText('导出报告', 'Export report'),'download')+control(uiText('导入偏好', 'Import choices'),'read')+control(uiText('导出偏好', 'Export choices'),'save')+
     '<input id="govFile" type="file" accept=".json,application/json" hidden></div></div>'+filterFields()+
     '<small>'+uiText('偏好仅在本页生效。标记后不再计入精简与附件候选，可在「我的偏好」中找回。导出报告含本地路径，请妥善保管。', 'Choices apply only to this page. Find marked skills under My choices instead of the cleanup and asset review lists. Keep exported reports private. They contain local paths.')+'</small></div>'+
     '<div id="govRows"></div></section>':'')+'</div>';
  const root=$('#governance');
  root.onclick=event=>handle(event);
  if(!report)return;
  root.onchange=e=>{
   const field=e.target.dataset.field;
   if(!field)return;
   filters[field]=e.target.value;
   // A marked item cannot simultaneously be a pending candidate.
   if(['candidates','assets'].includes(filters.flag)&&['keep','ignore'].includes(filters.choice)){
    if(field==='choice')filters.flag=$('#govFlag').value='';
    else filters.choice=$('#govChoice').value='';
   }
   offset=0;rows();
  };
  $('#govQuery').oninput=e=>{filters.query=e.target.value;offset=0;rows()};
  $('#govFile').onchange=e=>readPrefs(e.target);
  rows();
 }
 function compare(r){
  const name=id=>byId.get(id)?.name||id;
  const pilot=r.combination&&report.mode==='live'&&!info.governance_only&&info.backend==='manager'&&
   [name(r.left),name(r.right)].sort().join(',')==='ponytail-audit,ponytail-review';
  const side=k=>{
   const id=r[k];
   return '<div class="govSide">'+control(name(id),'visit',id,'plain')+
    '<small>'+uiText('被对方覆盖 ', 'Covered by the other skill ')+percent(r.coverage?.[k])+'</small>'+
    '<small>'+uiText('独有章节或文件', 'Unique sections or files')+'</small>'+ (lines(r.unique?.[k])||'<p>'+uiText('未检出', 'None detected')+'</p>')+'</div>';
  };
  return '<details class="govCompare"><summary>'+pill(relation,r.kind)+' '+esc(name(r.left))+' / '+esc(name(r.right))+
   (r.combination?uiText(' · 建议共用入口', ' · Consider a shared entry'):r.review_together?uiText(' · 建议一起审阅', ' · Review together'):'')+'</summary>'+
   '<p>'+uiText('相似度 ', 'Similarity ')+percent(r.score)+uiText(' · 覆盖率按有序词对计算，不能证明能力等价。', ' · Coverage measures ordered word pairs. It cannot establish equivalent capabilities.')+'</p>'+
   (r.covers?'<p>'+uiText('完整正文覆盖方 ', 'Includes the full guide of the other skill · ')+esc(name(r.covers))+'</p>':'')+
   '<div class="govSides">'+side('left')+side('right')+'</div>'+messages([...new Set([...list(r.evidence),...list(r.review_reasons)])])+
   (pilot?control(uiText('到组合管理查看方案', 'View plan in Compositions'),'compose'):'')+'</details>';
 }
 function provenance(v){
  const location=[v.repo,v.path,v.branch,v.revision].filter(Boolean).join(' · ');
  const changes=[
     [uiText('上游缺少', 'Missing upstream'),v.missing_assets],
     [uiText('新增文件', 'Added files'),v.added_assets],
     [uiText('内容变化', 'Content changes'),v.changed_assets],
     [uiText('权限变化', 'Permission changes'),v.mode_changes],
     [uiText('新版新增宿主依赖', 'New host requirements'),v.host_requirements],
     [uiText('与撤下前目录不同', 'Changes since removal'),v.prior_differences]];
  return '<div class="govEntry">'+pill(upstream,v.status||'unknown')+
   (v.confidence?' '+chip('gray',text(confidence,v.confidence)):'')+' '+esc(location)+
   (typeof v.tree_equal==='boolean'?'<p>'+uiText('目录比对 · ', 'Folder comparison · ')+(v.tree_equal?uiText('一致', 'Match'):uiText('未确认一致', 'Match unconfirmed'))+'</p>':'')+
   (typeof v.prior_tree_equal==='boolean'?'<p>'+uiText('撤下前目录 · ', 'Last folder before removal · ')+(v.prior_tree_equal?uiText('一致', 'Match'):uiText('有差异', 'Differences found'))+'</p>':'')+
   (v.merged_into?'<p>'+uiText('并入 ', 'Merged into ')+esc(v.merged_into)+' · '+esc(v.reference)+'</p>':'')+messages(v.evidence)+
   changes.filter(([,a])=>list(a).length).map(([label,a])=>'<details><summary>'+label+' · '+a.length+'</summary>'+lines(a)+'</details>').join('')+
   '</div>';
 }
 function explain(root,s){
  const a=s.advice.assessment;
  const add=(parent,tag,value='')=>{
   const node=document.createElement(tag);
   node.textContent=value;
   parent.append(node);
   return node;
  };
  const question=(title,answer)=>{
   const block=add(root,'section');
   add(block,'h3',title);
   if(answer)add(block,'p',answer);
   return block;
  };
  question(uiText('为什么这样建议', 'Why this recommendation?'),explainMessage(a.why||s.advice.reasons?.[0])||uiText('依据待核实。', 'The evidence needs verification.'));
  const successor=question(uiText('由谁承接', 'What could take over?'),explainMessage(a.successor?.answer)||uiText('承接情况待核实。', 'A replacement has yet to be verified.'));
  for(const t of list(a.successor?.targets)){
   const row=add(successor,'div');
   const target=byId.get(t.id);
   if(target&&target.id!==s.id){
    const button=add(row,'button',target.name);
    button.className='plain';
    button.dataset.gov='visit';
    button.dataset.key=target.id;
   }else if(t.name)add(row,'span',t.name);
   if(t.reference)add(row,'code',t.reference);
  }
  const losses=list(a.losses);
  const risks=question(uiText('可能失去什么', 'What could be lost?'),losses.length?'':uiText('报告未列出具体损失，仍需核对实际用途。', 'The report lists no specific losses. Verify actual use before making changes.'));
  if(a.asset_review)add(risks,'strong',a.intent==='archive'?uiText('归档前先核对附件', 'Review assets before archiving'):uiText('优先复核附件', 'Review assets first'));
  let items;
  losses.forEach((loss,i)=>{
   if(!i)items=add(risks,'ul');
   if(i===3){
    const more=add(risks,'details');
    add(more,'summary',uiText('另有 '+(losses.length-i)+' 项', (losses.length-i)+' more'));
    items=add(more,'ul');
   }
   const line=Number.isInteger(loss.line)&&loss.line>0?':'+loss.line:'';
   const item=add(items,'li',explainMessage(loss.text));
   if(loss.path)add(item,'code',loss.path+line);
  });
 }
 function detail(id,trail=[]){
  const s=byId.get(id);
  if(!s)return;
  const a=s.advice||{},u=s.upstream||{},pref=prefs.get(id);
  const choice=(value,label)=>'<button data-gov="prefer" data-key="'+value+'" aria-pressed="'+(pref?.value===value)+'" '+
   (!s.hash||(!value&&!pref)?'disabled':'')+'>'+label+'</button>';
  const deps=list(s.requires).map(d=>'<div class="govEntry">'+chip(d.available===true?'':d.optional?'gray':'gold',d.optional?uiText('可选', 'Optional'):d.available===true?uiText('已定位', 'Found'):uiText('待核实', 'Unverified'))+
   ' '+esc(d.target)+'<p>'+esc(explainMessage(d.evidence))+'</p></div>').join('');
  const deployments=list(s.deployments).map(d=>'<div class="govEntry">'+pill(deployment,d.status)+' '+esc(agentName(d.agent))+
   (d.application?uiText(' · 所属应用 ', ' · App ')+esc(d.application):'')+
   '<p>'+esc(d.path)+(d.target?' → '+esc(d.target):'')+'</p>'+
   (d.shared_with?.length?'<small>'+uiText('同一路径还用于 ', 'Also shared with ')+esc(d.shared_with.join(uiJoin))+'</small>':'')+'</div>').join('');
  const related=neighbors(s);
  const sizes=s.counts;
  const usage=s.usage;
  const previous=byId.get(trail.at(-1));
  modal(s.name,'<div class="govDetail"><div class="wrap">'+
   (previous?control(uiText('返回 ', 'Back to ')+previous.name,'back','','plain'):'')+
   pill(action,a.action||'review')+pill(codex,s.codex||'unknown','Codex ')+(s.protected?chip('blue',uiText('依赖保护', 'Protected')):'')+'</div>'+
   (a.assessment?'<div class="govAssessment"></div>':'')+
   (s.description?'<p>'+esc(s.description)+'</p>':'')+
   part(uiText('建议依据', 'Evidence'),(a.retention?'<p>'+uiText('保留建议 · ', 'Retention · ')+esc(text(action,a.retention))+'</p>':'')+
    (a.retention==='replace'?'<p>'+(a.ready?uiText('主技能资料已核实，请确认各 Agent 的实际入口。', 'Parent skill files verified. Check the entry each agent actually uses.'):uiText('主技能承接条件待核实，请先检查风险。', 'Check the risks before relying on the parent skill.'))+'</p>':'')+
    messages(a.reasons)+(a.peers?.length?'<p>'+uiText('关联技能 ', 'Related skills · ')+esc(a.peers.join(uiJoin))+'</p>':''))+
   part(uiText('风险与提醒', 'Risks and warnings'),messages([...new Set([...list(a.risks),...list(s.warnings)])]))+
   part(uiText('我的偏好', 'My choices'),'<div class="wrap">'+choice('keep',uiText('标记保留', 'Mark as kept'))+choice('ignore',uiText('忽略建议', 'Ignore suggestion'))+choice('',uiText('清除偏好', 'Clear choice'))+'</div>'+
    '<small>'+(s.hash?uiText('偏好与当前内容指纹绑定，不修改原建议或部署。', 'Your choice applies to this version only. Recommendations and deployments stay unchanged.'):uiText('缺少有效内容指纹，无法记录偏好。', 'No valid content hash. Your choice cannot be recorded.'))+'</small>')+
   part(uiText('使用记录', 'Usage history'),usage?
     '<p>'+uiText('引擎选中 ', 'Engine selections ')+count(usage.selections)+uiText(' 次 · 关键任务 ', ' · Critical tasks ')+count(usage.critical)+
     uiText(' · 正面反馈 ', ' · Positive ')+count(usage.positive)+uiText(' · 负面反馈 ', ' · Negative ')+count(usage.negative)+'</p><small>'+
     uiText('不含未经过引擎的原生调用。', 'Excludes native calls that bypass the engine.')+'</small>':'<p>'+uiText('没有可用的引擎记录，无法据此判断是否闲置。', 'No engine records are available. Usage is unknown.')+'</p>')+
   part(uiText('功能关系 · ', 'Relationships · ')+related.length,related.map(compare).join(''))+
   part(uiText('能力与依赖', 'Capabilities and dependencies'),lines(s.capabilities)+(s.required_by?.length?'<p>'+uiText('被以下技能依赖 ', 'Required by ')+esc(s.required_by.join(uiJoin))+'</p>':'')+deps+
    (sizes?'<p>'+uiText('文件 ', 'Files ')+count(sizes.files)+' · Markdown '+count(sizes.markdown)+uiText(' · 脚本 ', ' · Scripts ')+count(sizes.scripts)+uiText(' · 参考 ', ' · References ')+count(sizes.references)+'</p>':'')+
    (s.assets?.length?'<details><summary>'+uiText('查看配套文件 · ', 'Supporting files · ')+s.assets.length+'</summary>'+lines(s.assets)+'</details>':''))+
   part(uiText('来源与版本', 'Source and version'),deflist([
     [uiText('来源类型', 'Source type'),text(origin,s.source_type)],
     [uiText('库内目录', 'Library path'),s.central||s.directory||'—'],
     [uiText('登记仓库', 'Repository'),s.repo||'—'],
     [uiText('子目录', 'Subdirectory'),s.path||'—'],
     [uiText('分支', 'Branch'),s.branch||uiText('默认', 'Default')],
     [uiText('当前提交', 'Commit'),s.revision||'—'],
     [uiText('登记的远端提交', 'Remote commit'),s.remote_revision||'—'],
     [uiText('上次检查', 'Last check'),s.last_check_failed?uiText('检查失败', 'Check failed'):s.last_checked_at||uiText('未记录', 'No record')],
     [uiText('更新状态', 'Update status'),s.update_status||uiText('未知', 'Unknown')],
     ['ID',s.id]])+
    provenance(u)+list(u.history).map(provenance).join('')+
    lines(list(s.candidates).map(x=>[text(sourceKinds,x.kind),x.repo,x.path,x.branch,x.revision,explainMessage(x.evidence)].filter(Boolean).join(' · '))))+
   part(uiText('Agent 部署', 'Agent deployments'),'<p>Codex '+esc(text(codex,s.codex))+'</p>'+lines(list(s.codex_links).map(x=>x.path+' → '+x.target))+
     (s.shared_agents?.length?'<p>'+uiText('通过共享目录可能可见 · ', 'May be visible via a shared directory · ')+esc(s.shared_agents.map(agentName).join(uiJoin))+'</p>':'')+
     (deployments||'<p>'+uiText('没有部署记录。', 'No deployments recorded.')+'</p>'))+'</div>');
  if(a.assessment)explain(dialog.querySelector('.govAssessment'),s);
  dialog.scrollTop=0;
  dialog.querySelector('.govDetail').onclick=e=>handle(e,id,trail);
 }
 function download(name,value){
  const link=document.createElement('a');
  const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));
  link.href=url;link.download='skill-engine-'+name+'.json';link.click();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
 }
 function refreshDecisions(){
  $('#governance .govShortcuts').innerHTML=shortcutButtons();
  rows();
 }
 async function readPrefs(input){
  const file=input.files[0];
  if(!file)return;
  input.value='';
  try{
   if(file.size>2*1024*1024)throw Error();
   const data=JSON.parse(await file.text());
   if(data?.schema!==1||!data.decisions||typeof data.decisions!=='object'||Array.isArray(data.decisions))throw Error();
   const incoming=Object.entries(data.decisions);
   const valid=incoming.filter(([id,d])=>d?.hash&&byId.get(id)?.hash===d.hash&&['keep','ignore'].includes(d.value));
   for(const [id,d] of valid)prefs.set(id,{hash:d.hash,value:d.value});
   if(active()&&input.isConnected)refreshDecisions();
   note(uiText('已合并 '+valid.length+' 项偏好，跳过 '+(incoming.length-valid.length)+' 项。',
    'Imported '+valid.length+' · Skipped '+(incoming.length-valid.length)));
  }catch{note(uiText('未读入偏好。请选择 2 MB 以内的版本 1 JSON 文件。', 'Could not import choices. Choose a version 1 JSON file up to 2 MB.'))}
 }
 function handle(e,id,trail){
  const open=e.target.closest('[data-gov-open]');
  if(open){detail(open.dataset.govOpen);return}
  const b=e.target.closest('[data-gov]');
  if(!b)return;
  const k=b.dataset.key;
  switch(b.dataset.gov){
   case 'compose':if(dialog.open)dialog.close();navigate('composition');break;
   case 'local':scan(false);break;
   case 'online':
    modal(uiText('联网核验上游', 'Verify upstream sources online'),'<p>'+uiText('将向 GitHub 请求报告所需的仓库与版本信息。远端会收到仓库路径。核验只读，不会应用更新。', 'This read-only check sends repository paths to GitHub to request repository and version details. It will not apply updates.')+'</p><div class="btns">'+
     btn('ok',uiText('取消', 'Cancel'))+'<button id="govConfirm" class="primary">'+uiText('开始核验', 'Start verification')+'</button></div>');
    $('#govConfirm').onclick=()=>{dialog.close();scan(true)};
    break;
   case 'download':download('governance',report);break;
   case 'read':$('#govFile').click();break;
   case 'save':download('preferences',{schema:1,decisions:Object.fromEntries(prefs)});break;
   case 'reset':filters=initial();offset=0;draw();break;
   case 'focus':filters=initial();filters.action=k;offset=0;draw();$('#govAction').focus();break;
   case 'flag':filters=initial();filters.flag=k;offset=0;draw();$('#govFlag').focus();break;
   case 'agent':filters=initial();filters.agent=k;offset=0;draw();$('#govAgent').focus();break;
   case 'next':offset+=limit;rows();$('#govRows').scrollIntoView();break;
   case 'prev':offset=Math.max(0,offset-limit);rows();$('#govRows').scrollIntoView();break;
   case 'visit':detail(k,id?[...trail,id]:[]);break;
   case 'back':detail(trail.at(-1),trail.slice(0,-1));break;
   case 'prefer':{
    const hash=byId.get(id)?.hash;
    if(!hash)return;
    if(k)prefs.set(id,{hash,value:k});
    else prefs.delete(id);
    refreshDecisions();detail(id,trail);
    break;
   }
  }
 }
 async function scan(remote){
  if(jobRunning)return;
  jobRunning=true;error='';message=remote?uiText('正在核验上游…', 'Checking upstream sources…'):uiText('正在扫描本地技能…', 'Scanning local skills…');draw();
  try{
   const {job}=await api('governance_start',{online:remote});
   if(!job)throw Error(uiText('无法创建分析任务。', 'Could not start the scan.'));
   for(;;){
    const result=await api('governance_status',{job});
    if(result.state==='done'){
     install(result.report);
     online=remote;
     break;
    }
    if(result.state!=='running')throw Error(explainMessage(result.message)||uiText('本次分析未能完成。', 'The scan could not finish.'));
    message=explainMessage(result.message)||message;
    if(active()&&$('#govStatus .callout'))$('#govStatus .callout').textContent=message+(report?uiText(' · 下方为上次成功报告', ' · The previous report is shown below'):'');
    await new Promise(resolve=>setTimeout(resolve,800));
   }
  }catch(e){error=e.message||uiText('本次分析未能完成。', 'The scan could not finish.')}
  finally{jobRunning=false;draw()}
 }
 function show(){
  if(!report&&!jobRunning&&!error)scan(false);
  else draw();
 }
 function invalidate(){report=null;error=''}
 return {show,invalidate,hasPreferences:()=>prefs.size>0};
})();
