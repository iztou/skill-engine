'use strict';
// Diagnostics and corrections are deliberately separate from the route policy editor.
const decisionsView=(()=>{
 const traffic={normal:uiText('日常使用','Routine'),test:uiText('测试','Test'),debug:uiText('控制台调试','Debug'),unknown:uiText('待分类','Unclassified')};
 const choices={correct:uiText('命中正确','Correct match'),wrong:uiText('选错技能','Wrong skill'),
    should_skip:uiText('不应触发','Unnecessary'),missed:uiText('应触发未命中','Missed skill')};
 const signals={filter:uiText('输入过滤','Input filter'),policy:uiText('权限约束','Permissions'),exact:uiText('精确名称','Exact name'),
    intent:uiText('任务意图','Task intent'),implementation:uiText('实现选择','Implementation selection'),
    semantic:uiText('语义相似度','Semantic similarity'),lexical:uiText('关键词','Keywords'),none:uiText('无匹配','No match'),
    negation_removed:uiText('已排除否定短句','Negated phrases excluded'),rule:uiText('任务规则','Task rule'),
    hint:uiText('本地提示词','Local hint'),named:uiText('名称短语','Name phrase'),name:uiText('名称词','Name term'),
    description:uiText('描述词','Description term'),name_prefix:uiText('名称前缀','Name prefix'),lexical_bonus:uiText('词法加分','Lexical bonus')};
 const list=values=>values.map(v=>text(signals,v)).join(uiJoin)||'—';
 const f=n=>n==null?'—':Number(n.toFixed(3));
 function explanation(r){
  const e=r.explanation;
  if(!e)return '';
  const details=e.candidates.map(c=>`<li>
    <strong>${esc(c.name)}</strong><span>${esc(list(c.signals))}</span>
    <small>${uiText('命中词　','Matched terms · ')}${esc(c.terms.join(uiJoin)||'—')}${c.similarity!=null?
       uiText('　相似度 ',' · Similarity ')+f(c.similarity)+uiText('　词法加分 ',' · Lexical bonus ')+f(c.lexical_bonus):''}</small></li>`).join('');
  return `<details id="rankExplanation"><summary>${uiText('决策依据','Decision details')} · ${esc(text(signals,e.stage))}</summary>${deflist([
    [uiText('路由信号','Routing signals'),list(e.signals)],[uiText('匹配词','Matched terms'),e.terms.join(uiJoin)||'—'],
    [uiText('可见前两名分差','Gap between top two'),e.margin==null?uiText('可见候选不足两个','Fewer than two visible candidates'):String(f(e.margin))],
    [uiText('语义门槛','Semantic rule'),uiText('相似度 ≥ ','Similarity ≥ ')+e.thresholds.similarity+uiText('，分差 ≥ ', ', gap ≥ ')+e.thresholds.semantic_margin],
    [uiText('意图门槛','Intent rule'),uiText('唯一意图且分差 ≥ ','One intent and a gap ≥ ')+e.thresholds.intent_margin]])}
    ${details?'<ol>'+details+'</ol>':''}<small>${uiText('仅解释可见候选。分数用于排序，不代表命中概率。',
      'Only visible candidates are shown. Scores rank candidates and do not measure probability.')}</small></details>`;
 }
 function form(item){
  const isDebug=item.traffic==='debug';
  const feedback=uiText('路由反馈','Routing feedback');
  const purpose=uiText('记录用途','Traffic type');
  return `<section class="feedback" aria-label="${feedback}">
   <div class="wrap"><h3>${item.cooperation?uiText('整条请求反馈','Feedback on the whole request'):feedback}</h3>${isDebug?chip('gray',traffic.debug):''}</div>
   <div class="wrap"><label>${uiText('结果','Result')}${options('routeFeedback',choices,item.feedback,uiText('尚未评价','Unrated'),uiText('路由结果','Routing result'))}</label>
    ${isDebug?'':'<label>'+purpose+options('trafficKind',{normal:traffic.normal,test:traffic.test,unknown:traffic.unknown},item.traffic,null,purpose)+'</label>'}
    <label id="expectedField" hidden>${uiText('期望技能','Expected skill')}<select id="expectedSkill"><option value="">${uiText('可选','Optional')}</option></select></label>
    <button id="saveFeedback">${uiText('保存反馈','Save feedback')}</button>
   </div><label class="mark-critical"><input type="checkbox" id="criticalTask" ${item.critical?'checked':''}> ${uiText('关键任务，切换部署前需优先核对','Critical task. Review before changing deployment.')}</label>
   <small>${uiText('反馈不会自动改写规则。仅日常记录用于部署建议。','Feedback leaves rules unchanged. Only routine traffic informs deployment recommendations.')}</small>
   <p id="feedbackError" class="issue" role="alert"></p></section>`;
 }
 function bind(item){
  const save=$('#saveFeedback'), choice=$('#routeFeedback'), field=$('#expectedField'), expected=$('#expectedSkill');
  const type=$('#trafficKind');
  let loaded=false;
  async function show(){
   field.hidden=!['wrong','missed'].includes(choice.value);
   if(field.hidden||loaded)return;
   try{
    save.disabled=true;
    const result=await api('skills',{agent:item.agent});
    expected.innerHTML=opts(Object.fromEntries(result.items.map(x=>[x.name,x.name])),item.expected,uiText('可选','Optional'));
    loaded=true;
   }catch(error){if(save.isConnected)$('#feedbackError').textContent=error.message}
   finally{save.disabled=false}
  }
  choice.onchange=show;
  show();
  save.onclick=async()=>{
   save.disabled=true;
   try{
    await api('feedback',{agent:item.agent,id:item.id,label:choice.value,critical:$('#criticalTask').checked,expected:field.hidden?'':expected.value,
                         ...(type?{traffic:type.value}:{})});
    if(save.isConnected)dialog.close();
    await render();note(uiText('已保存路由反馈','Routing feedback saved'));
   }catch(error){if(save.isConnected)$('#feedbackError').textContent=error.message}
   finally{save.disabled=false}
  };
 }
 const returnedTitle=uiText('仅返回 · 未确认注入','Returned without an injection receipt');
 const bytes=n=>Number(n).toLocaleString('en-US')+' B';
 const reads=n=>n+uiText(' 次',n===1?' read':' reads');
 const section=n=>uiText('第 '+n+' 段','Section '+n);
 function returned(x){
  const u=x.returned;
  const parts=u.initial_parts.map(section).join(uiJoin);
  const label=part=>part.startsWith('index')?uiText('目录 '+part,part==='index'?'Index':'Index from section '+part.slice(6)):section(part);
  const rows=u.reads.map(r=>`<div class="read-row"><i class="ctx-dot later"></i><div><b>${esc(label(r.part))}</b>
       <small>${dateStr(r.ts)}</small></div><span class="ctx-value">${bytes(r.bytes)}</span></div>`).join('');
  return `<section class="return-detail"><h3>${returnedTitle}</h3>
   ${deflist([[uiText('源文件','Source'),x.bytes?bytes(x.bytes):uiText('仅摘要','Summary only')],[uiText('首次返回','Initial return'),bytes(u.bytes)],
     [uiText('分段','Sections'),u.part_count?(uiText('共 '+u.part_count+' 段',u.part_count+' total')+' · '+(parts||uiText('仅目录','Index only'))):uiText('未分段','Unsegmented')],
     [uiText('补读返回','Follow-up reads'),bytes(u.extra_bytes)+' · '+reads(u.extra_count)]])}
   ${rows}${u.extra_count>u.reads.length?'<small>'+uiText('仅列最近 '+u.reads.length+' 次读取','Showing the latest '+reads(u.reads.length))+'</small>':''}
   <p>${uiText('宿主没有提供注入回执。返回量单独统计，不计入已确认的节省量。','The host did not send a receipt. These bytes are tracked separately and excluded from confirmed savings.')}</p></section>`;
 }
 function totals(u){
  if(!u?.returned_count)return '';
  return `<section class="panel" id="returnedUsage"><div class="panelhead"><h2>${returnedTitle}</h2>
    <button id="returnedRecords" class="plain">${uiText('查看返回记录','View returns')} ${icon('arrow')}</button></div>
    <div class="wrap"><b>${uiText('首次返回','Initial return')} ${bytes(u.returned_bytes)}</b><small>${u.returned_count}${uiText(' 次',u.returned_count===1?' request':' requests')}</small>
    <b>${uiText('补读返回','Follow-up reads')} ${bytes(u.returned_extra_bytes)}</b><small>${reads(u.returned_extra_count)}</small></div>
    <p class="sub">${uiText('来自无注入回执的入口，不参与上方节省量计算。','These integrations do not confirm injection. Their returns are excluded from the savings above.')}</p></section>`;
 }
 function trafficFilter(){
  return options('traffic',traffic,state.traffic,uiText('全部用途','All traffic'),uiText('记录用途','Traffic type'))+
    options('feedback',choices,state.feedback,uiText('全部反馈','All feedback'),uiText('筛选反馈','Filter feedback'));
 }
 const indicator=x=>[x.traffic==='normal'?'':text(traffic,x.traffic),x.feedback?text(choices,x.feedback):'']
      .filter(Boolean).map(esc).join(' · ');
 return {traffic,choices,form,bind,returned,totals,explanation,trafficFilter,indicator};
})();
