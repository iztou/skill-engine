'use strict';

const evaluationView=(()=>{
 const states={unneeded:uiText('无需加载','No skill needed'),first:uiText('首次加载','First load'),cached:uiText('缓存命中','Cache hit'),
    missing:uiText('技能漏加载','Missed skill'),extra:uiText('不必要加载','Unnecessary load'),context:uiText('已有上下文','Already in context'),pending:uiText('待判定','Pending')};
 const sources={executable:uiText('可执行验收','Automated checks'),manual:uiText('人工评估','Manual review'),unknown:uiText('未验收','Unreviewed')};
 const verdicts={unknown:sources.unknown,pass:uiText('通过','Passed'),fail:uiText('未通过','Failed')};
 const rate=(n,d)=>d?(100*n/d).toFixed(1)+'%':'N/A';
 const delta=(v,unit)=>v==null?'N/A':(v>0?'+':'')+v.toLocaleString(uiLocale)+unit;
 const kind=k=>['missing','extra'].includes(k)?'blocked':k==='pending'?'none':'select';
 const outcome=x=>x.passed==null?'unknown':x.passed?'pass':'fail';
 const status=x=>verdicts[outcome(x)];
 const turns=n=>n+(n===1?' turn':' turns');
 let entries=[];
 function metrics(s){
  const c=s.counts;
  const tiles=[
   [uiText('任务通过率','Task pass rate'),s.passed,s.judged,uiText('已验收','Reviewed turns'),'target'],
   [uiText('必要技能漏加载率','Missed skill rate'),c.missing||0,s.needed,uiText('有必需技能的回合','Turns requiring a skill'),'route'],
   [uiText('不必要加载率','Unnecessary load rate'),c.extra||0,s.native,uiText('无需技能的回合','Turns needing no skill'),'layers'],
   [uiText('可复用缓存命中率','Cache hits on repeat reads'),s.repeat_hits,s.repeats,uiText('同回合重复读取相同版本','Same version, same turn'),'chart']
  ];
  const hitRate=rate(s.hits,s.reads);
  const tokens=delta(s.delta_tokens.mean,uiText(' Token',' tokens'));
  const duration=delta(s.delta_ms.mean,' ms');
  const pairs=n=>n+(n===1?' pair':' pairs');
  const breakdown=uiText(
    `全部正文读取中，${s.hits} / ${s.reads} 次命中分段缓存（${hitRate}）。相比同题无 E 组基线，平均每轮输入 ${tokens}（${s.delta_tokens.n} 对），完整耗时 ${duration}（${s.delta_ms.n} 对）。`,
    `Section cache hits · ${s.hits} / ${s.reads} reads (${hitRate}). Average change per turn compared with the same tasks without Skill Engine · Input ${tokens} (${pairs(s.delta_tokens.n)}) · Total time ${duration} (${pairs(s.delta_ms.n)})`);
  return '<div class="metrics">'+tiles.map(([title,n,d,desc,symbol])=>
   '<section class="metric"><div class="between">'+title+'<span class="badge">'+icon(symbol)+'</span></div><strong>'+rate(n,d)+'</strong><small>'+n+' / '+d+' · '+desc+'</small></section>').join('')+'</div>'+
   '<section class="panel"><div class="panelhead"><h2>'+uiText('任务分布','Turn breakdown')+'</h2><small>'+uiText(s.total+' 回合 · 正文触发率 ',turns(s.total)+' · Skill read rate ')+rate(s.triggered,s.total)+'</small></div>'+
   '<div class="wrap">'+Object.entries(states).map(([k,v])=>chip(kind(k),v+' '+(c[k]||0))).join('')+'</div>'+
   '<p>'+breakdown+'</p></section>';
 }
 function row(x,i){
  const time=x.elapsed==null?'N/A':(x.elapsed/1000).toFixed(2)+' s';
  const checks=x.checks==null?sources[x.evidence]:(x.checks-x.failures)+' / '+x.checks+uiText(' 断言',x.checks===1?' check':' checks');
  const skills=x.missing.length?uiText('缺 ','Missing ')+x.missing.join(uiJoin):x.loaded.join(uiJoin)||uiText('未读正文','No guide loaded');
  const cache=uiText(x.first+' 新解析 · '+x.cached+' 命中',x.first+' new · '+x.cached+(x.cached===1?' hit':' hits'));
  return '<tr><td>'+esc(dateStr(x.ts))+'<br><small>'+esc(agentName(x.agent))+' · #'+x.initial+'</small></td>'+
   '<td>'+chip(kind(x.state),states[x.state])+'<br><small>'+esc(skills)+'</small></td>'+
   '<td>'+status(x)+'<br><small>'+checks+'</small></td><td>'+cache+'<br><small>'+rate(x.cached,x.read_count)+'</small></td>'+
   '<td>'+time+'<br><small>'+uiText('引擎 ','Engine ')+x.engine_ms+' ms</small></td><td>'+(x.tokens==null?'N/A':x.tokens.toLocaleString(uiLocale))+'</td>'+
   '<td>'+btn('evaluate',x.evidence==='executable'?uiText('查看','View'):uiText('评估','Review'),'','plain',i)+'</td></tr>';
 }
 async function show(id){
  const p=await api('evaluation',{agent:state.filter,days:state.days,state:state.grade,evidence:state.evidence,offset:state.offset,limit:15});
  if(id!==serial)return;
  entries=p.items;
  const heading=uiText('任务是否通过和技能是否需要分别判断。未验收的零读取不计入无需加载。',
    'Review task success and the need for skills separately. Unreviewed turns with no reads stay pending.');
  const columns=[uiText('时间与回合','Time / turn'),uiText('路由结果','Routing result'),uiText('验收','Review'),uiText('正文缓存','Guide cache'),
    uiText('完整耗时','Total time'),uiText('输入 Token','Input tokens'),uiText('操作','Action')];
  const position=uiText('共 '+p.total+' 条 · 第 '+(1+state.offset/15)+' 页',turns(p.total)+' · Page '+(1+state.offset/15));
  page.innerHTML=title(uiText('任务评价','Task Evaluation'),heading,go('hybrid',uiText('调用明细','View calls')))+
   '<div class="filters">'+filterSelect()+daysSelect()+options('evidence',sources,state.evidence,uiText('全部依据','All evidence'),uiText('验收依据','Review method'))+'</div>'+
   metrics(p.stats)+'<section class="panel flush"><div class="panelhead"><h2>'+uiText('回合明细','Turn details')+'</h2>'+options('grade',states,state.grade,uiText('全部状态','All statuses'),uiText('回合状态','Turn status'))+'</div>'+
   (entries.length?table(columns,entries.map(row)):empty('target',uiText('暂无匹配的回合','No matching turns'),uiText('可调整验收依据或状态。','Try another review method or turn status.')))+
   '<div class="pager"><small>'+position+'</small><div class="row"><button id="prev" '+(!state.offset?'disabled':'')+'>'+uiText('上一页','Previous')+'</button><button id="next" '+(state.offset+15>=p.total?'disabled':'')+'>'+uiText('下一页','Next')+'</button></div></div></section>'+
   '<div class="callout">'+uiText('同一回合可能既有首次解析也有缓存命中，明细分别计数。漏加载按本轮要求核对，未要求重新读取时不要把已在上下文中的技能标为必需。没有分母或基线时显示 N/A。输入 Token 含缓存及工具往返。',
    'New parses and cache hits are counted separately within each turn. Mark a skill already in context as required only when the task demands a fresh read. N/A means there is no denominator or baseline. Input tokens include cached content and tool exchanges.')+'</div>';
  $('#prev').onclick=()=>{state.offset-=15;render()};
  $('#next').onclick=()=>{state.offset+=15;render()};
 }
 function open(i){
  const x=entries[i];
  const req=x.expected==null?'unknown':x.expected.length?'required':'native';
  const details=deflist([[uiText('回合','Turn'),x.batch],[uiText('已核对的前序回合','Verified prior turn'),x.prior?'#'+x.prior:'—'],
    [uiText('已读取','Loaded'),x.loaded.join(uiJoin)||uiText('无','None')],[uiText('缺少','Missing'),x.missing.join(uiJoin)||uiText('无','None')],
    [uiText('返回量','Returned'),x.returned+' B']]);
  if(x.evidence==='executable'){
   modal(sources.executable+' · #'+x.initial,details+deflist([
    [uiText('所需技能','Required skills'),x.expected?.join(uiJoin)||uiText('无需技能','None required')],
    [uiText('结果','Result'),status(x)+' · '+(x.checks-x.failures)+' / '+x.checks],
    [uiText('输入差值','Input difference'),delta(x.baseline_tokens==null||x.tokens==null?null:x.tokens-x.baseline_tokens,uiText(' Token',' tokens'))],
    [uiText('耗时差值','Time difference'),delta(x.baseline_ms==null||x.elapsed==null?null:Math.round(x.elapsed-x.baseline_ms),' ms')]]));
   return;
  }
  const needs={unknown:uiText('暂不确定','Undecided'),native:states.unneeded,required:uiText('必须加载','Required')};
  modal(uiText('评估回合 #','Review turn #')+x.initial,details+
   '<p>'+uiText('是否必须在本轮读取技能正文？','Did this turn require a skill read?')+'</p>'+options('need',needs,req,null,uiText('技能需求','Skill requirement'))+
   '<div id="expectedRow"><p>'+uiText('每行一个技能名，指定版本时用 技能名@版本标签。','Enter one skill per line. Use name@label to specify a version.')+
   '</p><textarea id="expected" rows="3" aria-label="'+uiText('必需技能','Required skills')+'">'+esc((x.expected||[]).join('\n'))+'</textarea></div>'+
   '<p>'+uiText('任务完成质量','Task outcome')+'</p>'+options('quality',verdicts,outcome(x),null,uiText('验收结果','Review result'))+
   '<p id="evalError" role="alert"></p><div class="btns">'+btn('ok',uiText('取消','Cancel'))+'<button class="primary" id="saveEvaluation">'+uiText('保存评估','Save review')+'</button></div>');
  $('#need').onchange=()=>{$('#expectedRow').hidden=$('#need').value!=='required'};
  $('#need').onchange();
  $('#saveEvaluation').onclick=async()=>{
   const need=$('#need').value,quality=$('#quality').value;
   const expected=need==='unknown'?null:need==='native'?[]:$('#expected').value.split('\n').map(v=>v.trim()).filter(Boolean);
   if(need==='required'&&!expected.length){$('#evalError').textContent=uiText('请填写至少一个必需技能名。','Enter at least one required skill.');return}
   try{
    await api('evaluate',{initial:x.initial,batch:x.batch,expected,passed:quality==='unknown'?null:quality==='pass'});
    dialog.close();state.offset=0;await render();note(uiText('评估已保存','Review saved'));
   }catch(e){$('#evalError').textContent=e.message}
  };
 }
 return {show,open};
})();
