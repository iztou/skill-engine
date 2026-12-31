'use strict';
const $ = s => document.querySelector(s);
const page = $('#page'), dialog = $('#dialog');
const token = location.hash.slice(1) || sessionStorage.getItem('session') || '';
const previousView = history.state?.view;
history.replaceState(null, '', '/');
sessionStorage.setItem('session', token);
const esc = val => String(val ?? '').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icons={
 home:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 agent:'M5 6h14a2 2 0 012 2v10a2 2 0 01-2 2H5a2 2 0 01-2-2V8a2 2 0 012-2M12 6V2M9 12v2M15 12v2M1 11v4M23 11v4',
 layers:'m12 2 10 5-10 5L2 7zM2 12l10 5 10-5M2 17l10 5 10-5',
 origins:'M3 5h7l2 3h9v12H3zM7 12h10M7 16h7',
 logs:'M5 3h14v18H5zM9 8h6M9 12h6M9 16h4',
 insights:'M3 12h5l3-8 4 16 3-8h4',
 chart:'M4 3v17h17M9 15v-4M14 15V6M19 15V9',
 debug:'M14 4h6v6M20 4l-8 8M20 14v4a2 2 0 01-2 2H6a2 2 0 01-2-2V6a2 2 0 012-2h4',
 target:'M21 12a9 9 0 11-9-9M17 12a5 5 0 11-5-5M12 12l9-9M17 3v4h4',
 time:'M21 12a9 9 0 11-18 0 9 9 0 0118 0M12 7v5l3 2',
 refresh:'M20 6v5h-5M4 18v-5h5M20 11a8 8 0 00-15-3M4 13a8 8 0 0015 3',
 arrow:'M4 12h16m-6-6 6 6-6 6', plus:'M12 5v14M5 12h14',close:'M6 6l12 12M18 6 6 18',
 pulse:'M2 12h5l3-8 4 16 3-8h5',route:'M3 6a3 3 0 106 0 3 3 0 10-6 0M15 18a3 3 0 106 0 3 3 0 10-6 0M9 6h7a3 3 0 010 6H8a3 3 0 000 6h7',
 play:'M6 4v16l14-8z',copy:'M8 8h12v13H8zM15 5V3H4v13h1'
};
const icon=(k,n=17)=>'<svg width="'+n+'" height="'+n+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="'+icons[k]+'"/></svg>';
icons.hybrid=icons.route;
icons.evaluation=icons.target;
icons.governance='M4 3h16v18H4zM8 8h8M8 12h3m-3 4h3M13 15l2 2 3-5';
icons.composition='M3 3h5v5H3zM3 16h5v5H3zM16 9h6v6h-6zM8 5.5h1a3 3 0 013 3v7a3 3 0 01-3 3H8M12 12h4';
const labels={
 home:uiText('工作概览', 'Overview'),
 agent:uiText('Agent 接入', 'Agent Setup'),
 layers:uiText('技能策略', 'Skill Policies'),
 origins:uiText('技能来源', 'Skill Sources'),
 governance:uiText('技能治理', 'Skill Governance'),
 composition:uiText('组合管理', 'Compositions'),
 logs:uiText('路由记录', 'Routing Log'),
 chart:uiText('使用统计', 'Usage'),
 hybrid:uiText('混合路由', 'Hybrid Routing'),
 evaluation:uiText('任务评价', 'Task Evaluation'),
 insights:uiText('运行与优化', 'Runtime & Tuning'),
 debug:uiText('检索调试', 'Routing Debugger')
};
const decisions={
 select:uiText('按需命中', 'On demand'),
 resident:uiText('常驻命中', 'Resident'),
 none:uiText('未命中', 'No match'),
 ambiguous:uiText('待消歧', 'Ambiguous'),
 blocked:uiText('已拦截', 'Blocked')
};
const modes={inherit:uiText('继承默认', 'Inherit'),resident:uiText('常驻', 'Resident'),on_demand:uiText('按需', 'On demand'),disabled:uiText('禁用', 'Disabled')}, stateLabels={...modes,unknown:uiText('待核对', 'Needs review')};
const sources={
 debug:uiText('控制台调试', 'Console debug'),
 cli:'CLI',
 hook:'Hook',
 desktop:uiText('Codex 桌面 Hook', 'Codex desktop hook'),
 mcp:'MCP',
 proxy:uiText('模型代理', 'Model proxy'),
 http:'HTTP'
};
const reasons={
 semantic_policy_conflict:uiText('原任务受限，已阻止语义替代', 'The original task is restricted. Semantic fallback is blocked.'),
 implementation_changed:uiText('实现已更新，等待核对', 'Implementation updated. Review required.'),
 implementation_missing:uiText('实现已移走或删除', 'Implementation moved or deleted'),
 implementation_disabled:uiText('该实现已禁用', 'Implementation disabled'),
 implementation_invalid:uiText('无法验证实现', 'Unable to verify this implementation'),
 implementation_inactive:uiText('实现已停用', 'Implementation inactive'),
 implementation_unavailable:uiText('目标实现缺少运行能力', 'Missing runtime capabilities'),
 implementation_ambiguous:uiText('暂时无法确定唯一实现', 'No unique implementation yet'),
 exact:uiText('名称或 ID 精确匹配', 'Exact name or ID'),
 intent:uiText('明确的任务意图', 'Clear task intent'),
 semantic:uiText('语义相似度与分差达标', 'Semantic score and margin meet the thresholds'),
 weak_semantic:uiText('相似度不足，未自动选择', 'Similarity below the selection threshold'),
 weak_match:uiText('仅有弱关键词匹配', 'Weak keyword match'),
 multiple_candidates:uiText('多个意图或候选分差不足', 'Multiple intents or too small a score gap'),
 close_semantic:uiText('语义分数接近', 'Similar semantic scores'),
 agent_paused:uiText('此工作区已暂停该 Agent', 'Agent paused in this workspace'),
 no_match:uiText('没有找到相关技能', 'No relevant skill found'),
 policy_disabled:uiText('工作区策略已禁用', 'Disabled by workspace policy'),
 codex_disabled:uiText('Codex 用户配置已关闭', 'Disabled in Codex settings'),
 translation:uiText('翻译任务，跳过检索', 'Translation task. Retrieval skipped.'),
 negated:uiText('任务已被明确排除', 'Explicitly excluded task'),
 formatting:uiText('纯格式化任务', 'Formatting only'),
 observed_link:uiText('检测到部署链接', 'Deployment link detected'),
 library:uiText('已收录，未检测到部署', 'Indexed without a detected deployment'),
 opt_in_reference:uiText('仅作为按需资料读取', 'On-demand reference only'),
 policy:uiText('工作区策略', 'Workspace policy'),
 collision:uiText('同名路径冲突', 'Conflicting paths for this name'),
 self_reference:uiText('避免递归调用', 'Recursive call prevented'),
 invalid_config:uiText('配置解析失败', 'Could not parse the configuration'),
 inactive_library:uiText('中央库未启用', 'Central library disabled'),
 unverified:uiText('部署状态待核对', 'Deployment needs review'),
 invalid_source:uiText('来源路径异常', 'Invalid source path'),
 duplicate_name:uiText('同名来源未确定优先级', 'Set a priority for sources with the same name')
};
const names={
 codex:'Codex',
 pi:'Pi',
 claude_code:'Claude Code',
 kimi:'Kimi Code',
 deepseek_harness:'DeepSeek Harness',
 generic:uiText('通用 Agent', 'Generic Agent')
};
const agentName=a=>Object.hasOwn(names,a)?names[a]:a;
const state={grade:'',evidence:'',view:'home',traffic:'',feedback:'',basis:'full',loading:'',group:null,agent:'generic',filter:'',source:'',decision:'',days:7,offset:0,skill:'',q:'',mode:'',index:0,checked:new Set(),query:'',read:false,lexical:false};
if (Object.hasOwn(labels, previousView)) state.view = previousView;
languageSelect.onchange = () => {
 const preferences = governanceView.hasPreferences();
 if (preferences || state.query.trim()) {
  const warning = preferences
   ? uiText('切换语言将重新加载页面，清除当前任务和治理标记。如需保留，请先取消并导出偏好。继续切换？',
            'Changing the language reloads the page and clears your task and governance choices. Cancel to export your preferences first. Continue?')
   : uiText('切换语言将重新加载页面并清空调试任务。继续切换？',
            'Changing the language reloads this page and clears your debugger input. Continue?');
  if (!window.confirm(warning)) { languageSelect.value = uiLocale; return; }
 }
 // Rebuild all labels in one pass. Only the tab preference and page key
 // survive the reload. Never persist task text, form values or API results.
 sessionStorage.setItem('skill-engine.language', languageSelect.value);
 history.replaceState({view:state.view}, '', '/');
 location.reload();
};
let info, library, events=[], serial=0, timer, busy=false;
const text = (o,k)=>Object.hasOwn(o,k)?o[k]:k;
const opts=(o,selected,any)=> (any?'<option value="">'+esc(any)+'</option>':'') + Object.entries(o).map(([k,v])=>'<option value="'+esc(k)+'" '+(String(k)===String(selected)?'selected':'')+'>'+esc(v)+'</option>').join('');
const options=(id,o,val,any,label)=>'<select id="'+id+'" aria-label="'+label+'">'+opts(o,val,any)+'</select>';
const clients=()=>Object.fromEntries(info.clients.map(c=>[c.id,agentName(c.id)]));
const clientSelect=()=>options('client',clients(),state.agent,null,uiText('选择 Agent', 'Select agent'));
const filterSelect=()=>options('filter',clients(),state.filter,uiText('全部 Agent', 'All agents'),uiText('筛选 Agent', 'Filter by agent'));
const sourceSelect=()=>options('source',sources,state.source,uiText('全部来源', 'All sources'),uiText('请求来源', 'Request source'));
const daysSelect=()=>options('days',{1:uiText('今天', 'Today'),7:uiText('近 7 天', 'Last 7 days'),14:uiText('近 14 天', 'Last 14 days'),30:uiText('近 30 天', 'Last 30 days'),90:uiText('近 90 天', 'Last 90 days')},state.days,null,uiText('时间范围', 'Date range'));
const chip=(type,label)=>'<span class="chip '+esc(type)+'">'+esc(label)+'</span>';
const pageCount=(total,current)=>uiText('共 '+total+' 条 · 第 '+current+' 页','Total '+total+' · Page '+current);
const btn=(action,title,svg='',cls='',value='')=>'<button data-action="'+action+'" data-value="'+esc(value)+'" class="'+cls+'">'+(svg?icon(svg,16):'')+esc(title)+'</button>';
const go=(view,label,cls='plain')=>btn('go',label,'arrow',cls,view);
const title=(name,desc,buttons='')=>'<div class="title"><div><h1>'+name+'</h1><p>'+desc+'</p></div><div class="btns">'+buttons+'</div></div>';
const empty=(symbol,heading,detail,action='')=>'<div class="empty"><span class="badge">'+icon(symbol,21)+'</span><h3>'+heading+'</h3>'+detail+action+'</div>';
const table=(head,rows)=>'<div class="scroll"><table><thead><tr>'+head.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+rows.join('')+'</tbody></table></div>';
const dateStr=ts=>new Date(ts*1000).toLocaleString(uiLocale,{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
const deflist=pairs=>'<dl class="details">'+pairs.map(([a,b])=>'<dt>'+esc(a)+'</dt><dd>'+esc(b)+'</dd>').join('')+'</dl>';
const note=msg=>{clearTimeout(timer);$('#notice').textContent=msg;timer=setTimeout(()=>$('#notice').textContent='',3600)};
const modal=(name,body)=>{dialog.innerHTML='<div class="panelhead"><h2>'+esc(name)+'</h2><button id="close" aria-label="'+uiText('关闭', 'Close')+'" class="plain">'+icon('close')+'</button></div>'+body;if(!dialog.open)dialog.showModal();$('#close').onclick=()=>dialog.close()};
async function api(action,payload={}){
 const r=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+token},body:JSON.stringify(payload)});
 if(!r.ok&&r.status===409&&action.startsWith('import_'))throw Error(uiText('来源或登记已变化，请重新扫描后再核验。', 'The source or registration changed. Scan again before verifying.'));
 if(!r.ok&&r.status===409&&action.startsWith('composition_'))throw Error(uiText('技能或部署已变化，请重新检查并预览。', 'The skills or deployment changed. Check again and preview the changes.'));
 if(!r.ok&&r.status===400&&(action.startsWith('composition_')||action.startsWith('source_')||action.startsWith('import_')||action==='discover'||action==='trial')){
  const detail=await r.json().catch(()=>null);
  if(detail?.message)throw Error(action.startsWith('composition_')?uiMessage(detail.message):sourceMessage(detail.message));
 }
 if(!r.ok)throw Error(({401:uiText('会话已失效，请从终端重新打开控制台链接。', 'Your session expired. Reopen the console link from the terminal.'),409:uiText('页面数据已过期，请刷新后重新操作。', 'This page is out of date. Refresh it and try again.'),400:uiText('请检查输入格式和策略选项。', 'Check your input and policy options.'),403:uiText('此操作不被当前策略允许。', 'The current policy does not allow this action.')})[r.status]||uiText('请求失败，请检查本地服务与技能库。', 'Request failed. Check the local service and skill library.'));
 return r.json();
}
function nav(){
 const entries=Object.entries(labels).filter(([k])=>info.governance_only?k==='governance':k!=='composition'||info.backend==='manager');
 $('#nav').innerHTML=entries.map(([k,v])=>(k==='home'?'<div class="navgroup">'+uiText('工作区', 'Workspace')+'</div>':k==='logs'?'<div class="navgroup">'+uiText('观察与测试', 'Monitoring & testing')+'</div>':'')+btn('go',v,k,state.view===k?'active':'',k)).join('');
 $('#crumb').innerHTML='<span>'+uiText('本地控制台　/', 'Local console  /')+'</span> '+labels[state.view];
 $('#model').textContent=info.hybrid?uiText('混合检索', 'Hybrid search'):uiText('关键词检索', 'Keyword search');
 const service=info.desktop;
 $('#connection').innerHTML='<i class="dot"></i>'+(service?.pid?uiText('桌面模型常驻中', 'Desktop model running'):service?.offline?uiText('桌面 Hook 按次启动', 'Desktop hook runs per request'):uiText('引擎在线', 'Engine online'));
 $('#connection').title=service?.pid?uiText('当前进程 ', 'Process ')+service.pid+uiText(' · 路由 ', ' · Routes ')+service.requests+uiText(' 次 · 附加正文 ', ' · Injections ')+service.injected+uiText(' 次 · 错误 ', ' · Errors ')+service.errors+uiText(' 次', ''):'';

}
function metrics(s){
 const avg=s.total?s.avg_ms.toFixed(1):'—';
 const hits=s.total?(100*s.hits/s.total).toFixed(1):'—';
 return '<div class="metrics">'+[
 [uiText('路由请求', 'Routing requests'),s.total,'route',s.cooperation?s.cooperation.requests+uiText(' 次按子任务选读', ' requests with subtask selection'):s.hits+uiText(' 次命中 · ', ' matches · ')+s.reads+uiText(' 次随路由读取正文', ' guide reads'),''],
 [s.cooperation?uiText('首轮命中率', 'First-pass hit rate'):uiText('命中率', 'Hit rate'),hits,'target',s.cooperation?uiText('子任务选择单独统计', 'Subtask selections counted separately'):uiText('按需与常驻合计', 'On-demand and resident matches'),s.total?'%':''],
 [uiText('平均耗时', 'Average latency'),avg,'time',s.total?'P95 · '+s.p95_ms.toFixed(1)+' ms':uiText('等待首次请求', 'Waiting for a request'),s.total?'ms':''],
 [s.cooperation?uiText('首轮命中技能', 'First-pass skills'):uiText('命中技能', 'Matched skills'),s.skills.length,'layers',uiText('索引共 ', 'Indexed skills · ')+info.count+uiText(' 项', ''),'']
 ].map(([k,n,i,b,u])=>'<section class="metric"><div class="between">'+k+'<span class="badge">'+icon(i,18)+'</span></div><strong>'+n+'<small>'+u+'</small></strong><small>'+b+'</small></section>').join('')+'</div>'
}
function chart(s){
 const max=Math.max(4,Math.ceil(Math.max(...s.daily.map(d=>d.total))/4)*4);
 const axis=[0,1,2,3,4].map(n=>'<div class="line" style="bottom:'+n*25+'%"><span>'+n*max/4+'</span></div>').join('');
 const every=Math.ceil(s.daily.length/7);
 return '<section class="panel"><div class="panelhead"><h2>'+uiText('路由趋势', 'Routing trends')+'</h2><div class="row sub"><span><i class="legend" style="background:#14866d"></i>'+uiText('命中', 'Matches')+'</span><span><i class="legend" style="background:#c6e5da"></i>'+uiText('其他', 'Other')+'</span></div></div>'+
 (s.total?'<div class="bars">'+axis+s.daily.map((d,i)=>'<div class="bar" title="'+d.date+uiText('　请求 ', ' · Requests ')+d.total+uiText('　命中 ', ' · Matches ')+d.hits+'"><i style="height:'+d.total/max*100+'%"><b style="height:'+d.hits/(d.total||1)*100+'%"></b></i><span>'+(i%every?'':d.date.slice(5).replace('-','/'))+'</span></div>').join('')+'</div>':
 '<div class="bigempty empty"><span class="badge">'+icon('pulse',22)+'</span><h3>'+uiText('这段时间没有路由请求', 'No routing requests in this period')+'</h3>'+uiText('在检索调试中试一次，或调整筛选条件。', 'Try the Routing Debugger or adjust the filters.')+go('debug',uiText('去调试', 'Open debugger'))+'</div>')+'</section>'
}
function ranking(name,items,render=x=>x,n=5){
 return '<section class="panel"><div class="panelhead"><h2>'+name+'</h2><small>'+uiText('按次数', 'By count')+'</small></div>'+
 (items.length?items.slice(0,n).map(x=>'<div class="rank"><div class="between"><span class="code">'+esc(render(x.name))+'</span><b>'+x.count+'</b></div><div class="track"><i style="width:'+100*x.count/items[0].count+'%"></i></div></div>').join(''):empty('layers',uiText('暂无数据', 'No data yet'),uiText('路由发生后将显示排行', 'Rankings will appear after the first request.')))+'</section>'
}
const records=items=>usageView.records(items);
const detail=x=>usageView.open(x.id);
const filters=()=>({agent:state.filter,traffic:state.traffic,feedback:state.feedback,source:state.source,days:state.days});
async function overview(id){
 const home=state.view==='home';
 const [s,p]=await Promise.all([api('stats',filters()),home?api('records',{...filters(),limit:6}):null]);
 if(id!==serial)return;
 const legacyUsage=home||s.cooperation&&!s.usage?.count&&!s.usage?.unmeasured?'':usageView.summary(s.usage);
 const detected=info.clients.filter(c=>c.detected).length,staged=info.clients.filter(c=>c.files.length).length;
 page.innerHTML=title(home?labels.home:labels.chart,home?uiText('检测到 '+detected+' 个客户端，已为 '+staged+' 个 Agent 生成工作区入口。','Detected clients · '+detected+'　Generated integrations · '+staged):uiText('命中包括按需选中和已有常驻。调试请求单独标记，可按来源筛选。', 'Matches include both on-demand and resident skills. Filter by source to isolate debug requests.'),home?btn('go',labels.debug,'debug','primary','debug'):'')+
 '<div class="filters">'+filterSelect()+sourceSelect()+decisionsView.trafficFilter()+daysSelect()+'</div>'+metrics(s)+
 (home?'':usageView.choiceSummary(s.cooperation)+legacyUsage+decisionsView.totals(s.usage)+usageView.bySkill(s.usage))+
 (home&&!s.total&&!state.filter&&!state.source?'<div class="split"><section class="panel overviewQuick"><svg class="matrix" viewBox="0 0 180 165" aria-hidden="true"><g stroke="#68af9c" fill="none" stroke-width="1.4"><path d="M0 84H74Q94 84 94 64V42Q94 22 114 22H180M0 84H180M0 84H74Q94 84 94 104V126Q94 146 114 146H180"/><circle cx="39" cy="84" r="5" fill="#fff"/><circle cx="132" cy="22" r="5" fill="#fff"/><circle cx="132" cy="84" r="5" fill="#fff"/><circle cx="132" cy="146" r="5" fill="#fff"/></g><path d="m94 62 24 13-24 13-24-13Z" fill="#16775f"/><path d="m70 82 24 13 24-13v7l-24 13-24-13Z" fill="#4b9e87"/><path d="m70 96 24 13 24-13v7l-24 13-24-13Z" fill="#95c5b7"/></svg><h2>'+uiText('从一次真实检索开始', 'Try your first search')+'</h2><p>'+uiText('输入你要完成的任务，查看引擎会选择哪个技能、为什么选它，以及当前 Agent 能否读取。', 'Enter a task to see which skill the engine picks, what matched and whether the selected agent can read it.')+'</p>'+btn('go',uiText('输入任务', 'Enter a task'),'arrow','primary','debug')+'</section><section class="panel"><div class="panelhead"><h2>'+uiText('技能库', 'Skill library')+'</h2>'+chip('',uiText('只读', 'Read-only'))+'</div>'+deflist([[uiText('已索引技能', 'Indexed skills'),info.count+uiText(' 项', '')],[uiText('已检测客户端', 'Detected clients'),detected+uiText(' 个', '')]])+go('layers',uiText('管理技能策略', 'Manage skill policies'))+'</section></div>':
 '<div class="split">'+chart(s)+ranking(uiText('常用技能', 'Top skills'),s.skills)+'</div>')+
 (home?'<section class="panel flush"><div class="panelhead"><h2>'+uiText('最近路由', 'Recent requests')+'</h2>'+go('logs',uiText('全部记录', 'View all records'))+'</div>'+records(p.items)+'</section>':
 '<div class="split equal">'+ranking(uiText('决策分布', 'Routing decisions'),Object.entries(s.decisions).map(([name,count])=>({name,count})).sort((a,b)=>b.count-a.count),x=>decisions[x])+ranking(uiText('Agent 请求量', 'Requests by agent'),s.agents,agentName,20)+'</div><div class="callout">'+uiText('时间按本机日期分组。耗时仅统计引擎路由，P95 表示 95% 的请求用时不超过该数值。命中率不代表选择准确率。', 'Requests are grouped by local date. Latency measures routing time only. P95 is the time within which 95% of requests finished. A hit does not guarantee a correct choice.')+'</div>');
 events=p?.items||[];
 if($('#returnedRecords'))$('#returnedRecords').onclick=()=>{
  Object.assign(state,{loading:'returned',offset:0,decision:'',skill:'',group:null});navigate('logs')
 }
}
async function hybridView(id){
 const p=await api('hybrid',{agent:state.filter,days:state.days,offset:state.offset,limit:15});
 if(id!==serial)return;
 const actions={initial:uiText('首轮预览', 'Initial preview'),search_skills:uiText('主动补查', 'Follow-up search'),load_skill:uiText('技能读取', 'Read skill')};
 const size=n=>Number(n||0).toLocaleString(uiLocale)+' B';
 const tiles=[
  [uiText('任务回合', 'Task turns'),p.turns||0,uiText('有候选 ', 'With candidates · ')+(p.menus||0)+uiText(' 次', ''),'route'],
  [uiText('主动补查', 'Follow-up search'),p.searches||0,uiText('成功读取 ', 'Successful reads · ')+(p.reads||0)+uiText(' 次', ''),'target'],
  [uiText('分段缓存命中', 'Section cache hits'),p.hits||0,uiText('复用已解析内容，仍校验原文', 'Reused after checking the source'),'layers'],
  [uiText('省去重复返回', 'Duplicate bytes saved'),size(p.saved),uiText('合计返回 ', 'Total returned · ')+size(p.returned),'chart']
 ];
 const rows=p.items.map(x=>{
  const read=x.action==='load_skill';
  const result=x.failed?uiText('请求失败', 'Failed'):read?(x.saved?uiText('省去重复', 'Repeat skipped'):x.cached?uiText('缓存命中', 'Cache hit'):uiText('首次解析', 'First parse')):
   (x.candidates?x.candidates+uiText(' 个候选', x.candidates===1?' candidate':' candidates'):uiText('无候选', 'No candidates'));
  return '<tr><td>'+esc(dateStr(x.ts))+'<br><small>'+esc(agentName(x.agent))+' · '+esc(x.batch)+'</small></td>'+
   '<td>'+esc(actions[x.action])+'</td><td>'+esc(x.skill||'—')+'<br><small>'+esc(x.label)+'</small></td>'+
   '<td>'+esc(x.parts||'—')+'</td><td>'+chip(x.failed?'blocked':x.cached?'select':'',result)+'</td>'+
   '<td>'+size(x.bytes)+(x.saved?'<br><small>'+uiText('省去 ', 'Saved ')+size(x.saved)+'</small>':'')+'</td><td>'+esc(x.elapsed)+' ms</td></tr>';
 });
 page.innerHTML=title(labels.hybrid,uiText('仅统计显式接入常驻服务的混合会话。回合编号随机生成，不保存提问、检索词和正文。', 'Only hybrid sessions using the shared runtime appear here. Turn IDs are random. Prompts, searches and guide text stay out of the log.'),go('evaluation',labels.evaluation))+
  '<div class="filters">'+filterSelect()+daysSelect()+'</div><div class="metrics">'+tiles.map(([k,n,b,i])=>
   '<section class="metric"><div class="between">'+k+'<span class="badge">'+icon(i)+'</span></div><strong>'+n+'</strong><small>'+b+'</small></section>').join('')+'</div>'+
  '<section class="panel flush"><div class="panelhead"><h2>'+uiText('调用明细', 'Calls')+'</h2><small>'+uiText('失败 ', 'Failed · ')+(p.errors||0)+uiText(' 次', '')+'</small></div>'+
  (rows.length?table([uiText('时间与回合', 'Time and turn'),uiText('操作', 'Action'),uiText('技能与版本', 'Skill and version'),uiText('分段', 'Section'),uiText('结果', 'Result'),uiText('返回量', 'Returned'),uiText('引擎耗时', 'Latency')],rows):
    empty('route',uiText('暂无混合路由记录', 'No hybrid calls yet'),uiText('普通 Hook 请求仍在路由记录中显示。', 'Regular hook requests appear in the Routing Log.')))+
  '<div class="pager"><small>'+pageCount(p.total,1+state.offset/15)+'</small><div class="row"><button id="prev" '+(!state.offset?'disabled':'')+'>'+uiText('上一页', 'Previous')+'</button><button id="next" '+(state.offset+15>=p.total?'disabled':'')+'>'+uiText('下一页', 'Next')+'</button></div></div></section>'+
  '<div class="callout">'+uiText('保留最近 10,000 次操作。返回量按 UTF-8 字节计算，含目录与提示。仅重复返回被简化时计入节省量，缓存命中不等于节省上下文。', 'The log keeps the last 10,000 calls. Returned bytes include indexes and notices in UTF-8. Savings count only shortened repeat responses. A cache hit can still return a full section.')+'</div>';
 $('#prev').onclick=()=>{state.offset-=15;render()};
 $('#next').onclick=()=>{state.offset+=15;render()};
}
async function logs(id){
 const p=await api('records',{...filters(),decision:state.decision,skill:state.skill,loading:state.loading,...state.group,offset:state.offset,limit:15});
 if(id!==serial)return;
 events=p.items;
 page.innerHTML=title(labels.logs,uiText('保留最近 10,000 条元数据，不保存任务原文和技能正文。', 'The last 10,000 records contain metadata only. Prompts and skill content stay out of the log.'),btn('reset',uiText('清除筛选', 'Clear filters')))+
 '<div class="filters">'+filterSelect()+sourceSelect()+decisionsView.trafficFilter()+options('decision',decisions,state.decision,uiText('全部决策', 'All decisions'),uiText('筛选决策', 'Filter by decision'))+options('loading',usageView.loading,state.loading,uiText('全部加载方式', 'All loading modes'),uiText('加载方式', 'Loading mode'))+daysSelect()+'<input id="skillFilter" placeholder="'+uiText('完整技能名，回车查询', 'Exact skill name')+'" value="'+esc(state.skill)+'">'+btn('apply',uiText('查询', 'Search'))+'</div>'+
 (state.group?'<div class="ctx-filter">'+uiText('当前实现 · ', 'Current implementation · ')+esc([state.group.provider,state.group.label].filter(Boolean).join(' / ')||state.skill)+' '+btn('clearLabel',uiText('查看全部实现', 'All implementations'),'close','plain')+'</div>':'')+
 '<section class="panel flush">'+records(events)+'<div class="pager"><small>'+pageCount(p.total,1+state.offset/15)+'</small><div class="row"><button id="prev" '+(!state.offset?'disabled':'')+'>'+uiText('上一页', 'Previous')+'</button><button id="next" '+(state.offset+15>=p.total?'disabled':'')+'>'+uiText('下一页', 'Next')+'</button></div></div></section>';
 $('#prev').onclick=()=>{state.offset-=15;render()};$('#next').onclick=()=>{state.offset+=15;render()};
 $('#skillFilter').onkeydown=e=>{if(e.key==='Enter')applyLogs()}
}
function applyLogs(){state.group=null;state.skill=$('#skillFilter').value.trim();state.offset=0;render()}
const agentInfo=id=>info.clients.find(c=>c.id===id);
const integrations={pi:uiText('原生扩展', 'Native extension'),
 codex:uiText('Hook / 单次任务', 'Hook / single task'),
 claude_code:uiText('Hook / 会话', 'Hook / session'),
 kimi:uiText('Hook / 过滤器', 'Hook / filter'),
 deepseek_harness:'Headless'};
function agents(){
 page.innerHTML=title(labels.agent,uiText('检测本机客户端并生成独立入口。开关只控制本工作区的路由。', 'Detect local clients and generate integrations. Pausing an agent affects routing only in this workspace.'),btn('add',uiText('添加 Agent', 'Add agent'),'plus','primary'))+
 '<div class="grid">'+info.clients.map((c,i)=>{
 const generated=c.files.length>0;
 const features={auto_trigger:uiText('自动触发', 'Auto-trigger'),inject:uiText('附加上下文', 'Context injection'),section:uiText('分段补读', 'Section reads'),receipts:uiText('注入回执', 'Receipts')};
 const capabilities=Object.entries(c.host||{}).filter(([,supported])=>supported)
   .map(([k])=>'<span>'+esc(features[k])+'</span>').join('');
 const desktop=c.id==='codex'&&c.files.some(f=>f.path.endsWith('/codex-desktop/codex.hooks.json'));
 return '<section class="panel agentcard"><div class="between"><div class="row"><div class="avatar '+(['','blue','gold'][i%3])+'">'+esc(agentName(c.id)[0].toUpperCase())+'</div><div><h2>'+esc(agentName(c.id))+'</h2><small>'+esc(c.target)+(c.detected?uiText(' · 已检测', ' · Detected'):c.id==='generic'?uiText(' · 默认身份', ' · Default'):uiText(' · 未检测', ' · Not detected'))+'</small></div></div>'+chip(c.enabled?(generated?'':'gray'):'gold',c.enabled?(desktop?uiText('桌面 Hook 入口', 'Desktop hook'):generated?uiText('已生成', 'Generated'):uiText('未生成', 'Not generated')):uiText('已暂停', 'Paused'))+'</div>'+
 '<div class="host-features" data-host="'+esc(c.id)+'">'+capabilities+'</div>'+
 '<div class="between middle">'+btn('policies',uiText('自定义策略 ', 'Overrides · ')+c.overrides+uiText(' 项', ''),'','plain',c.id)+btn('toggle',c.enabled?uiText('暂停路由', 'Pause routing'):uiText('恢复路由', 'Resume routing'),'','',c.id)+'</div><div class="between">'+
 '<small>'+esc(Object.hasOwn(integrations,c.id)?integrations[c.id]:uiText('标准输入过滤器', 'Standard input filter'))+'</small>'+
 btn(generated?'files':'stage',generated?uiText('查看入口', 'View files'):uiText('生成入口', 'Generate'),generated?'arrow':'plus',generated?'plain':'',c.id)+'</div></section>'
 }).join('')+'</div><div class="callout">'+uiText('标签说明入口支持的能力，不代表已完成接入。Codex 的回执需要单独配置桌面 Hook。已检测表示在 PATH 找到了程序。已生成表示入口文件就绪，只有通过入口发出的任务才受控制台管理。不会改写客户端配置或启动真实会话。', 'The badges show supported features. Codex receipts require a separate desktop hook. Detected means the executable is on PATH. Generated means the integration files are ready. Only tasks sent through an integration use this workspace. Generating files leaves client settings unchanged and starts no sessions.')+'</div>'
}
function files(c){
 modal(agentName(c.id)+uiText(' · 工作区入口', ' · Workspace integration'),(c.id==='codex'&&c.files.some(f=>f.path.endsWith('/codex-desktop/codex.hooks.json'))?'<p>'+uiText('这是桌面 Hook 的配置片段备份。请勿重复注册。可在路由记录中按「Codex 桌面 Hook」筛选。暂停路由会停止附加技能正文。', 'This is a backup of the desktop hook configuration. Register it only once. In the Routing Log, filter by Codex desktop hook. Pausing routing stops guide injection.')+'</p>':'<p>'+uiText('点击复制命令或文件路径。过滤器只预览文本，run 和 session 入口会启动真实客户端。', 'Copy a command or file path. The filter previews text. The run and session commands start the client.')+'</p>')+c.files.map((f,i)=>'<div class="between gap"><span class="code">'+esc(f.name)+'</span>'+btn('copy',uiText('复制', 'Copy'),'copy','',i)+'</div><pre>'+esc(f.command)+'</pre>').join('')+
 '<div class="btns">'+btn('stage',uiText('另生成一份', 'Generate another'),'','',c.id)+btn('ok',uiText('完成', 'Done'),'','primary')+'</div>');
 dialog.dataset.agent=c.id
}
function confirmation(name,html,label,fn){
 modal(name,html+'<div class="btns">'+btn('ok',uiText('取消', 'Cancel'))+'<button id="confirm" class="primary">'+label+'</button></div>');
 $('#confirm').onclick=async e=>{
  const button=e.currentTarget;
  button.disabled=true;
  try{await fn()}catch(err){button.disabled=false;const p=document.createElement('p');p.style.color='#aa3737';p.textContent=err.message;dialog.append(p)}
 }
}
function policyTable(){
 const k=state.q.toLowerCase().trim();
 const all=library.items.filter(x=>(!state.mode||state.mode===x.mode||state.mode==='edited'&&x.rule!=='inherit')&&[x.name,x.description,...x.tags].join(' ').toLowerCase().includes(k));
 state.index=Math.min(state.index,Math.max(0,Math.ceil(all.length/12)-1));
 const shown=all.slice(state.index*12,state.index*12+12);
 const rows=shown.map(x=>'<tr data-skill="'+esc(x.id)+'" class="'+(state.checked.has(x.name)?'selected':'')+'"><td><input type="checkbox" aria-label="'+uiText('选择 ', 'Select ')+esc(x.name)+'" data-check="'+esc(x.name)+'" '+(state.checked.has(x.name)?'checked':'')+'></td><td><b class="code">'+esc(x.name)+'</b><span class="explain" title="'+esc(x.description)+'">'+esc(x.description)+'</span>'+(x.origin?btn('origin',originSummary(x.origin),'','plain originLink',x.id):'')+'</td><td>'+chip(x.mode,stateLabels[x.mode])+'</td><td class="muted">'+esc(text(reasons,x.reason))+'</td><td>'+btn('edit',modes[x.rule],'','',x.id)+'</td></tr>');
 $('#results').innerHTML=(state.checked.size?'<div class="selectall">'+uiText('已选 '+state.checked.size+' 项（含跨页）',state.checked.size+' selected across pages')+btn('clear',uiText('取消选择', 'Clear selection'),'','plain')+btn('bulk',uiText('批量设置', 'Bulk edit'),'','primary')+'</div>':'')+
 '<section class="panel flush">'+(rows.length?table(['<input type="checkbox" id="selectPage" aria-label="'+uiText('全选当前页', 'Select this page')+'" '+(shown.every(x=>state.checked.has(x.name))?'checked':'')+'>',uiText('技能 / 描述', 'Skill / description'),uiText('有效状态', 'Effective mode'),uiText('判断依据', 'Reason'),uiText('工作区策略', 'Workspace policy')],rows):empty('layers',uiText('没有找到技能', 'No skills found'),uiText('请修改筛选条件。', 'Try different filters.')))+
 '<div class="pager"><small>'+all.length+uiText(' 项 · 第 ',all.length===1?' skill · Page ':' skills · Page ')+(1+state.index)+' / '+Math.max(1,Math.ceil(all.length/12))+uiText(' 页', '')+'</small><div class="row"><button id="prev" '+(!state.index?'disabled':'')+'>'+uiText('上一页', 'Previous')+'</button><button id="next" '+((state.index+1)*12>=all.length?'disabled':'')+'>'+uiText('下一页', 'Next')+'</button></div></div></section>';
 $('#prev').onclick=()=>{state.index--;policyTable()};$('#next').onclick=()=>{state.index++;policyTable()};
 if($('#selectPage'))$('#selectPage').onchange=e=>{shown.forEach(x=>state.checked[e.target.checked?'add':'delete'](x.name));policyTable()};
 document.querySelectorAll('[data-check]').forEach(el=>el.onchange=()=>{state.checked[el.checked?'add':'delete'](el.dataset.check);policyTable()})
}
async function policies(id){
 const data=await api('skills',{agent:state.agent});if(serial!==id)return;
 library=data;
 const counts=Object.entries(stateLabels).filter(([k])=>k!=='inherit').map(([k,name])=>chip(k,name+' '+data.items.filter(x=>x.mode===k).length)).join('');
 page.innerHTML=title(labels.layers,uiText('为不同 Agent 指定使用方式。常驻仅作为路由判断，不会部署技能。', 'Choose how each agent uses a skill. Resident tells the router the host already has the guide. It does not deploy files.'),clientSelect())+
 '<div class="filters">'+counts+(data.enabled?'':chip('gold',uiText('该 Agent 已暂停', 'Agent paused')))+'</div><div class="filters"><input id="search" placeholder="'+uiText('搜索技能名、描述、标签', 'Search names, descriptions or tags')+'" value="'+esc(state.q)+'">'+options('mode',{resident:uiText('常驻', 'Resident'),on_demand:uiText('按需', 'On demand'),disabled:uiText('禁用', 'Disabled'),unknown:uiText('待核对', 'Needs review'),edited:uiText('已自定义', 'Overridden')},state.mode,uiText('所有状态', 'All modes'),uiText('筛选状态', 'Filter by mode'))+'</div><div id="results"></div>';
 $('#search').oninput=e=>{state.q=e.target.value;state.index=0;policyTable()};
 $('#mode').onchange=e=>{state.mode=e.target.value;state.index=0;policyTable()};
 policyTable()
}
function editSkills(list){
 const first=list[0], agent=state.agent, rev=library.revision;
 confirmation(list.length===1?first.name:uiText('批量修改 ', 'Edit ')+list.length+uiText(' 个技能', ' skills'),
 '<p>'+esc(agentName(agent))+uiText(' · 仅修改 Skill Engine 工作区。', ' · Changes apply only to this workspace.')+'</p>'+(list.length===1?'<p class="gap">'+esc(first.description)+'</p>':'<pre>'+list.map(x=>esc(x.name)).join('\n')+'</pre>')+
 '<label class="label" for="newmode">'+uiText('工作区策略', 'Workspace policy')+'</label>'+options('newmode',modes,first.rule,null,uiText('工作区策略', 'Workspace policy'))+
 '<div class="callout gap">'+uiText('继承默认会移除覆盖。按需模式允许读取已核实的技能资料，包括在 Codex 中关闭常驻的技能。停用、路径冲突和无法核实的来源仍会被拦截。', 'Inherit removes the override. On demand can read verified guides even when resident loading is off in Codex. Disabled skills, path conflicts and unverified sources remain blocked.')+'</div>', uiText('保存策略', 'Save policy'), async()=>{
 const mode=$('#newmode').value;
 const changes=Object.fromEntries(list.map(x=>[x.name,mode]));
 const updated=await api('rules',{agent,revision:rev,changes});
 dialog.close(); state.checked.clear();await render();
 const limited=updated.items.some(x=>Object.hasOwn(changes,x.name)&&mode!=='inherit'&&x.mode!==mode);
 note(limited?uiText('已保存，部分技能仍受来源或开关限制', 'Saved. Source or agent restrictions still apply to some skills.'):uiText('已保存工作区策略', 'Workspace policy saved'))
 })
}
function debuggerView(){
 page.innerHTML=title(labels.debug,uiText('用真实任务验证候选排序和策略。不请求外部模型，也不会执行目标技能。', 'Test ranking and policy with a real task. The debugger makes no external model calls and runs no skill scripts.'))+
 '<div class="debug"><section class="panel"><div class="panelhead"><h2>'+uiText('输入任务', 'Enter a task')+'</h2>'+clientSelect()+'</div>'+
 '<textarea id="query" maxlength="8192" rows="7" placeholder="'+uiText('描述一个实际任务，例如帮我写一封给客户致歉的邮件', 'Describe a task, such as writing an apology to a customer.')+'">'+esc(state.query)+'</textarea>'+
 '<div class="label">'+uiText('试试这些任务', 'Try an example')+'</div><div class="wrap">'+[uiText('写一封致歉邮件', 'Apology email'),uiText('比较模型排名', 'Compare models'),uiText('核实网传消息', 'Check a claim'),uiText('翻译对照', 'Translate')].map((t,i)=>btn('sample',t,'','example',i)).join('')+'</div>'+
 '<div class="label">'+uiText('检索选项', 'Search options')+'</div><div class="wrap"><label class="check"><input type="checkbox" id="read" '+(state.read?'checked':'')+'>'+uiText('读取按需正文', 'Read the on-demand guide')+'</label><label class="check"><input type="checkbox" id="lexical" '+(state.lexical||!info.hybrid?'checked':'')+(!info.hybrid?' disabled':'')+'>'+uiText('仅关键词', 'Keywords only')+'</label></div>'+
 capabilityInput('debugCapabilities')+
 '<div class="between gap"><small>⌘ / Ctrl + Enter</small>'+btn('run',uiText('运行检索', 'Run search'),'play','primary')+'</div></section>'+
 '<div id="out"><section class="panel bigempty">'+empty('target',uiText('等待检索', 'Ready to search'),uiText('运行后可查看决策依据、候选排名和耗时。', 'Run a search to see the decision, ranked candidates and latency.'))+'</section><div class="callout gap">'+uiText('调试记录会标记为「控制台调试」，可在使用统计中按来源筛选。日志不保存输入原文。', 'Debug requests appear under Console debug in Usage. The log omits the prompt text.')+'</div></div></div>';
 $('#query').oninput=e=>state.query=e.target.value;
 $('#read').onchange=e=>state.read=e.target.checked;
 $('#lexical').onchange=e=>state.lexical=e.target.checked;
 $('#query').onkeydown=e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();run()}}
}
async function run(){
 if(busy)return;
 if(!state.query.trim()){note(uiText('请先输入任务', 'Enter a task first'));$('#query').focus();return}
 const id=serial;
 $('#out').innerHTML='<section class="panel">'+uiText('正在检索…', 'Searching…')+'</section>';
 const button=$('[data-action=run]');busy=true;button.disabled=true;
 const before=button.innerHTML;button.textContent=uiText('检索中…', 'Searching…');
 try{
 const r=await api('debug',{agent:state.agent,query:state.query,read:state.read,lexical:state.lexical,...capabilities($('#debugCapabilities'))});
 if(id!==serial)return;
 const rows=r.matches.map((x,i)=>'<details><summary class="candidate"><span>'+ (i+1)+'</span><b class="code">'+esc(x.name)+originLine(x.origin)+'</b>'+chip(x.mode,stateLabels[x.mode])+'<strong class="code">'+Number(x.score).toFixed(1)+'</strong></summary><p>'+esc(x.summary)+'</p><small>'+esc(text(reasons,x.reason))+(x.similarity==null?'':uiText(' · 语义相似度 ', ' · Semantic similarity ')+Number(x.similarity).toFixed(3))+'</small></details>');
 $('#out').innerHTML='<section class="panel"><div class="panelhead"><h2>'+uiText('路由决策', 'Routing decision')+'</h2><span class="sub">'+esc(agentName(r.agent))+' · '+(r.retrieval==='hybrid'?uiText('混合检索', 'Hybrid search'):uiText('关键词', 'Keywords'))+' · '+r.elapsed_ms+' ms</span></div><div class="outcome">'+chip(r.decision,decisions[r.decision])+'<h2>'+esc(r.selected||uiText('未选择技能', 'No skill selected'))+'</h2>'+originLine(r.origin)+esc(text(reasons,r.reason))+'</div>'+decisionsView.explanation(r)+'</section>'+
 (r.implementation?'<section class="panel"><h2>'+uiText('多实现路由', 'Implementation routing')+'</h2>'+implementationResult(r.implementation)+'</section>':'')+
 '<section class="panel flush"><div class="panelhead"><h2>'+uiText('候选排名', 'Candidate ranking')+'</h2><small>'+uiText('展开查看匹配详情', 'Expand for match details')+'</small></div>'+(rows.length?'<div class="scorecard">'+rows.join('')+'</div>' :empty('layers',uiText('暂无可显示的候选', 'No visible candidates'),uiText('没有符合条件且允许展示的结果。', 'No eligible matches are available to display.')))+'</section>'+
 (r.document?'<section class="panel"><details><summary>'+uiText('查看 SKILL.md · ', 'View SKILL.md · ')+r.document.bytes+uiText(' 字节', ' bytes')+'</summary><pre>'+esc(r.document.content)+'</pre></details></section>':'')
 }catch(e){if(id===serial)$('#out').innerHTML='<section class="panel">'+esc(e.message)+'</section>'}finally{button.disabled=false;button.innerHTML=before;busy=false}
}
async function render(keep){
 const id=++serial;
 try{
  const nextInfo=await api('init');
  if(id!==serial)return;
  info=nextInfo;
  if(info.governance_only){
   state.view='governance';
   $('.foot small').textContent=uiText('只读分析 · 1.4', 'Read-only analysis · 1.4');
  }
  if(state.view==='composition'&&info.backend!=='manager')state.view='home';
  nav();
  if(state.view==='home'||state.view==='chart')await overview(id);
  if(state.view==='agent')agents();
  if(state.view==='layers')await policies(id);
  if(state.view==='origins')await origins(id,keep);
  if(state.view==='governance')governanceView.show();
  if(state.view==='composition')await compositionView.show(id);
  if(state.view==='evaluation')await evaluationView.show(id);
  if(state.view==='hybrid')await hybridView(id);
  if(state.view==='logs')await logs(id);
  if(state.view==='insights')await insightsView.show(id);
  if(state.view==='debug')debuggerView();
  if(id!==serial)return;
  for(const k of ['grade','evidence','filter','source','decision','loading','traffic','feedback','days']){
   const el=$('#'+k);
   if(el)el.onchange=()=>{state[k]=k==='days'?Number(el.value):el.value;state.offset=0;render()}
  }
  if($('#client'))$('#client').onchange=e=>{state.agent=e.target.value;state.index=0;state.checked.clear();render()};
 }catch(e){
  if(id!==serial)return;
  $('#connection').textContent=uiText('连接异常', 'Connection error');
  page.innerHTML='<section class="panel">'+empty('pulse',uiText('无法读取工作区', 'Cannot read workspace'),esc(e.message),btn('retry',uiText('重新连接', 'Reconnect')))+'</section>'
 }
}
function navigate(view){
 if(state.view!==view){originState.manage=false;originState.updates=false;originState.discover=false;note('');state.index=0;state.checked.clear();state.offset=0}
 state.view=view;window.scrollTo(0,0);render()
}
document.addEventListener('click', async e=>{
 const el=e.target.closest('[data-action]'),record=e.target.closest('[data-event]'),s=e.target.closest('[data-skill]');
 if(!el){
  if(record)detail(events[Number(record.dataset.event)]);
  if(s&&!e.target.closest('input,td:first-child'))editSkills([library.items.find(x=>x.id===s.dataset.skill)]);
  return
 }
 const {action,value}=el.dataset;
 try{
  switch(action){
   case 'go':navigate(value);break;
   case 'evaluate':evaluationView.open(Number(value));break;
   case 'retry':render();break;
   case 'ok':dialog.close();break;
   case 'detail':detail(events[Number(value)]);break;
   case 'discover':
   case 'resolved':
   case 'updates':
   case 'registry':originState.updates=action==='updates';originState.discover=action==='discover';originState.manage=action==='registry';state.index=0;await render();break;
   case 'source-add':sourceEditor();break;
   case 'source-edit':await editSource(Number(value),el);break;
   case 'source-delete':await deleteSource(registry.entries.find(x=>x.id===Number(value)),el);break;
   case 'origin':originDetail(library.items.find(x=>x.id===value));break;
   case 'basis':state.basis=value;render();break;
   case 'linkedRecord':await usageView.open(value);break;
   case 'choiceLogs':Object.assign(state,{loading:'cooperative',offset:0,decision:'',skill:'',group:null});navigate('logs');break;
   case 'usageLogs':usageView.drill(value);break;
   case 'clearLabel':state.group=null;state.offset=0;render();break;
   case 'reset':Object.assign(state,{traffic:'',feedback:'',loading:'',group:null,filter:'',decision:'',days:7,skill:'',source:'',offset:0});render();break;
   case 'apply':applyLogs();break;
   case 'sample':state.query=[uiText('请帮我写一封给客户致歉的邮件，说明发货延误并给出新的到货时间。', 'Write a customer apology email explaining a shipping delay and giving a new delivery date.'),uiText('最近 Codex 编程模型排名和稳定性怎么样？', 'Compare recent Codex model rankings and reliability for coding tasks.'),uiText('帮我核实一条网上流传的消息，看看是否属实。', 'Fact-check a claim that is circulating online.'),uiText('把“明天十点开会”翻译成自然的英语，只给译文。', 'Translate “We meet at ten tomorrow” into French. Return only the translation.')][Number(value)];$('#query').value=state.query;$('#query').focus();break;
   case 'run':await run();break;
   case 'edit':editSkills([library.items.find(x=>x.id===value)]);break;
   case 'clear':state.checked.clear();policyTable();break;
   case 'bulk':editSkills(library.items.filter(x=>state.checked.has(x.name)));break;
   case 'policies':state.agent=value;state.mode='';state.q='';navigate('layers');break;
   case 'add':confirmation(uiText('添加自定义 Agent', 'Add a custom agent'),'<label for="agentID" class="label">'+uiText('小写字母开头，支持数字、点、下划线和连字符', 'Start with a lowercase letter. Use lowercase letters, digits, periods, underscores or hyphens.')+'</label><input id="agentID" maxlength="48" placeholder="'+uiText('例如 my-agent', 'e.g. my-agent')+'">',uiText('添加', 'Add'),async()=>{
    const agent=$('#agentID').value.trim();await api('add',{agent});dialog.close();await render();note(uiText('工作区已包含该 Agent', 'Agent registered in this workspace'))
   });break;
   case 'toggle':{
    const c=agentInfo(value);
    confirmation((c.enabled?uiText('暂停', 'Pause routing for'):uiText('恢复', 'Resume routing for'))+' '+agentName(value)+uiText(' 的路由', ''),'<p>'+uiText('只影响使用这个工作区的入口，不会关闭客户端或更改技能部署。', 'This affects only integrations in this workspace. The client keeps running and skill deployments stay unchanged.')+'</p>',c.enabled?uiText('暂停路由', 'Pause routing'):uiText('恢复路由', 'Resume routing'),async()=>{
     await api('toggle',{agent:value,revision:c.revision,enabled:!c.enabled});dialog.close();await render();note(uiText('工作区路由状态已更新', 'Workspace routing updated'))
    });break}
   case 'stage':{
    const c=agentInfo(value);
    confirmation(uiText('为 ', 'Generate integration for ')+agentName(value)+uiText(' 生成入口', ''),'<p>'+uiText('在工作区中创建独立目录。不会注册 Hook 或改写客户端配置。已生成的旧入口仍有效。', 'Create a separate directory in the workspace. No hooks are registered or client settings changed. Previously generated integrations remain valid.')+'</p><label class="label">'+uiText('参考内容', 'Reference content')+'</label>'+options('stageMode',{summary:uiText('只附技能摘要', 'Skill summary only'),guide:uiText('附技能正文，最多 6000 字节', 'Guide text, up to 6,000 bytes'),segmented:uiText('长文按需分段，首次最多 6000 字节', 'Load sections on demand, up to 6,000 bytes initially')},'summary',null,uiText('参考内容', 'Reference content'))+
      (info.shared?'<label class="stageShared"><input id="stageShared" type="checkbox">'+uiText(' 复用此工作区的常驻服务，离线时按次回退', ' Use the shared runtime and fall back to individual calls when offline')+'</label>':'')+
      '<div class="callout gap">'+uiText('真实使用时，附加内容可能随任务发给模型供应商。只使用信任的技能。', 'The model provider may receive the attached content with your request. Use only trusted skills.')+'</div>',uiText('生成入口', 'Generate'),async()=>{
     await api('stage',{agent:value,revision:c.revision,mode:$('#stageMode').value,shared:!!$('#stageShared')?.checked});dialog.close();await render();files(agentInfo(value))
    });break}
   case 'files':files(agentInfo(value));break;
   case 'copy':await navigator.clipboard.writeText(agentInfo(dialog.dataset.agent).files[Number(value)].command);el.textContent=uiText('已复制', 'Copied');break
  }
 }catch(err){note(err.message)}
});
setInterval(()=>{if(!document.hidden&&!dialog.open&&['home','chart','logs','hybrid','evaluation'].includes(state.view)&&!page.contains(document.activeElement)&&!$('#skillFilter')?.value)render()},30000);
$('#refresh').innerHTML=icon('refresh');$('#refresh').onclick=()=>{state.checked.clear();render()};
render();
