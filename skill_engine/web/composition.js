'use strict';

// Composition actions always start with a fresh preview. The server binds the token
// to the member bytes, existing deployments and the proposed change.
const compositionView=(()=>{
 const states={
  available:['blue',uiText('可以组合', 'Ready to combine')],
  unavailable:['gray',uiText('缺少来源', 'Missing sources')],
  synced:['',uiText('已同步', 'Up to date')],
  pending:['gold',uiText('待同步', 'Update available')],
  blocked:['red',uiText('需要核对', 'Review needed')],
  restored:['gray',uiText('已解除', 'Restored')],
  interrupted:['red',uiText('操作中断', 'Interrupted')]
 };
 const ops={
  create:[uiText('预览组合', 'Preview composition'),uiText('确认组合并部署', 'Combine and deploy'),uiText('组合部署', 'Deployment')],
  sync:[uiText('预览更新', 'Preview update'),uiText('确认发布更新', 'Publish update'),uiText('同步组合', 'Update')],
  restore:[uiText('预览解除', 'Preview restore'),uiText('确认解除组合', 'Restore original skills'),uiText('解除组合', 'Restore')],
  recover:[uiText('预览恢复', 'Preview recovery'),uiText('确认恢复', 'Confirm recovery'),uiText('恢复中断操作', 'Recovery')]
 };
 const modes={
  repository:[uiText('全仓审查', 'Repository review'),uiText('项目或指定目录', 'Project or directory')],
  changes:[uiText('变更审查', 'Change review'),uiText('工作区、提交或 PR', 'Working tree, commit or PR')]
 };
 // Only messages produced by the composition service go through this helper.
 // Package diffs and source metadata stay verbatim.
 const patterns=[
  [/^(.+) 的目录无法安全核验。$/, 'Cannot safely verify the directory for $1.'],
  [/^(.+) 必须保留可核实的 Git 仓库和原始子目录。$/, 'Keep a verifiable Git repository and the original subdirectory for $1.'],
  [/^(.+) 的共享链接异常。$/, 'Invalid shared link for $1.'],
  [/^(.+) 的目标路径已被占用。$/, 'The target path for $1 is already in use.'],
  [/^Codex 的独立目录还存在 (.+)，需先核实。$/, 'Check the separate copy of $1 in the Codex directory first.'],
  [/^(.+) 已被显式禁用，组合不能改变该设置。$/, '$1 is explicitly disabled. A composition cannot override that setting.'],
  [/^(.+) 必须是独立目录，不能使用链接。$/, '$1 must be a separate directory without links.'],
  [/^(.+) 含未支持的配套文件或目录，需要复核。$/, 'Review unsupported files or subdirectories in $1.'],
  [/^(.+) 缺少 (.+)。$/, '$1 is missing $2.'],
  [/^(.+) 不允许可执行文件或链接。$/, '$1 cannot be executable or a link.'],
  [/^(.+) 必须是 96 KiB 内可安全读取的 UTF-8 文件。$/, '$1 must be a safely readable UTF-8 file up to 96 KiB.'],
  [/^(.+) 必须是非空的 UTF-8 文本。$/, '$1 must be nonempty UTF-8 text.'],
  [/^(.+) 的 SKILL\.md 缺少完整元数据或正文。$/, 'Incomplete metadata or guide text in $1/SKILL.md.'],
  [/^(.+) 元数据重复或含未支持的调用条件，需要复核。$/, 'Check $1 for duplicate metadata or unsupported triggers.'],
  [/^(.+) 的声明名称与来源不符。$/, 'The declared name of $1 differs from its source.'],
  [/^无法安全读取 (.+) 的原件。$/, 'Cannot safely read the source for $1.'],
  [/^(.+) 正文引用了外部文件、工具或技能，需要复核。$/, 'Review external file, tool or skill references in $1.'],
  [/^Skills Manager (.+) 失败，请核对库及部署状态。$/, 'Skills Manager $1 failed. Check the library and deployments.']
 ];
 function message(value){
  if(!uiEnglish||typeof value!=='string'||value.length>4096)return value;
  const suffix=' 解除后将直接部署当前 Git 原件，含新附件或依赖，请先核实其内容。';
  const restore=value.endsWith(suffix);
  const body=restore?value.slice(0,-suffix.length):value;
  const prefix=body.match(/^(不能重建组合。|操作失败，已恢复原部署。)/)?.[0]||'';
  const intro=prefix==='不能重建组合。'?'Cannot rebuild this composition. ':prefix?'Operation failed. Previous deployments restored. ':'';
  const reason=uiMessage(body.slice(prefix.length));
  const rule=patterns.find(([p])=>p.test(reason));
  return intro+(rule?reason.replace(...rule):reason)+
   (restore?' Restoring will deploy the current Git sources. Check any new assets or dependencies first.':'');
 }
 const digest=s=>s?`<code title="${esc(s)}">${esc(s.slice(0,10))}</code>`:'—';
 const limitation=data=>data.writable?'':`<div class="callout gold">${esc(message(data.restriction)||uiText('当前只允许查看预览。', 'Preview only.'))}</div>`;
 const heading=()=>title(uiText('组合管理', 'Compositions'),
  uiText('当前仅支持 ponytail-quality 试点。先用 Skills Manager 更新 Git 原件，再检查本地变化。', 'Only the ponytail-quality pilot is available. Update both Git sources in Skills Manager, then check for local changes here.'),
  '<button id="compositionCheck">'+icon('refresh',16)+uiText('重新检查', 'Check again')+'</button>');
 function member(item,active){
  const [mode,scope]=modes[item.mode]||[item.mode,''];
  return `<article class="composeSource">
   <div class="between"><strong>${esc(item.name)}</strong>${item.deployed?chip('blue',uiText('已部署', 'Deployed')):chip('gray',active?uiText('仅作为来源', 'Source only'):uiText('未部署', 'Not deployed'))}</div>
   <div>${esc(mode)}<small> · ${esc(scope)}</small></div>
   <div class="sub">${esc(item.repo)} · ${digest(item.revision)}</div>
   <details><summary>${uiText('来源详情', 'Source details')}</summary>${deflist([[uiText('库内 ID', 'Library ID'),item.id],[uiText('仓库子目录', 'Subdirectory'),item.path],[uiText('Git 提交', 'Git commit'),item.revision],
     [uiText('目录指纹', 'Folder hash'),item.hash],[uiText('部署登记', 'Registered for'),item.agents.map(agentName).join(uiJoin)||uiText('无', 'None')]])}</details>
  </article>`;
 }
 function scope(data){
  const labels=items=>items.map(agentName).join(uiJoin)||uiText('无', 'None');
  return `<div class="composeScope">
   ${deflist([[uiText('部署登记', 'Registered for'),labels(data.agents)],[uiText('共享使用方', 'Also shared with'),labels(data.shared)]])}
   ${data.targets.length?`<h3>${uiText('涉及路径', 'Affected paths')}</h3><ul>${data.targets.map(p=>'<li><code>'+esc(p)+'</code></li>').join('')}</ul>`:''}
   ${data.shared.length?'<p class="composeCaution">'+uiText('共享目录中的入口一旦切换，所有读取该目录的 Agent 都会受到影响。', 'Changing the entry in this shared directory affects every agent that reads it.')+'</p>':''}
  </div>`;
 }
 function history(rows){
  return rows.length?rows.map(h=>`<div class="composeEvent"><div><strong>${esc(ops[h.action]?.[2]||h.action)}</strong>
   <small title="${esc(h.at)}">${esc(new Date(h.at).toLocaleString(uiLocale,{hour12:false}))}</small></div>${digest(h.version)}</div>`).join(''):'<p class="sub">'+uiText('暂无操作记录', 'No activity yet.')+'</p>';
 }
 function summary(data){
  const actions=data.actions.filter(op=>Object.hasOwn(ops,op)).map(op=>
   `<button data-compose-preview="${op}" class="${op===data.action?'primary':''}">${ops[op][0]}</button>`);
  return `<div id="composition" data-state="${esc(data.state)}">
   <section class="panel">
    <div class="panelhead"><div><div class="wrap"><h2>${esc(data.name)}</h2>${chip(...states[data.state])}</div>
     <p class="composeMessage">${esc(message(data.message))}</p></div><div class="btns">${actions.join('')}</div></div>
    ${limitation(data)}
    ${data.members.length?`<div class="composeMap">
     <div class="composeInputs">${data.members.map(m=>member(m,data.deployed)).join('')}</div>
     <div class="composeJoin">${icon('arrow',22)}</div>
     <div class="composeTarget">
      <div class="between"><h3>${uiText('组合入口', 'Combined entry')}</h3>${data.deployed?chip('',uiText('已部署', 'Deployed')):chip('gray',uiText('未部署', 'Not deployed'))}</div>
      <strong>${esc(data.name)}</strong>
      <p>${uiText('按任务范围读取对应的审查指南。原件保留 Git 更新能力。', 'Loads the guide for the scope of the review. Both original skills can still receive Git updates.')}</p>
      ${data.version?`<div class="sub">${uiText('组合指纹', 'Package hash')} · ${digest(data.version)}</div>`:''}
     </div>
    </div>`:''}
   </section>
   <div class="split gap">
    <section class="panel"><h2>${uiText('部署范围', 'Deployment scope')}</h2>${scope(data)}</section>
    <section class="panel"><h2>${uiText('最近操作', 'Recent activity')}</h2>${history(data.history)}</section>
   </div>
  </div>`;
 }
 function review(data,id){
  const [label,confirm]=ops[data.op];
  const steps=data.steps.map(s=>'<li>'+esc(message(s))+'</li>').join('');
  const warnings=data.warnings.map(w=>'<p class="callout gold">'+esc(message(w))+'</p>').join('');
  const diff=data.diff.split('\n').map(line=>{
   const cls=line.startsWith('+')?'added':line.startsWith('-')?'removed':'';
   return `<span class="${cls}">${esc(line)}</span>`;
  }).join('\n');
  modal(label+' · ponytail-quality',`<div id="compositionReview">
   <h3>${uiText('执行步骤', 'Planned steps')}</h3><ol>${steps}</ol>${scope(data)}${warnings}
   ${data.diff?`<h3 class="gap">${uiText('组合包差异', 'Package diff')}</h3><pre id="compositionDiff">${diff}</pre>`:''}
   ${limitation(data)}<p id="compositionError" class="issue" role="alert"></p>
   <div class="btns">${btn('ok',data.writable?uiText('取消', 'Cancel'):uiText('返回', 'Back'))}
    ${data.writable&&data.token?`<button id="compositionConfirm" class="primary">${confirm}</button>`:''}</div>
  </div>`);
  const submit=$('#compositionConfirm');
  if(!submit)return;
  submit.onclick=async()=>{
   if(id!==serial||submit.disabled)return;
   const cancel=event=>event.preventDefault();
   const controls=dialog.querySelectorAll('button');
   controls.forEach(b=>b.disabled=true);
   submit.textContent=uiText('正在执行…', 'Applying…');
   dialog.addEventListener('cancel',cancel);
   try{
    await api('composition_apply',{op:data.op,token:data.token});
    governanceView.invalidate();
    dialog.close();
    if(id===serial){await render();note(ops[data.op][2]+uiText('完成', ' complete'))}
   }catch(error){
    // A failed or interrupted write needs a new status and preview, never retry the old token.
    submit.remove();
    $('#compositionError').textContent=message(error.message);
    controls.forEach(b=>b.disabled=false);
    const back=$('#compositionReview [data-action=ok]');
    back.textContent=uiText('返回并重新检查', 'Back and recheck');
    dialog.addEventListener('close',()=>{if(id===serial)render()},{once:true});
   }finally{dialog.removeEventListener('cancel',cancel)}
  };
 }
 async function show(id){
  page.innerHTML=heading()+'<section class="panel" role="status">'+uiText('正在核对原件和部署…', 'Checking source skills and deployments…')+'</section>';
  $('#compositionCheck').disabled=true;
  try{
   const data=await api('composition_status');
   if(id!==serial)return;
   page.innerHTML=heading()+summary(data);
   const buttons=page.querySelectorAll('[data-compose-preview]');
   for(const button of buttons)button.onclick=async()=>{
    const op=button.dataset.composePreview;
    buttons.forEach(b=>b.disabled=true);
    button.textContent=uiText('正在预览…', 'Preparing preview…');
    try{
     const result=await api('composition_preview',{op});
     if(id===serial&&result.op===op)review(result,id);
    }catch(error){if(id===serial)note(message(error.message))}
    finally{buttons.forEach(b=>b.disabled=false);button.textContent=ops[op][0]}
   };
  }catch(error){
   if(id!==serial)return;
   page.innerHTML=heading()+'<section class="panel">'+empty('composition',uiText('无法核对组合', 'Unable to check composition'),esc(message(error.message)))+'</section>';
  }
  $('#compositionCheck').onclick=()=>render();
 }
 return {show};
})();
