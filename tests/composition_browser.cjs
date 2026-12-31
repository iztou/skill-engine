'use strict';
// Exercise the shipped UI with intercepted requests only. No CLI, skill library or real console.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('playwright');
const web=path.join(__dirname,'..','skill_engine','web');
const markup='<img src=x onerror="alert(1)">';
const sample={name:'ponytail-quality',agents:['agents_shared','cline','warp'],shared:['codex','pi'],
 targets:['/tmp/'+'x'.repeat(120)+'/ponytail-quality'],restriction:'当前只允许预览',message:'本地核对结果'};
const actions={available:['create'],pending:['sync','restore'],synced:['restore'],restored:['create'],interrupted:['recover']};
async function check(){
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1280,height:880}});
  await page.addInitScript(lang => sessionStorage.setItem('skill-engine.language', lang), 'zh-CN');
  const errors=[],applied=[],previews=[],history=[];
  let backend='manager',readOnly=false,state='available',writable=false,conflict=true;
  const status=()=>{
   const deployed=['pending','synced'].includes(state);
   const members=['ponytail-audit','ponytail-review'].map((name,i)=>({
    name,id:'skill-'+i,mode:i?'changes':'repository',revision:'c01848810e'.repeat(4),
    repo:'DietrichGebert/ponytail',path:'skills/'+name+markup,hash:'f'.repeat(64),
    agents:deployed?[]:sample.agents,deployed:!deployed
   }));
   return {...sample,state,writable,members,actions:actions[state]||[],action:actions[state]?.[0]||'',
    deployed,history,version:deployed?'d'.repeat(64):''};
  };
  page.on('pageerror',e=>errors.push(e.message));
  page.setDefaultTimeout(5000);
  await page.route('**/*',r=>{
   const {origin,pathname}=new URL(r.request().url());
   assert.equal(origin,'http://console.test');
   if(!pathname.startsWith('/api/')){
    const file=pathname.slice(1)||'index.html';
    if(!/^[\w.-]+$/.test(file)||!fs.existsSync(path.join(web,file)))return r.fulfill({status:404});
    return r.fulfill({path:path.join(web,file)});
   }
   const data=r.request().postDataJSON();
   if(pathname.startsWith('/api/composition_')){
    assert(!readOnly&&backend==='manager');
    assert.equal(r.request().headers().authorization,'Bearer fixture');
   }
   switch(pathname){
    case '/api/init':return r.fulfill({json:{backend,governance_only:readOnly,clients:[],count:2}});
    case '/api/stats':return r.fulfill({json:{total:0,hits:0,reads:0,skills:[],daily:[]}});
    case '/api/records':return r.fulfill({json:{items:[]}});
    case '/api/governance_start':return r.fulfill({json:{job:'fixture'}});
    case '/api/governance_status':return r.fulfill({json:{state:'failed',message:'分析测试'}});
    case '/api/composition_status':
     assert.deepEqual(data,{});
     return r.fulfill({json:status()});
    case '/api/composition_preview':
     assert.deepEqual(Object.keys(data),['op']);
     assert(actions[state].includes(data.op));
     previews.push(data.op);
     return r.fulfill({json:{...sample,writable,op:data.op,token:'preview-'+previews.length,
      warnings:['共享目录 '+markup],steps:['核对来源','切换入口'],diff:'- 上次发布\n+ '+markup}});
    case '/api/composition_apply':
     assert(writable);
     assert.deepEqual(data,{op:previews.at(-1),token:'preview-'+previews.length});
     if(conflict){conflict=false;return r.fulfill({status:409,json:{error:'conflict'}})}
     applied.push(data.op);
     history.unshift({action:data.op,at:'2026-12-31 10:00',version:'b'.repeat(64)});
     state=['restore','recover'].includes(data.op)?'restored':'synced';
     return r.fulfill({json:status()});
    default:errors.push(pathname);return r.abort();
   }
  });
  const find=s=>page.locator(s);
  const button=name=>page.getByRole('button',{name,exact:true});
  const statusIs=s=>find(`#composition[data-state="${s}"]`).waitFor();
  const noOverflow=async()=>assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  const review=async op=>{
   await find(`[data-compose-preview="${op}"]`).click();
   await find('#compositionReview').waitFor();
   const body=await find('#dialog').innerText();
   for(const part of ['所有读取该目录','Codex','cline',sample.targets[0],markup,'核对来源'])assert(body.includes(part),part);
   assert.equal(await find('#dialog img').count(),0);
   assert.equal(await find('#compositionDiff .added').count(),1);
   assert.equal(await find('#compositionDiff .removed').count(),1);
  };
  const apply=async(op,after)=>{
   await review(op);
   await find('#compositionConfirm').click();
   await statusIs(after);
   assert.equal(applied.at(-1),op);
  };
  await page.goto('http://console.test/#fixture');
  await button('组合管理').click();
  await statusIs('available');
  assert.equal(await find('.composeSource').count(),2);
  assert((await find('#composition').innerText()).includes(sample.restriction));
  await find('.composeSource summary').first().click();
  assert((await find('.composeSource').first().innerText()).includes(markup));
  assert.equal(await find('#composition img').count(),0);
  await noOverflow();
  await review('create');
  assert.equal(await find('#compositionConfirm').count(),0);
  await button('返回').click();
  writable=true;
  await button('重新检查').click();
  await find('#composition').getByText(sample.restriction,{exact:true}).waitFor({state:'hidden'});
  await review('create');
  await button('取消').click();
  assert.deepEqual(applied,[]);
  await review('create');
  await find('#compositionConfirm').click();
  await find('#compositionError').getByText(/重新检查并预览/).waitFor();
  assert.equal(await find('#compositionConfirm').count(),0);
  await button('返回并重新检查').click();
  await statusIs('available');
  await apply('create','synced');
  await page.setViewportSize({width:375,height:812});
  await noOverflow();
  await find('.composeSource summary').first().click();
  await noOverflow();
  state='pending';
  await button('重新检查').click();
  await statusIs('pending');
  await review('sync');
  await noOverflow();
  await button('确认发布更新').click();
  await statusIs('synced');
  await apply('restore','restored');
  state='interrupted';
  await button('重新检查').click();
  await statusIs('interrupted');
  await apply('recover','restored');
  assert.equal(await find('.composeEvent').count(),4);
  assert.deepEqual(applied,['create','sync','restore','recover']);
  state='blocked';
  await button('重新检查').click();
  await statusIs('blocked');
  assert.equal(await find('[data-compose-preview]').count(),0);
  backend='directory';
  await page.reload();
  await find('#page h1').waitFor();
  assert.equal(await button('组合管理').count(),0);
  backend='manager';readOnly=true;
  await page.reload();
  await button('技能治理').waitFor();
  assert.equal(await button('组合管理').count(),0);
  assert.deepEqual(errors,[]);
  console.log('Composition UI OK');
 }finally{await browser.close()}
}
check().catch(e=>{console.error(e);process.exitCode=1});
