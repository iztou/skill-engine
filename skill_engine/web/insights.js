'use strict';
const insightsView=(()=>{
 const categories={core:uiText('核心常驻','Core resident'),on_demand:uiText('推荐按需','On demand'),
    overlap:uiText('功能重叠','Overlap'),low:uiText('低使用率','Low usage')};
 const auditNames={pause:uiText('暂停路由','Pause routing'),resume:uiText('恢复路由','Resume routing'),
    policy:uiText('技能策略','Skill Policies'),stage:uiText('生成入口','Generate integration'),source_add:uiText('添加来源','Add source'),
    source_edit:uiText('修改来源','Edit source'),source_delete:uiText('移除登记','Unregister source'),source_import:uiText('批量登记','Register sources'),
    version_rollback:uiText('切换快照','Switch snapshot'),version_relocate:uiText('关联位置','Link location'),
    version_disable:uiText('禁用实现','Disable implementation'),version_enable:uiText('恢复实现','Enable implementation'),
    version_accept:uiText('接受版本','Accept version'),version_reject:uiText('拒绝更新','Reject update')};
 const count=n=>Number(n||0).toLocaleString(uiLocale);
 const time=n=>n==null?'—':Number(n).toFixed(1)+' ms';
 const plural=(n,unit)=>count(n)+' '+unit+(n===1?'':'s');
 function status(){
  const service=info.desktop;
  const heading=uiText('共享服务','Shared runtime');
  if(!service||!service.pid)return `<section class="panel" id="runtime">
    <div class="panelhead"><h2>${heading}</h2>${chip('gold',service?uiText('当前离线','Offline'):uiText('独立工作区','Standalone workspace'))}</div>
    <p>${service?uiText('当前工作区未连接常驻模型。请求可按入口设置回退或跳过注入。',
      'No resident model is connected. Your integration settings determine whether requests fall back or skip injection.'):
      uiText('当前控制台通过本地工作区查看记录。共享服务运行指标仅在关联工作区提供。',
      'This console reads local workspace records. Shared runtime metrics are available only in linked workspaces.')}</p>
    ${service?failures(service):''}</section>`;
  const cache=service.cache||{};
  const metric=(name,n,detail)=>`<div><small>${name}</small><strong>${n}</strong><small>${detail}</small></div>`;
  const cacheStats=(hits,misses)=>uiText('命中 ','Hits ')+count(hits)+uiText(' · 未命中 ',' · Misses ')+count(misses);
  const cells=Object.entries(service.agents||{}).map(([name,row])=>`<tr>
   <td>${esc(agentName(name))}</td><td>${count(row.requests)}</td><td>${count(row.contexts)}</td>
   <td>${time(row.p50_ms)}</td><td>${time(row.p95_ms)}</td><td>${count(row.errors)}</td>
   <td>${count(row.fail_open)}</td><td>${count(row.timeouts)}</td><td>${count(row.fallbacks)}</td></tr>`);
  return `<section class="panel" id="runtime">
    <div class="panelhead"><div><h2>${heading}</h2><small>${uiText('已运行','Uptime')} ${count(Math.floor(service.uptime_s/60))} ${uiText('分钟','min')} · PID ${count(service.pid).replaceAll(',','')}</small></div>
    ${chip('',service.model==='hybrid'?uiText('本地语义模型在线','Local semantic model online'):service.model==='lexical'?uiText('关键词检索','Keyword search'):uiText('已连接','Connected'))}</div>
    <div class="engineTotals">
    ${metric(uiText('服务请求','Requests'),count(service.requests),uiText(count(service.errors)+' 次错误',plural(service.errors,'error')))}
    ${metric(uiText('返回上下文','Context returned'),count(service.contexts??service.injected),uiText('包含未经确认的返回','Includes unconfirmed returns'))}
    ${metric(uiText('索引缓存','Index cache'),count(cache.entries)+uiText(' 项',''),cacheStats(cache.hits,cache.misses))}
    ${metric(uiText('分段缓存','Section cache'),count(cache.page_entries)+uiText(' 项',''),cacheStats(cache.page_hits,cache.page_misses))}
    </div>${failures(service)}
    ${cells.length?table(['Agent',uiText('请求','Requests'),uiText('返回','Returns'),'P50','P95',uiText('错误','Errors'),
      uiText('放行','Fail-open'),uiText('超时','Timeouts'),uiText('回退','Fallbacks')],cells):''}
    <p class="sub">${uiText('请求与缓存从本次进程启动起计算，包含测试流量。超时计入失败放行，回退单列。',
      'Request and cache counts include test traffic since the process started. Fail-open counts include timeouts. Fallbacks are listed separately.')}</p></section>`;
 }
 function failures(s){
  return `<div class="wrap failure-line">${uiText('近 24 小时','Last 24 hours')} <span>${uiText('失败放行','Fail-open')} ${count(s.fail_open)}</span>
   <span>${uiText('超时','Timeouts')} ${count(s.timeouts)}</span><span>${uiText('按次回退','Per-request fallbacks')} ${count(s.fallbacks)}</span></div>`;
 }
 function gate(data){
  const t=data.traffic;
  const days=Math.min(data.active_days,data.required_days);
  const heading=data.ready?uiText('观察期已满足','Threshold met'):data.enabled?uiText('继续采集日常记录','Collecting routine traffic'):uiText('路由已暂停','Routing paused');
  const needed=data.required_days-days;
  const extra=data.enabled&&needed>0?uiText('还需 '+needed+' 个活跃日。',needed+' more active '+(needed===1?'day':'days')+' needed. '):'';
  return `<section class="panel" id="observationGate">
    <div class="panelhead"><div><h2>${uiText('有效观察天数','Active days')}</h2><small>${uiText('近 ','Last ')}${data.window}${uiText(' 天，按本地日期去重',' days, one count per local date')}</small></div>
     ${chip(data.ready?'':'gold',heading)}</div>
    <strong>${data.active_days} / ${data.required_days}</strong><small> ${uiText('天','days')}</small>
    <div class="dayTrack" aria-hidden="true">${Array.from({length:data.required_days},(_,i)=>'<i class="'+(i<days?'done':'')+'"></i>').join('')}</div>
    <div class="wrap">${Object.entries(decisionsView.traffic).map(([k,v])=>'<span>'+v+' <b>'+count(t[k])+'</b></span>').join('')}</div>
    <p class="sub">${extra}${uiText('测试、调试和待分类记录不计入观察期。可在路由详情中核对用途。',
      'Test, debug and unclassified requests are excluded. Check the traffic type in the routing log.')}</p></section>`;
 }
 function receiptLine(data){
  const r=data.receipts;
  return !r.confirmed&&!r.pending&&!r.missing?'':`<div class="receipt-line">
    <span>${uiText('首次注入回执','Initial receipts')}</span> ${r.confirmed} ${uiText('已确认','confirmed')} · ${r.pending} ${uiText('等待中','pending')} ·
    <strong class="${r.missing?'issue':''}">${r.missing} ${uiText('缺失','missing')}</strong>
    <small>${uiText('仅统计应返回回执的日常请求。等待 60 秒后仍未确认则列为缺失。',
      'Only routine requests that expect a receipt count. After 60 seconds, unconfirmed receipts are marked missing.')}</small></div>`;
 }
 function quality(data){
  const s=data.statistics,f=data.feedback;
  const labels=Object.values(f).reduce((a,b)=>a+b,0);
  const countText=labels?uiText('已评价 '+labels+' 次',labels+' rated'):uiText('尚未收到反馈','No feedback yet');
  const percent=labels?(100*(f.correct||0)/labels).toFixed(1)+'%':'—';
  const coverage=uiText(count(s.total)+' 次请求 · '+count(s.hits)+' 次命中',plural(s.total,'request')+' · '+plural(s.hits,'hit'));
  return `<section class="panel" id="qualityCard">
    <div class="panelhead"><div><h2>${uiText('日常路由质量','Routine routing quality')}</h2><small>${coverage}</small></div>
     <small>${countText}</small></div>
    <div class="wrap"><strong>${percent}</strong><small>${uiText('反馈中标为正确的比例','of rated requests marked correct')}</small></div>
    <div class="wrap verdicts">${Object.entries(decisionsView.choices).map(([k,label])=>
      `<span>${label} <b>${count(f[k])}</b></span>`).join('')}</div>
    <p class="sub">P50 ${s.total?time(s.p50_ms):'—'}　P95 ${s.total?time(s.p95_ms):'—'}　${uiText('确认注入 '+s.usage.count+' 次','Confirmed injections '+s.usage.count)}</p>
    ${receiptLine(data)}\n    ${data.non_hits.length?'<details><summary>'+uiText('未命中、拦截与消歧原因','Reasons for misses, blocks and ambiguous matches')+
      '</summary>'+deflist(data.non_hits.map(i=>[text(reasons,i.reason),i.count+uiText(' 次','')]))+'</details>':''}</section>`;
 }
 function basis(row){
  const labels={critical:uiText('标记为关键任务','Marked critical'),missed:uiText('曾有遗漏，保留常驻','Keep resident after a missed match'),
    frequent:uiText('多日频繁命中','Frequent matches across several days'),cost:uiText('多日注入量较高','High volume across several days'),
    rare:uiText('仅观察到一次','One observed match'),observed:uiText('先在隔离环境验证','Test in isolation first')};
  const confidence=row.reliability==null?uiText('按需可靠性未知','On-demand accuracy unknown'):
    uiText('按需正确 '+row.reliability+'%（'+row.reviewed+' 条反馈）','On demand '+row.reliability+'% correct ('+row.reviewed+' rated)');
  const cost=row.confirmed_bytes==null?uiText('无已确认用量','No confirmed usage'):uiText('已确认 ','Confirmed ')+count(row.confirmed_bytes)+' B';
  const reason=row.basis==='similar'?uiText('描述相似 · ','Similar descriptions · ')+esc(row.peers.join(uiJoin)):text(labels,row.basis);
  return `<div class="sub">${reason}<small>${cost} · ${confidence}</small>${row.disputed?'<small class="issue">'+uiText(row.disputed+' 条争议反馈',row.disputed+' disputed')+'</small>':''}</div>`;
 }
 function plans(data){
  const rows=data.recommendations;
  const unobserved=data.unobserved_resident;
  const unknown=unobserved?uiText('有 '+unobserved+' 个常驻技能没有引擎路由记录。',
    plural(unobserved,'resident skill')+(unobserved===1?' has':' have')+' no engine records. '):'';
  const tips=`<p class="sub">${unknown}${uiText('宿主原生调用次数未知，无法据此判断闲置。',
    'The engine cannot see direct calls by the host. A skill with no records may still be in use.')}</p>`;
  const heading=uiText('部署建议','Deployment recommendations');
  if(!data.ready)return `<section id="recommendations" class="panel"><h2>${heading}</h2>
    <p class="gap">${data.enabled?uiText('至少需要 14 个日常活跃日才能生成建议。','Recommendations require routine traffic on at least 14 days.'):
      uiText('本 Agent 已暂停，暂不生成部署建议。','Recommendations are unavailable while this agent is paused.')}</p>${tips}</section>`;
  const entries=rows.map((row,index)=>`<article class="planItem" data-plan="${row.category}">
    <div><strong>${esc(row.name)}</strong><small>${uiText('当前','Current · ')}${text(modes,row.mode)}　·　${uiText(row.days+' 天共 '+row.hits+' 次命中',plural(row.hits,'hit')+' over '+plural(row.days,'day'))}</small></div>
    <div>${chip(({core:'',on_demand:'blue',low:'gray',overlap:'gold'})[row.category],categories[row.category])}</div>
    ${basis(row)}
    <button data-try="${index}">${uiText('模拟切换','Simulate')}</button></article>`).join('');
  return `<section class="panel" id="recommendations"><div class="panelhead"><div><h2>${heading}</h2>
   <small>${uiText('仅供核对，模拟不修改策略或技能部署','Simulations leave policies and deployments unchanged.')}</small></div>
   ${options('suggestionFilter',categories,'',uiText('全部分类 · ','All categories · ')+rows.length,uiText('建议类型','Recommendation type'))}</div>
   ${entries||'<p>'+uiText('观察期内没有符合条件的技能。','No skills qualified during this period.')+'</p>'}${tips}<details>
    <summary>${uiText('判断依据','How recommendations work')}</summary><p>${uiText('仅统计日常命中。关键任务、有过明确漏选的常驻项优先保留。描述高度相似的技能标出其中较少命中的一项。其余只命中一次的列为低使用率。至少命中 5 天且累计 8 次或已确认用量达到 24,000 B，没有争议时建议常驻。其余先验证按需模式。',
     'Only routine matches count. Give priority to critical tasks and resident skills with reported misses. For highly similar descriptions, review the less frequent skill. A single match indicates low usage. Consider resident mode after matches on at least five days with no disputed feedback and either eight or more matches or 24,000 B of confirmed usage. Otherwise, test on demand first.')}</p>
    <p>${uiText('按需正确率只统计有反馈的按需命中和指定了该技能的漏选。没有回执的返回量不算已确认用量。模拟不会更改策略或部署。',
      'On-demand accuracy covers rated on-demand matches and reported misses that name this skill. Only confirmed deliveries count toward usage. Simulations leave policies and deployments unchanged.')}</p></details></section>`;
 }
 function simulate(agent,row){
  const mode=row.mode==='resident'?'on_demand':'resident';
  modal(uiText('模拟切换 · ','Simulate · ')+row.name,`<p>${esc(agentName(agent))} · ${text(modes,row.mode)} → ${text(modes,mode)}${uiText('。仅比较引擎首次附加的字节数。','. Compare only the bytes initially attached by the engine.')}</p>
   <label class="label gap" for="simulationQuery">${uiText('输入一条代表性任务','Enter a representative task')}</label>
   <textarea id="simulationQuery" maxlength="8192" rows="3" placeholder="${uiText('输入实际任务，或填技能名进行精确匹配','Enter a task or try a skill name for an exact match')}"></textarea>
   <div class="btns"><button id="simulate" class="primary">${uiText('开始模拟','Run simulation')}</button></div>
   <div id="simulationResult" aria-live="polite"></div>`);
  const button=$('#simulate'),out=$('#simulationResult');
  button.onclick=async()=>{
   const query=$('#simulationQuery').value.trim();
   if(!query){out.textContent=uiText('请输入任务','Enter a task');return}
   button.disabled=true;
   try{
    const data=await api('simulate',{agent,name:row.name,query,mode});
    const projection=(label,r)=>`<div><small>${label}</small><h3>${esc(decisions[r.decision])}</h3>${esc(r.selected||'—')} · ${count(r.initial_bytes)} B</div>`;
    const missed=data.current.selected!==row.name&&data.alternate.selected!==row.name;
    const budget=count(data.budget)+' B';
    out.innerHTML=`<div class="simGrid">${projection(uiText('当前','Current'),data.current)}${projection(uiText('模拟','Simulated'),data.alternate)}</div>
      <p>${missed?uiText('这条任务未命中所选技能。','Neither mode selected this skill. '):''}${uiText('按 '+budget+' 分段预算估算。宿主常驻提示和后续补读成本未知，无法推断总开销。',
      'The estimate uses a '+budget+' section budget. Resident prompts and later reads are unknown, so total cost cannot be inferred.')}</p>`;
   }catch(error){out.textContent=error.message}
   finally{button.disabled=false}
  };
 }
 async function history(agent,offset=0){
  const data=await api('audit',{agent,offset,limit:15});
  const rows=data.items.map(x=>`<div class="versionEntry"><div>
    <strong>${esc(text(auditNames,x.action))}</strong>　${esc(x.target||uiText(x.count+' 项',plural(x.count,'item')))}
    ${x.detail?' · '+esc(text(modes,x.detail)):''}
    <small>${esc(x.agent==='*'?uiText('全局','Global'):agentName(x.agent))} · ${uiText('版本','Revision')} ${esc(x.revision.slice(0,10))}</small></div>
    <small>${dateStr(x.ts)}</small></div>`).join('');
  modal(uiText('变更记录 · ','Change log · ')+agentName(agent),`<div id="auditLog"><p>${uiText('仅显示当前 Agent 及全局操作。保留最近 2,000 项成功变更。',
   'Shows changes for this agent and global actions. The log retains the last 2,000 successful changes.')}</p>
   ${rows||empty('logs',uiText('暂无变更','No changes yet'),uiText('策略和来源的确认记录将在这里显示。','Confirmed policy and source changes will appear here.'))}
   <div class="btns"><button id="priorLog" ${offset?'':'disabled'}>${uiText('上一页','Previous')}</button>
    <button id="nextLog" ${offset+15>=data.total?'disabled':''}>${uiText('下一页','Next')}</button></div></div>`);
  $('#priorLog').onclick=()=>history(agent,offset-15).catch(e=>note(e.message));
  $('#nextLog').onclick=()=>history(agent,offset+15).catch(e=>note(e.message));
 }
 async function show(id){
  const agent=state.agent;
  const data=await api('insights',{agent});
  if(serial!==id)return;
  page.innerHTML=title(uiText('运行与优化','Runtime & Tuning'),uiText('按 Agent 查看日常使用、反馈和部署建议。服务指标单独统计。',
    'Review routine usage, feedback and deployment recommendations by agent. Runtime metrics are shown separately.'),
    clientSelect()+'<button id="viewAudit">'+icon('logs')+uiText('变更记录','Change log')+'</button>')+
    '<div class="split equal">'+gate(data)+quality(data)+'</div>'+plans(data)+status();
  $('#viewAudit').onclick=()=>history(agent).catch(e=>note(e.message));
  if($('#suggestionFilter'))$('#suggestionFilter').onchange=e=>{
   page.querySelectorAll('[data-plan]').forEach(el=>el.hidden=!!e.target.value&&e.target.value!==el.dataset.plan)
  };
  page.querySelectorAll('[data-try]').forEach(el=>el.onclick=()=>simulate(agent,data.recommendations[Number(el.dataset.try)]));
 }
 return {show};
})();
