'use strict';
// A review always binds the original registration, its source bytes and the selected agent.
const updatesView=(()=>{
 const labels={changed:uiText('内容变更','Content changed'),healthy:uiText('正常','Up to date'),rejected:uiText('已拒绝','Rejected'),disabled:uiText('已禁用','Disabled'),snapshot:uiText('使用快照','Using snapshot'),
   missing:uiText('路径缺失','Missing path'),invalid:uiText('无法核验','Unverified'),inactive:uiText('已停用','Inactive'),moved:uiText('发现新位置','New location found')};
 const operations={accept:uiText('接受更新','Accept update'),reject:uiText('拒绝更新','Reject update'),disable:uiText('禁用此实现','Disable variant'),enable:uiText('恢复此实现','Re-enable variant'),relocate:uiText('重新关联','Relink'),rollback:uiText('切换至快照','Switch to snapshot')};
 const needsReview=i=>!['healthy','disabled'].includes(i.status) &&
     (i.status!=='snapshot'||i.upstream_status!=='healthy')||i.archive!=='verified';
 const short=s=>s?s.slice(0,10):'—';
 const params=(agent,item)=>({agent,id:item.id,revision:item.revision});
 const control=(op,caption,cls='',value='')=>`<button data-update="${op}" data-ref="${esc(value)}" class="${cls}">${esc(caption)}</button>`;
 function itemRow(item){
  const {status,upstream_status:live,permitted,disabled}=item;
  const tone=status==='healthy'?'':status==='snapshot'?'blue':status==='disabled'?'muted':
     ['missing','invalid','inactive'].includes(status)?'red':'gold';
  const sub=status!==live?'<small>'+uiText('上游 · ','Upstream · ')+esc(text(labels,live))+'</small>':'';
  const actions=[];
  if(permitted&&!disabled){
   if(['changed','rejected'].includes(live)||item.snapshot&&live==='healthy')
     actions.push(control('accept',item.snapshot?uiText('跟随上游','Follow upstream'):uiText('核对更新','Review update'),'primary'));
   if(live==='changed')actions.push(control('reject',uiText('拒绝','Reject')));
   if(live==='moved')actions.push(control('show',uiText('查看新位置','View new location'),'primary'));
  }
  actions.push(control('history',uiText('历史 · ','History · ')+item.approved,'plain'));
  if(permitted)actions.push(control(disabled?'enable':'disable',disabled?uiText('恢复','Re-enable'):uiText('禁用','Disable'),'plain'));
  const archived=({verified:uiText('快照已核验','Snapshot verified'),missing:uiText('暂无快照','No snapshot'),invalid:uiText('快照异常','Invalid snapshot')})[item.archive];
  return `<article class="versionRow" data-version-row="${item.id}">
   <div><strong>${esc(item.label)}</strong><small>${esc(item.name)} · ${esc(item.provider)}</small></div>
   <div>${chip(tone,text(labels,status))}${sub}</div>
   <div><code>${esc(item.version||short(item.sha256))}</code><small class="${item.archive==='verified'?'':'issue'}">${archived}</small></div>
   <div class="wrap">${actions.join('')}</div></article>`;
 }
 async function display(id,scan=false){
  const agent=state.agent;
  const {items}=await api('source_health',{agent,scan});
  if(id!==serial||agent!==state.agent)return;
  const count=items.filter(needsReview).length;
  const groups=new Set(items.map(i=>i.name));
  const heading=title(uiText('更新与恢复','Updates & recovery'),uiText('按实现核对指南。变更项单独隔离，同组已核验的其他实现仍可使用。','Review each variant separately. Changed guides are isolated while other verified variants remain available.'),
   clientSelect()+`<button id="checkPaths">${icon('target')}${uiText(' 查找新位置',' Find new locations')}</button>`)+
   '<div class="sourceTabs">'+btn('resolved',uiText('生效结果','Active sources'))+btn('registry',uiText('管理登记','Registrations'))+
   '<button class="current" aria-current="page" disabled>'+uiText('更新与恢复','Updates & recovery')+'</button>'+btn('discover',uiText('自动发现','Auto-discover'))+'</div>';
  const stats=`<div class="panelhead"><div><h2>${sourceCount(groups.size,' 组','group')} · ${sourceCount(items.length,' 个实现','variant')}</h2>
    <p class="sub">${count?uiText('有 '+count+' 项需关注',sourceCount(count,' 项','variant')+(count===1?' needs':' need')+' attention'):uiText('当前没有待核对项','No pending reviews')}${scan?uiText(' · 已检查可替换路径',' · alternative paths checked'):''}</p></div>
    <div class="wrap"><input type="search" id="versionQuery" aria-label="${uiText('查找实现','Find variants')}" placeholder="${uiText('搜索名称或提供方','Name or provider')}">
    ${options('versionState',{attention:uiText('需关注','Needs attention'),...labels},'',uiText('全部状态','All statuses'),uiText('版本状态','Version status'))}</div></div>`;
  page.innerHTML=heading+'<section class="panel" id="sourceHealth">'+(items.length?stats+
    '<div id="versionRows"></div>':empty('layers',uiText('暂无多实现登记','No variant groups registered'),uiText('可切换 Agent，或在自动发现中选择同名分流组。','Switch agents or use Auto-discover to select a group of variants with the same name.')))+
    '</section><p class="sub gap">'+uiText('每个实现最多保留 5 个批准版本。快照只包含登记和 SKILL.md，恢复后不会读取上游附件或覆盖源文件。','Each variant retains up to five approved versions. A snapshot contains only the registration and SKILL.md. Restoring a snapshot leaves source files intact and disables upstream attachments.')+'</p>';
  $('#checkPaths').onclick=async e=>{
   e.currentTarget.disabled=true;
   try{await display(id,true);if(id===serial)$('#client').onchange=e=>{state.agent=e.target.value;render()}}
   catch(error){note(error.message);if(id===serial)$('#checkPaths').disabled=false}
  };
  if(!items.length)return;
  items.sort((a,b)=>Number(needsReview(b))-Number(needsReview(a))||a.name.localeCompare(b.name));
  const rows=$('#versionRows');
  function list(){
   const q=$('#versionQuery').value.trim().toLowerCase(),status=$('#versionState').value;
   const filtered=items.filter(i=>(!status||(status==='attention'?needsReview(i):status===i.status))&&
    [i.name,i.label,i.provider,i.path].some(s=>s.toLowerCase().includes(q)));
   rows.innerHTML=filtered.map(itemRow).join('')||empty('target',uiText('没有匹配项','No matches'),uiText('请调整搜索词或状态。','Try a different search term or status.'));
  }
  $('#versionQuery').oninput=list;
  $('#versionState').onchange=list;
  list();
  rows.onclick=async e=>{
   const target=e.target.closest('[data-update]');
   if(!target)return;
   const item=items.find(i=>i.id===Number(target.closest('[data-version-row]').dataset.versionRow));
   const op=target.dataset.update;
   target.disabled=true;
   try{
    if(op==='history'||op==='show')await history(id,agent,item);
    else await review(id,agent,item,op);
   }catch(error){note(error.message)}
   finally{target.disabled=false}
  };
 }
 async function history(id,agent,item){
  const {versions}=await api('source_history',params(agent,item));
  if(serial!==id)return;
  const canSelect=item.permitted&&!item.disabled;
  const list=versions.map(v=>`<div class="versionEntry"><div>
    <b>${esc(v.version||short(v.sha256))}</b> ${v.active?chip('blue',uiText('当前批准','Currently approved')):''}
    <small>${dateStr(v.ts)} · ${short(v.sha256)}</small><small>${esc(v.path)}</small></div>
    ${!v.valid?chip('red',uiText('快照异常','Invalid snapshot')):canSelect&&(!v.active||item.status!=='healthy'&&!item.snapshot)?
        '<button data-restore="'+esc(v.id)+'">'+uiText('使用快照','Use snapshot')+'</button>':''}</div>`).join('');
  const alternate=item.candidates.map(c=>`<div class="versionEntry"><div>${esc(c.path)}<small>${short(c.sha256)}</small></div>
   ${canSelect?control('relocate',uiText('核对位置','Review location'),'',c.id):''}</div>`).join('');
  modal(item.label+uiText(' · 版本历史',' · Version history'),deflist([[uiText('当前路径','Current path'),item.path],[uiText('批准版本','Approved version'),item.sha256],[uiText('上游版本','Upstream version'),item.current_sha256||uiText('不可用','Unavailable')]])+
    (alternate?'<h3>'+uiText('待确认的新位置','New locations to verify')+'</h3>'+alternate:'')+'<h3 class="gap">'+uiText('最近批准的指南','Recently approved guides')+'</h3>'+
    (list||'<p>'+uiText('没有可用的快照。','No snapshots available.')+'</p>')+'<p id="updateError" class="issue" role="alert"></p>');
  dialog.querySelectorAll('[data-restore],[data-update]').forEach(el=>el.onclick=async()=>{
   el.disabled=true;
   try{
    if(el.dataset.restore)await review(id,agent,item,'rollback',{version:el.dataset.restore});
    else await review(id,agent,item,'relocate',{candidate:el.dataset.ref});
   }catch(error){$('#updateError').textContent=error.message}
   finally{el.disabled=false}
  });
 }
 async function review(id,agent,item,op,extra={}){
  const data={...params(agent,item),op,...extra};
  const result=await api('source_update_preview',data);
  if(id!==serial)return;
  const diff=result.diff.split('\n').map((line,i)=>{
   if((i===0&&(line==='--- 当前批准版本'||line==='仅换行格式发生变化。'))||(i===1&&line==='+++ 待核对版本'))line=sourceMessage(line);
   const cls=line.startsWith('+')?'addition':line.startsWith('-')?'removal':'';
   return `<span class="${cls}">${esc(line)}</span>`;
  }).join('\n');
  const changes=Object.entries(result.changes).map(([key,c])=>[key,JSON.stringify(c.before)+' → '+JSON.stringify(c.after)]);
  modal(operations[op]+' · '+item.label,`<div id="versionReview">
   ${deflist([[uiText('作用范围','Scope'),agentName(agent)+' · '+result.name],[uiText('来源路径','Source path'),result.path],[uiText('指南摘要','Guide hash'),short(result.before)+' → '+short(result.after)],...changes])}
   ${result.warnings.map(w=>'<div class="callout gap">'+esc(sourceMessage(w))+'</div>').join('')}
   ${result.diff?'<h3 class="gap">'+uiText('指南差异','Guide changes')+'</h3><pre id="versionDiff">'+diff+'</pre>':''}
   <p>${uiText('仅改变本工作区选定实现的登记和版本记录。不会改动上游、部署或其他 Agent 的配置。','Only the selected variant’s registration and version history in this workspace will change. Upstream files, deployments and other agents’ settings stay intact.')}</p>
   <p id="updateError" class="issue" role="alert"></p>
   <div class="btns">${btn('ok',uiText('取消','Cancel'))}<button id="saveUpdate" class="primary">${uiText('确认','Confirm · ')}${operations[op]}</button></div>
  </div>`);
  $('#saveUpdate').onclick=async e=>{
   e.currentTarget.disabled=true;
   try{
    await api('source_update_save',{...data,token:result.token});
    dialog.close();await render();note(uiText('版本登记已保存','Version saved'))
   }catch(error){$('#updateError').textContent=error.message}
  };
 }
 return {render:display};
})();
