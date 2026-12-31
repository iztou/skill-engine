'use strict';
// Render only server-measured byte counts. Old file reads are never estimates of context usage.
const usageView = (() => {
 const loading = {
  cooperative:uiText('按子任务选读','Subtask selection'),returned:uiText('仅返回','Returned only'),
  measured:uiText('已计量','Measured'),segmented:uiText('分段注入','Segmented injection'),full:uiText('完整注入','Full injection'),
  extra:uiText('含按需补读','With follow-up reads'),over:uiText('超出全文','Over full text'),unmeasured:uiText('未计量','Unmeasured')
 };
 const sourceLabel=uiText('源文件','Source'), initialLabel=uiText('首次注入','Initial injection'), extraLabel=uiText('按需补读','Follow-up reads');
 const totalLabel=uiText('实际合计','Actual total'), savingsLabel=uiText('净节省','Net savings'), fullLabel=uiText('完整正文','Full text');
 const skillLabel=uiText('技能 / 实现','Skill / implementation'), contextLabel=uiText('上下文用量','Context usage');
 const indexOnly=uiText('仅目录','Index only'), selectReads=uiText('选读与补读','Selected and follow-up reads');
 const number = v => Number(v).toLocaleString('en-US');
 const bytes = n => number(n)+' B';
 const units = (n,zh,en) => number(n)+uiText(zh,' '+en+(n===1?'':'s'));
 const readCount = n => units(n,' 次','read');
 const percent = n => n===null?'—':Math.abs(n).toLocaleString('en-US',{maximumFractionDigits:2})+'%';
 function partName(n){
  if(String(n)==='index')return uiText('目录','Index');
  if(String(n).startsWith('index:')){
   const start=String(n).slice(6);
   return uiText('目录 · 从第 '+start+' 段起','Index · from section '+start);
  }
  return uiText('第 '+n+' 段','Section '+n);
 }
 const link = (id,label) => btn('linkedRecord',label||(uiText('记录 #','Record #')+id),'','plain record-link',id);
 const titleOf = x => x.usage?.label||x.label||x.provider||'';
 const guide = x => '<div class="guide-name" title="'+esc([x.skill||x.name,x.provider,x.usage?.label||x.label].filter(Boolean).join(' / '))+'"><b class="code">'+esc(x.skill||x.name||'—')+'</b>'+
    (titleOf(x)?'<small>'+esc(titleOf(x))+'</small>':'')+'</div>';
 const value = (n,sub='') => '<span class="ctx-value">'+bytes(n)+'</span>'+(sub?'<small>'+esc(sub)+'</small>':'');
 function difference(u,legacy=false) {
  const base=legacy?u.legacy_bytes:u.baseline_bytes;
  const saved=base-u.total_bytes;
  const over=legacy?uiText('超出旧版','Over legacy cap'):loading.over;
  return {base,saved,rate:legacy?(base?Math.round(10000*saved/base)/100:null):u.saved_pct,
          title:saved<0?over:savingsLabel,cls:saved<0?'negative':saved===0?'flat':'positive'};
 }
 function saving(u,legacy=false){
  const v=difference(u,legacy);
  return '<div class="saving '+v.cls+'"><b>'+(v.saved<0?uiText('超出 ','Over '):'')+percent(v.rate)+'</b><small>'+bytes(Math.abs(v.saved))+'</small></div>';
 }
 function bar(u,v){
  const width=Math.max(v.base,u.total_bytes,1);
  const segments=[['first',initialLabel,u.injected_bytes],['later',extraLabel,u.extra_bytes],
                  ['left',uiText('节省','Saved'),Math.max(0,v.saved)]];
  const label=segments.map(x=>x[1]+' '+bytes(x[2])).join(uiText('，',', '));
  return '<div class="context-bar" role="img" aria-label="'+label+'">'+
    segments.map(([css,title,n])=>n?'<i class="'+css+'" title="'+title+' '+bytes(n)+'" style="width:'+100*n/width+'%"></i>':'').join('')+
    (v.saved<0?'<i class="overflow-mark" title="'+uiText('超出 ','Over by ')+bytes(-v.saved)+'" style="width:'+100*(-v.saved)/width+'%"></i>':'')+'</div>';
 }
 function cell(title,n,cls='',hint=''){
  return '<div class="context-cell"><span>'+(cls?'<i class="ctx-dot '+cls+'"></i>':'')+title+'</span><strong>'+number(n)+' <small>B</small></strong>'+(hint?'<small>'+hint+'</small>':'')+'</div>';
 }
 function figures(u,v,detail=false){
  return '<div class="context-figures">'+cell(sourceLabel,u.source_bytes,'',detail?uiText('含文件头','Includes front matter'):uiText('按每次读取累加','Sum of all reads'))+
     cell(initialLabel,u.injected_bytes,'first',detail?(u.part_count?uiText('含目录和补读入口','Includes index and read command'):fullLabel):units(u.count,' 次注入','injection'))+
     cell(extraLabel,u.extra_bytes,'later',units(u.extra_count,' 次成功读取','successful read'))+
     cell(totalLabel,u.total_bytes,'',uiText('首次注入 + 补读','Initial + follow-up'))+
     '<div class="context-cell ctx-savings '+v.cls+'"><span>'+v.title+'</span><strong>'+percent(v.rate)+'</strong><small>'+bytes(Math.abs(v.saved))+'</small></div></div>';
 }
 function summary(u){
  if(!u?.count)return '<section class="panel context-panel" id="contextSummary"><h2>'+contextLabel+'</h2><p class="muted">'+
    uiText('当前范围没有已计量的桌面注入。','No measured desktop injections match these filters.')+
    (u?.unmeasured?uiText('另有 '+u.unmeasured+' 次只记录了源文件大小，已排除。',' Excluded '+readCount(u.unmeasured)+' with file size only.'):'')+'</p></section>';
  const legacy=state.basis==='legacy', v=difference(u,legacy);
  const controls='<div class="ctx-switch" role="group" aria-label="'+uiText('节省量对照基准','Savings baseline')+'">'+
   [['full',fullLabel],['legacy',uiText('旧版 12,000 B 上限','Legacy 12,000 B cap')]].map(([k,label])=>'<button data-action="basis" data-value="'+k+'" aria-pressed="'+(state.basis===k)+'">'+label+'</button>').join('')+'</div>';
  const breakdown=uiText('已计量 '+u.count+' 次 · 分段 '+u.segmented+' 次 · 完整 '+(u.count-u.segmented)+' 次',
    u.count+' measured · '+u.segmented+' segmented · '+(u.count-u.segmented)+' full');
  return '<section class="panel context-panel" id="contextSummary"><div class="panelhead"><h2>'+contextLabel+'</h2>'+controls+'</div>'+
   figures(u,v)+bar(u,v)+'<div class="ctx-caption"><span>'+ (legacy?uiText('按旧版截断后注入','With legacy truncation'):uiText('一次性注入完整正文','Full text in one injection'))+
   ' <b>'+bytes(v.base)+'</b></span><span class="'+v.cls+'">'+v.title+' <b>'+bytes(Math.abs(v.saved))+'</b></span></div>'+
   '<div class="ctx-foot"><span>'+breakdown+(u.unmeasured?uiText(' · 另有 '+u.unmeasured+' 次正文读取未计量',' · '+units(u.unmeasured,'','unmeasured read')):'')+
   '</span>'+btn('usageLogs',uiText('查看计量记录','View measured requests'),'arrow','plain','all')+'</div></section>';
 }
 let groups=[];
 function bySkill(u){
  groups=u?.skills||[];
  if(!groups.length)return '';
  const legacy=state.basis==='legacy';
  const rows=groups.map((g,i)=>'<tr><td>'+guide(g)+'</td><td>'+g.count+uiText(' 次','')+'</td><td>'+value(g.source_bytes)+'</td><td>'+value(g.injected_bytes)+'</td><td>'+
   value(g.extra_bytes,g.extra_count?readCount(g.extra_count):'')+'</td><td>'+value(g.total_bytes)+'</td><td>'+saving(g,legacy)+'</td><td>'+btn('usageLogs',uiText('记录','Log'),'arrow','plain',i)+'</td></tr>');
  return '<section class="panel flush context-skills" id="contextSkills"><div class="panelhead"><h2>'+uiText('按技能与实现统计','Usage by skill and implementation')+'</h2><small>'+
   uiText('按实际合计排序 · ','Sorted by actual total · ')+units(groups.length,' 个实现','implementation')+'</small></div>'+
   table([skillLabel,uiText('注入','Injections'),sourceLabel,initialLabel,extraLabel,totalLabel,savingsLabel,''],rows)+
   '<div class="ctx-notes">'+uiText('按 UTF-8 字节计。完整正文基准剔除文件头，保留注入边界和转义。补读归到首次注入日，重复读取及目录查询均累计。未计量记录不参与比较。',
     'Measured in UTF-8 bytes. Full text excludes front matter and includes delimiters and escaping. Follow-up reads count toward the initial injection date, including repeated reads and index lookups. Unmeasured requests are excluded.')+'</div></section>';
 }
 function segmentSummary(ids){
  if(!ids.length)return indexOnly;
  const list=ids.join(uiJoin);
  return uiText('第 '+list+' 段',(ids.length===1?'Section ':'Sections ')+list);
 }
 function extraSummary(u){
  if(!u.extra_count)return '';
  if(u.extra_count===1&&u.reads.length)return partName(u.reads[0].part);
  return readCount(u.extra_count);
 }
 function continued(x){
  return (x.continued||[]).reduce((n,r)=>n+r.bytes,0);
 }
 // Initial summaries, index-only responses and body delivery receipts are separate measures.
 const deliveryState={verified:uiText('已确认','Confirmed'),returned:loading.returned,pending:uiText('缺回执','No receipt')};
 const choiceState={
  offered:['gold',uiText('待选择','Awaiting selection')],unselected:['gray',uiText('未选','Unselected')],declined:['gray',uiText('已放弃','Declined')],
  resident:['resident',uiText('常驻','Resident')],blocked:['blocked',uiText('已禁止','Blocked')],selected:['select',uiText('已选','Selected')],
  summary:['blue',uiText('仅摘要','Summary only')],index_only:['blue',indexOnly],none:['gray',uiText('未命中','No match')]
 };
 const choiceTotal=c=>c.initial_bytes+c.extra_bytes;
 const choiceReasons={independent_tasks:uiText('按独立子任务分别判断','Evaluate each subtask independently'),no_authorized_target:uiText('没有获准使用的实现','No authorized implementation'),
  cannot_choose:uiText('当前入口无法选读，已跳过不确定项','This integration cannot select a candidate. Ambiguous items were skipped.'),
  budget:uiText('剩余额度不足，未提供内容。','Insufficient budget to return content.'),
  implementation_unavailable:uiText('当前环境不支持该实现','Unsupported in this environment'),explicit_version:uiText('任务指定了实现','The task specified an implementation')};
 const reasonName=key=>Object.hasOwn(choiceReasons,key)?choiceReasons[key]:text(reasons,key);
 function choiceOutcome(c){
  const chips=[];
  if(c.selected)chips.push(chip('select',uiText('已选 ','Selected ')+c.selected));
  if(c.resident)chips.push(chip('resident',uiText('常驻 ','Resident ')+c.resident));
  if(c.blocked)chips.push(chip('blocked',uiText('禁止 ','Blocked ')+c.blocked));
  for(const status of ['offered','declined','index_only','summary']){
   if(c.groups.some(g=>g.candidates.some(item=>item.status===status)))chips.push(chip(...choiceState[status]));
  }
  return chips.join(' ')||chip('gray',uiText('未加载','No load'));
 }
 function choiceSaving(c){
  if(!c.source_bytes||!Number.isFinite(c.saved_bytes))return '';
  if(!c.saved_bytes)return '<span class="flat">'+uiText('与源文件等量','Same as source')+'</span>';
  return '<span class="'+(c.saved_bytes<0?'negative':'positive')+'">'+
   (c.saved_bytes<0?uiText('超出源文件 ','More than source by '):uiText('比源文件少 ','Less than source by '))+bytes(Math.abs(c.saved_bytes))+'</span>';
 }
 function choiceFigures(c){
  const initialIndex=c.initial_bytes-c.summary_bytes-c.initial_body_bytes;
  const figures=cell(sourceLabel,c.source_bytes,'',uiText('已读取的实现','Implementations read'))+
   cell(uiText('初始摘要','Initial summary'),c.summary_bytes,'first')+cell(uiText('初始正文','Initial text'),c.initial_body_bytes,'first')+
   cell(selectReads,c.extra_bytes,'later',units(c.read_count,' 次读取','read'))+
   cell(uiText('合计','Total'),choiceTotal(c),'',choiceSaving(c));
  return '<div class="context-figures">'+figures+'</div>'+
   '<div class="choice-breakdown"><span>'+uiText('初始目录 ','Initial index ')+bytes(initialIndex)+'</span>'+
   '<span>'+uiText('选读 ','Selected ')+bytes(c.select_bytes)+'</span><span>'+uiText('补读 ','Follow-up ')+bytes(c.read_bytes)+'</span>'+
   '<span>'+uiText('单独返回的目录共 ','Standalone indexes ')+bytes(c.index_bytes)+'</span></div>'+
   '<div class="choice-breakdown"><b>'+uiText('正文回执','Text receipts')+'</b><span>'+deliveryState.verified+' '+bytes(c.verified_bytes)+'</span>'+
   '<span>'+loading.returned+' '+bytes(c.returned_bytes)+'</span><span>'+uiText('首轮缺回执 ','Missing initial receipts ')+bytes(c.pending_bytes)+'</span>'+
   (c.unverified_reads?'<span class="negative">'+units(c.unverified_reads,' 次读取缺回执','read')+uiText('',' without a receipt')+'</span>':'')+'</div>';
 }
 function choiceSummary(c){
  if(!c?.requests)return '';
  return '<section class="panel context-panel" id="choiceSummary">'+
   '<div class="panelhead"><div><h2>'+loading.cooperative+'</h2><small>'+units(c.requests,' 次请求','request')+' · '+units(c.tasks,' 个子任务','subtask')+
   ' · '+units(c.candidates,' 项实现','implementation')+'</small></div>'+btn('choiceLogs',uiText('查看选读记录','View selections'),'arrow','plain')+'</div>'+
   '<div class="choice-counts">'+[uiText('候选 ','Offered ')+number(c.offered),uiText('已选 ','Selected ')+number(c.selected),uiText('放弃 ','Declined ')+number(c.declined),
     uiText('常驻 ','Resident ')+number(c.resident),uiText('禁止 ','Blocked ')+number(c.blocked),uiText('预算受限 ','Budget limited ')+number(c.budget_limited)].map(x=>'<span>'+x+'</span>').join('')+'</div>'+
   choiceFigures(c)+'<div class="ctx-foot">'+uiText('每次请求的子任务共享 12,000 B 选读与补读额度。合计包括摘要、正文、目录和包装。仅返回和缺回执的内容不计入已确认正文。',
     'Subtasks share a 12,000 B budget per request for selected and follow-up reads. Totals include summaries, text, indexes and wrappers. Confirmed text excludes returns without a receipt.')+'</div></section>';
 }
 function choiceBudget(c){
  const meter=(label,n,max)=>'<div><div class="ctx-caption"><span>'+label+'</span><b>'+bytes(n)+' / '+bytes(max)+
    '</b></div><progress aria-label="'+label+'" max="'+max+'" value="'+n+'"></progress></div>';
  return '<div class="choice-budget">'+meter(uiText('首轮','Initial')+(c.initial_bytes?' · '+deliveryState[c.initial_state]:''),c.initial_bytes,6000)+
   meter(uiText('共享选读与补读','Shared read budget'),c.extra_bytes,12000)+'</div>';
 }
 function choiceOption(group,item){
  const badge=choiceState[item.status]||choiceState.none;
  const source=[item.mode==='resident'&&item.status!=='resident'?choiceState.resident[1]:'',item.provider,item.version,item.source_bytes?sourceLabel+' '+bytes(item.source_bytes):'',
     item.part_count?uiText('共 ','')+units(item.part_count,' 段','section'):''].filter(Boolean).join(' · ');
  const reads=item.reads.map(r=>{
   const operation=r.part==='start'?uiText('选读','Selection'):uiText('补读','Follow-up');
   const label=r.parts.length?segmentSummary(r.parts):r.part==='start'?indexOnly:partName(r.part);
   return '<div class="read-row"><i class="ctx-dot later"></i><div><b>'+operation+' · '+esc(label)+'</b>'+
    '<small>'+dateStr(r.ts)+' · '+esc(deliveryState[r.state])+'</small></div>'+value(r.bytes)+'</div>';
  }).join('');
  const title=group.id+' · '+item.skill+' · '+(item.label||item.slot);
  const feedback=uiText(title+' 的反馈','Feedback for '+title);
  const saveFeedback=uiText('保存 '+title+' 的反馈','Save feedback for '+title);
  return '<div class="choice-option" data-task="'+esc(group.id)+'" data-slot="'+esc(item.slot)+'">'+
   '<div class="choice-heading"><div><b class="code">'+esc(item.skill)+'</b> '+esc(item.label)+
   (source?'<small>'+esc(source)+'</small>':'')+'</div><div class="choice-tags">'+chip(...badge)+
   (item.revoked?chip('blocked',uiText('补读已禁止','Follow-up blocked')):'')+'</div></div>'+reads+
   '<div class="choice-feedback"><select aria-label="'+esc(feedback)+'">'+
   opts(decisionsView.choices,item.feedback,uiText('尚未评价','Unrated'))+'</select><button aria-label="'+esc(saveFeedback)+'">'+uiText('保存反馈','Save feedback')+'</button>'+
   '<small role="status"></small></div></div>';
 }
 function choiceDetails(c){
  const tasks=c.groups.map((group,i)=>{
   const status=group.decision==='blocked'?chip(...choiceState.blocked):group.decision==='none'?chip(...choiceState.none):'';
   const note=group.summary_bytes?uiText('初始摘要 ','Initial summary ')+bytes(group.summary_bytes):
    group.parts.length?uiText('初始正文 ','Initial text ')+bytes(group.initial_bytes)+' · '+segmentSummary(group.parts):
    group.initial_bytes?indexOnly+' '+bytes(group.initial_bytes):uiText('无首轮内容','No initial content');
   const head='<div class="choice-heading"><h3>'+uiText('子任务 ','Subtask ')+(i+1)+
    (group.decision==='ambiguous'?' · '+units(group.candidates.length,' 个候选','candidate'):'')+'</h3>'+status+
    (group.limited||group.reason==='budget'?chip('gold',uiText('预算受限','Budget limited')):'')+'<small>'+esc(note)+'</small></div>';
   const contents=group.candidates.map(item=>choiceOption(group,item)).join('')||
    '<p>'+esc(reasonName(group.reason))+'</p>';
   return '<section class="choice-task">'+head+contents+'</section>';
  }).join('');
  return '<div id="choiceDetail">'+choiceBudget(c)+choiceFigures(c)+tasks+'</div>';
 }
 function bindChoices(item){
  for(const row of dialog.querySelectorAll('.choice-option')){
   const select=row.querySelector('select'), save=row.querySelector('button'), message=row.querySelector('[role=status]');
   let previous=select.value;
   select.onchange=()=>{save.disabled=select.value===previous;message.textContent=''};
   select.onchange();
   save.onclick=async()=>{
    select.disabled=save.disabled=true;
    message.className='';
    message.textContent=uiText('保存中…','Saving…');
    try{
     await api('choice_feedback',{agent:item.agent,id:item.id,task:row.dataset.task,slot:Number(row.dataset.slot),label:select.value});
     previous=select.value;
     message.textContent=previous?uiText('已保存','Saved'):uiText('已清除','Cleared');
    }catch(error){
     message.className='negative';
     message.textContent=error.message;
    }finally{select.disabled=false;save.disabled=select.value===previous}
   };
  }
 }
 function choiceCells(c,source){
  const active=c.groups.flatMap(g=>g.candidates).filter(i=>['selected','resident','index_only','summary'].includes(i.status));
  const names=active.map(i=>[i.skill,i.label].filter(Boolean).join(' / ')).join(' · ');
  const description=names||[c.offered?uiText('候选 ','Offered ')+c.offered:'',c.blocked?uiText('禁止 ','Blocked ')+c.blocked:''].filter(Boolean).join(' · ')||uiText('未加载','No load');
  return '<td><div class="guide-name" title="'+esc(description)+'"><b>'+units(c.tasks,' 个子任务','subtask')+'</b><small>'+esc(description)+'</small></div></td>'+
   '<td><div class="choice-chips">'+choiceOutcome(c)+'</div><small>'+esc(text(sources,source))+'</small></td>'+
   '<td>'+(c.source_bytes?value(c.source_bytes):'—')+'</td>'+
   '<td>'+value(c.initial_bytes,c.initial_bytes?deliveryState[c.initial_state]:'')+'</td>'+
   '<td>'+value(c.extra_bytes,c.read_count?units(c.read_count,' 次读取','read'):'')+'</td><td>'+(choiceSaving(c)||'—')+'</td>';
 }
 function records(items){
  if(!items.length)return empty('logs',uiText('没有符合条件的记录','No matching records'),uiText('调整筛选条件后重试。','Adjust the filters and try again.'));
  const rows=items.map((x,i)=>{
   const u=x.usage, sent=x.returned, cross=x.continued?.[0];
   const paused=sent?loading.returned:x.bytes?loading.unmeasured:'—';
   const context=decisionsView.indicator(x);
   const timing='<span class="event-time">'+dateStr(x.ts)+'</span><small>#'+x.id+' · '+esc(agentName(x.agent))+'</small>'+(context?'<small>'+context+'</small>':'');
   const name=x.skill?guide(x):cross?'<b class="code">'+esc(cross.skill)+'</b><small>'+uiText('续读自 #','Continued from #')+cross.event_id+'</small>':'<span class="muted">—</span>';
   const ref=cross?'<small class="ctx-related">'+uiText('补读归入 #','Counted in #')+cross.event_id+'</small>':'';
   const cells=x.cooperation?choiceCells(x.cooperation,x.source):'<td>'+name+'</td><td>'+chip(x.decision,decisions[x.decision])+
     '<small>'+esc(text(sources,x.source))+'</small></td><td>'+(x.bytes?value(x.bytes):'—')+'</td><td>'+
     (u?value(u.injected_bytes,u.part_count?segmentSummary(u.initial_parts):fullLabel):sent?value(sent.bytes,loading.returned):'<span class="muted">'+paused+'</span>')+
     '</td><td>'+(u?value(u.extra_bytes,extraSummary(u))+ref:sent?value(sent.extra_bytes,loading.returned+' · '+readCount(sent.extra_count)):cross?value(continued(x))+ref:'—')+'</td><td>'+(u?saving(u):'—')+'</td>';
   return '<tr data-event="'+i+'" data-route="'+x.id+'"><td>'+timing+'</td>'+cells+'<td class="event-ms">'+x.elapsed_ms.toFixed(1)+' ms</td><td>'+btn('detail',uiText('详情','Details'),'','plain',i)+'</td></tr>';
  });
  const mixed=items.some(x=>x.cooperation);
  return '<div class="route-table">'+table([uiText('时间 / Agent','Time / agent'),skillLabel,uiText('决策 / 来源','Decision / source'),sourceLabel,uiText('首次注入 / 返回','Initial bytes'),
   mixed?selectReads:extraLabel,mixed?uiText('用量差异','Difference'):uiText('净节省 · 对比全文','Saved vs. full text'),uiText('耗时','Time'),''],rows)+'</div>';
 }
 function sectionMap(u){
  if(!u.part_count||u.part_count>64)return '';
  const extra=new Set(u.reads.map(r=>Number(r.part)));
  return '<div class="segment-map" aria-label="'+uiText('分段分布','Section map')+'">'+Array.from({length:u.part_count},(_,i)=>{
    const n=i+1, a=u.initial_parts.includes(n), b=extra.has(n);
    const title=partName(n)+' '+(a&&b?uiText('首次注入并补读','Injected and read again'):a?initialLabel:b?extraLabel:uiText('未加载','Not loaded'))+' '+(u.titles?.[n]||'');
    return '<span class="'+(a?'first':'')+(b?' later':'')+'" title="'+esc(title)+'" aria-label="'+esc(title)+'">'+n+'</span>';
   }).join('')+'</div>';
 }
 function timeline(x){
  const u=x.usage;
  if(!u.part_count)return '<div class="ctx-whole">'+uiText('正文已完整注入，无分段。','The entire guide was injected in one pass.')+'</div>';
  const loaded=new Set();
  const row=(part,primary,ts,count,related)=>{
   const label=partName(part), title=u.titles?.[part];
   const dup=loaded.has(part);
   loaded.add(part);
   return '<div class="read-row"><i class="ctx-dot '+(primary?'first':'later')+'"></i><div><b>'+esc(primary?initialLabel:uiText('补读','Follow-up'))+' · '+esc(label)+'</b>'+
       (dup?'<span class="repeat">'+uiText('重复','Repeat')+'</span>':'')+(title?'<span class="part-title">'+esc(title)+'</span>':'')+
       '<small>'+dateStr(ts)+(related?' · '+link(related,uiText('追问 #','Follow-up #')+related):'')+'</small></div>'+(count?'<span class="ctx-value">'+bytes(count)+'</span>':'')+'</div>';
  };
  const counts=uiText('共 '+u.part_count+' 段 · 补读 '+u.extra_count+' 次',units(u.part_count,'','section')+' · '+units(u.extra_count,'','follow-up read'));
  const head='<div class="ctx-subhead"><h3>'+uiText('分段明细','Section details')+'</h3><small>'+counts+'</small></div>';
  const trimmed=u.extra_count>u.reads.length;
  return head+(trimmed?'':sectionMap(u))+'<div class="read-list">'+
    (u.initial_parts.length?u.initial_parts.map(n=>row(String(n),true,x.ts)).join(''):'<small>'+uiText('首次只发送目录','Only the index was sent initially')+'</small>')+
    (trimmed?'<small>'+uiText('仅列出最近 '+u.reads.length+' 次补读，合计包含全部。','Showing the latest '+readCount(u.reads.length)+'. Totals include all follow-up reads.')+'</small>':'')+
    u.reads.map(r=>row(r.part,false,r.ts,r.bytes,r.turn_event)).join('')+'</div>'+
    (!Object.keys(u.titles||{}).length?'<p class="ctx-hint">'+uiText('当前无法核对这一版本的标题，已保留当时的段号。',
      'Section titles for this version could not be verified. The original section numbers are shown.')+'</p>':'');
 }
 function details(x){
  const u=x.usage, other=x.continued||[];
  let body='';
  if(x.cooperation){
   body=choiceDetails(x.cooperation);
  }else if(u){
   const v=difference(u), old=difference(u,true);
   const oldBase=bytes(old.base), change=bytes(Math.abs(old.saved));
   const comparison=uiText('旧版单次最多注入 12,000 B，本次对照量为 '+oldBase+'。计入补读后，'+(old.saved<0?'多用 ':old.saved>0?'节省 ':'差值为 ')+change+'。',
     'The legacy 12,000 B cap would have allowed '+oldBase+'. Including follow-up reads, this request '+(old.saved<0?'used '+change+' more':old.saved>0?'saved '+change:'used the same amount')+'.');
   body='<div class="ctx-detail-title"><h3>'+contextLabel+'</h3><small>'+uiText('UTF-8 字节','UTF-8 bytes')+'</small></div>'+figures(u,v,true)+bar(u,v)+
    '<div class="ctx-caption"><span>'+fullLabel+' '+bytes(v.base)+'</span><span>'+v.title+' '+bytes(Math.abs(v.saved))+'</span></div>'+
    '<p class="ctx-hint">'+comparison+'</p>'+timeline(x);
  }else if(x.returned){
   body=decisionsView.returned(x);
  }else if(x.bytes){
   body='<div class="ctx-unmetered">'+sourceLabel+' '+bytes(x.bytes)+' · '+loading.unmeasured+'<p>'+uiText('只记录了文件大小，无法核实注入与补读量，已排除在节省统计之外。',
     'Only the file size was recorded. Injection and follow-up reads could not be verified, so this request is excluded from savings.')+'</p></div>';
  }
  if(other.length){
   body+='<div class="ctx-subhead"><h3>'+uiText('本轮沿用的技能','Skills carried over')+'</h3><small>'+uiText('已计入原始路由','Counted in the original request')+'</small></div>'+other.map(r=>'<div class="read-row"><i class="ctx-dot later"></i><div><b>'+
     esc(r.label||r.skill)+' · '+esc(partName(r.part))+'</b> '+link(r.event_id,uiText('查看 #','View #')+r.event_id)+'</div>'+value(r.bytes)+'</div>').join('');
  }
  const meta=deflist([[uiText('时间','Time'),new Date(x.ts*1000).toLocaleString(uiLocale)],['Agent',agentName(x.agent)],
   [uiText('请求来源','Request source'),text(sources,x.source)],[uiText('技能','Skill'),x.skill||'—'],
   [uiText('技能来源','Skill source'),originName({kind:x.origin_kind,provider:x.provider})],[uiText('技能版本','Skill version'),x.version||'—'],
   [uiText('原因','Reason'),reasonName(x.reason)],[uiText('检索模式','Search mode'),x.retrieval==='hybrid'?uiText('混合检索','Hybrid search'):uiText('关键词','Keywords')],
   [uiText('首选分数','Top score'),x.score??'—'],[uiText('检索耗时','Search time'),x.elapsed_ms+' ms'],[uiText('输入长度','Input length'),units(x.query_chars,' 字符','character')]]);
  const headline=x.cooperation?'<b>'+units(x.cooperation.tasks,' 个子任务','subtask')+'</b>'+choiceOutcome(x.cooperation):
   chip(x.decision,decisions[x.decision])+(x.skill?guide(x):'<small>'+esc(reasonName(x.reason))+'</small>');
  return '<div id="contextDetail"><div class="ctx-route">'+headline+'</div>'+
   body+decisionsView.form(x)+'<div class="ctx-subhead"><h3>'+uiText('路由信息','Routing details')+'</h3></div>'+meta+'<div class="callout">'+
   uiText('不保存任务和技能正文。分段标题仅在查看时从获准的同一版本读取。',
     'The log omits task and guide text. Section titles are read on demand from the same authorized version.')+'</div></div>';
 }
 let seq=0;
 async function open(id){
  const revision=++seq;
  try{
   const item=await api('record',{id:Number(id)});
   if(revision!==seq)return;
   modal(uiText('路由记录 #','Routing record #')+item.id,details(item));
   decisionsView.bind(item);
   if(item.cooperation)bindChoices(item);
   dialog.scrollTop=0;
  }catch(err){note(err.message)}
 }
 function drill(index){
  const group=groups[Number(index)];
  Object.assign(state,{loading:'measured',offset:0,decision:'',skill:group?.name||'',group:group?{label:group.label,provider:group.provider}:null});
  navigate('logs');
 }
 return {loading,summary,choiceSummary,bySkill,records,open,drill};
})();
