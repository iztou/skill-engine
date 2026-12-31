'use strict';
// Browser tests isolate governance by serving the real console with fixture API responses.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('playwright');
const web=path.join(__dirname,'..','skill_engine','web');
const source='<img src=x onerror="alert(1)">';
const report={
 mode:'live',summary:{total:2,git:1,deployments:2,paths:1,agents:2,linked:1,conflicts:1,shared_paths:1},
 warnings:['测试提示'],matrix:[{agent:'cline',ids:['s1'],deployments:1,paths:1,shared_paths:1,states:{linked:1}}],
 skills:[
  {id:'s1',name:'local-a',hash:'a'.repeat(64),source_type:'import',description:source,agents:['agents_shared','cline'],
   central:'/tmp/old-a',counts:{markdown:1,scripts:1,files:2,references:0},
   shared_agents:['warp'],usage:{selections:3,critical:1,positive:0,negative:2},
   codex:'linked',deployments:[{agent:'agents_shared',path:'~/.agents/skills/local-a',status:'linked',application:'Desk',shared_with:['cline']},
    {agent:'cline',path:'~/.agents/skills/local-a',status:'linked',shared_with:['agents_shared']}],
   assets:['helper.py'],upstream:{status:'moved',repo:'demo/new',path:'skills/a',evidence:['上游提供新位置'],missing_assets:['helper.py'],added_assets:['new.py'],confidence:'candidate',tree_equal:false,
    history:[{status:'missing',repo:'demo/old',path:'skills/a',evidence:['旧目录已移除']}]},
   candidates:[{kind:'lock',repo:'demo/old',path:'skills/a',evidence:'历史安装记录'}],
   requires:[{kind:'file',target:'main.py',available:false,optional:false,evidence:'文件未找到'}],
   required_by:['local-b'],protected:true,capabilities:['回归分析'],advice:{action:'restore',retention:'keep',ready:false,reasons:['优先核实来源'],risks:['完整性待确认'],peers:['local-b']}},
  {id:'s2',name:'local-b',hash:'',source_type:'git',repo:'demo/b',codex:'collision',
   advice:{action:'review',reasons:['同名冲突']}}
 ],
 relations:[{left:'s1',right:'s2',kind:'overlap',score:.86,coverage:{left:.3,right:.7},
  unique:{left:['独有章节'],right:[source]},combination:false,review_together:true,review_reasons:['范围有交叉'],evidence:['重叠证据']}]
};
async function check(){
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1280,height:880}});
  await page.addInitScript(lang => sessionStorage.setItem('skill-engine.language', lang), 'zh-CN');
  const errors=[],starts=[];
  let failure=false, polls=0;
  page.setDefaultTimeout(3500);
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',r=>{
   const url=new URL(r.request().url());
   assert.equal(url.origin,'http://console.test');
   const key=url.pathname.slice(1);
   if(!key.startsWith('api/')){
    const file=key||'index.html';
    if(!/^[\w.-]+$/.test(file)||!fs.existsSync(path.join(web,file)))return r.fulfill({status:404});
    return r.fulfill({path:path.join(web,file)});
   }
   const data=r.request().postDataJSON();
   switch(key){
    case 'api/init':return r.fulfill({json:{clients:[],count:2}});
    case 'api/stats':return r.fulfill({json:{total:0,hits:0,reads:0,skills:[],daily:[]}});
    case 'api/records':return r.fulfill({json:{items:[]}});
    case 'api/governance_start':
     starts.push(data); polls=0;
     return r.fulfill({json:{job:'fixture'}});
    case 'api/governance_status':
     assert.equal(data.job,'fixture');
     return r.fulfill({json:failure?{state:'failed',message:'源目录不可读'}:polls++?{state:'done',report}:{state:'running',message:'核对路径'}});
    default:errors.push('unexpected '+key);return r.abort();
   }
  });
  await page.goto('http://console.test/#test');
  const find=s=>page.locator(s),button=(text,root=page)=>root.getByRole('button',{name:text,exact:true});
  await button('技能治理').click();
  await find('#govRows').getByText('local-a',{exact:true}).first().waitFor();
  assert.deepEqual(starts,[{online:false}]);
  await find('#govPairs summary').first().click();
  assert((await find('#govPairs').innerText()).includes('local-a / local-b'));
  await find('#govPairs summary').first().click();
  await find('#govQuery').fill('回归分析');
  assert.equal(await find('[data-gov-open]').count(),1);
  await find('[data-gov-open]').first().click();
  const dialog=find('#dialog');
  for(const text of ['上游提供新位置','旧目录已移除','文件未找到','独有章节','30%','70%','完整性待确认',source,'Desk','/tmp/old-a','建议一起审阅','范围有交叉','warp','负面反馈 2','new.py','历史安装记录','保留建议','候选来源']){
   assert((await dialog.textContent()).includes(text),text);
  }
  assert.equal(await find('#dialog img').count(),0);
  assert(!(await dialog.textContent()).includes('建议共用入口'));
  await button('标记保留',dialog).click();
  await button('关闭',dialog).click();
  const download=async label=>{
   const [file]=await Promise.all([page.waitForEvent('download'),button(label).click()]);
   return JSON.parse(fs.readFileSync(await file.path(),'utf8'));
  };
  assert.deepEqual(await download('导出报告'),report);
  const prefs=await download('导出偏好');
  assert.deepEqual(prefs,{schema:1,decisions:{s1:{hash:'a'.repeat(64),value:'keep'}}});
  await find('[data-gov-open]').first().click();
  await button('清除偏好',dialog).click();
  await button('关闭',dialog).click();
  await find('#govFile').setInputFiles({name:'p.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(prefs))});
  await find('#govRows').getByText('已保留',{exact:true}).waitFor();
  await find('#govQuery').fill('');
  await find('#govMatrix summary').click();
  await button('cline',find('#govMatrix')).click();
  assert.equal(await find('#govAgent').inputValue(),'cline');
  assert.equal(await find('[data-gov-open]').count(),1);
  await button('重置筛选').click();
  await page.setViewportSize({width:375,height:812});
  const noOverflow=async()=>assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await noOverflow();
  await find('[data-gov-open]').last().click();
  assert(await button('标记保留',dialog).isDisabled());
  await noOverflow();
  await button('关闭',dialog).click();
  await button('联网核验').click();
  assert.equal(starts.length,1);
  failure=true;
  await button('开始核验',dialog).click();
  await page.getByText('源目录不可读',{exact:false}).waitFor();
  assert.deepEqual(starts.at(-1),{online:true});
  failure=false;
  report.mode='snapshot';
  report.skills[0].hash='b'.repeat(64);
  report.skills.push(...Array.from({length:19},(_,i)=>({id:'p'+i,name:'test-'+i,agents:[]})));
  const uncertain={status:'none',answer:'没有找到承接技能',targets:[]};
  const assessment=(intent,why,extra={})=>({intent,why,asset_review:false,successor:uncertain,losses:[],...extra});
  report.skills[2].hash='c'.repeat(64);
  report.skills[2].advice={action:'review',retention:'review',reasons:['上游已撤下旧版'],risks:['涉及离线资料'],
   assessment:assessment('archive','仍有本地附件需要确认 '+source,{asset_review:true,
    losses:[{kind:'asset',path:'references/local.md',line:17,text:'本地操作手册 '+source},
            {kind:'asset',path:'assets/'+('x'.repeat(120))+'.png',line:0,text:'本地图片'},
            {kind:'entry',path:'',line:0,text:'原独立命令'},
            {kind:'rule',path:'SKILL.md',line:92,text:'最后一项补充规则'}]})};
  report.skills[3].advice={action:'replace',retention:'replace',
   assessment:assessment('replace','主技能已有独立主题',{successor:{status:'local',answer:'主题已并入主技能',
    targets:[{id:'s1',name:'local-a',reference:'references/topic.md'},{id:'bad',name:'外部 '+source,reference:'old.md'}]}})};
  report.skills[4].advice={action:'on_demand',optional_entry:true,assessment:assessment('optional','独立入口可改为查阅文档')};
  report.skills[5].advice={action:'restore',retention:'combine',assessment:assessment('combine','核对共同入口')};
  report.skills[6].advice={action:'remove',assessment:assessment('remove','可复核同一副本')};
  report.skills[7].advice={action:'review',ignored:true,assessment:assessment('archive','已忽略',{asset_review:true})};
  report.skills[8].advice={action:'on_demand',assessment:assessment('on_demand','按任务启用')};
  report.summary.simplification={total:5,intents:{archive:1,replace:1,combine:1,optional:1,remove:1},asset_review:1};
  report.summary.total=report.skills.length;
  await button('本地分析').click();
  await page.getByText('历史备份',{exact:true}).waitFor();
  assert((await find('#governance').innerText()).includes('不能代表当前 Codex'));
  assert.equal(await find('[data-gov-open]').count(),20);
  assert.deepEqual((await download('导出偏好')).decisions,{});
  // The intended simplification and the next safe action may differ.
  assert((await find('#govRows').innerText()).includes('仍有本地附件需要确认'));
  assert.equal(await find('#govRows img').count(),0);
  await button('精简候选 5').click();
  const visibleNames=()=>find('[data-gov-open]').allTextContents();
  assert.deepEqual(await visibleNames(),['test-0','test-1','test-2','test-3','test-4']);
  await button('优先复核附件 1').click();
  assert.deepEqual(await visibleNames(),['test-0']);
  assert((await find('#govRows').innerText()).includes('需核对'));
  await button('test-0').click();
  const detail=await dialog.innerText();
  assert((await dialog.locator('.govDetail > .wrap').innerText()).includes('Codex 未核实'));
  for(const part of ['为什么这样建议','由谁承接','可能失去什么','仍有本地附件需要确认','没有找到承接技能',
   'references/local.md:17','本地操作手册','原独立命令','上游已撤下旧版','涉及离线资料',source])assert(detail.includes(part),part);
  assert(detail.indexOf('可能失去什么')<detail.indexOf('上游已撤下旧版'));
  assert(!detail.includes('.png:0'));
  await dialog.getByText('另有 1 项',{exact:true}).click();
  assert((await dialog.innerText()).includes('SKILL.md:92'));
  assert.equal(await dialog.locator('img').count(),0);
  assert(await dialog.evaluate(d=>d.scrollWidth<=d.clientWidth));
  // A personal decision removes a candidate, never its evidence or original report.
  for(const choice of ['忽略建议','标记保留']){
   await button(choice,dialog).click();
   assert.deepEqual(await visibleNames(),[]);
   assert.equal(await button('精简候选 4').count(),1);
   assert.equal(await button('优先复核附件 1').count(),0);
   assert((await dialog.innerText()).includes('上游已撤下旧版'));
   await button('清除偏好',dialog).click();
   assert.deepEqual(await visibleNames(),['test-0']);
   assert.equal(await button('精简候选 5').count(),1);
  }
  await button('关闭',dialog).click();
  assert.deepEqual(await download('导出报告'),report);
  await find('#govFlag').selectOption({label:'精简候选'});
  await find('#govAction').selectOption('review');
  assert.deepEqual(await visibleNames(),['test-0']);
  await find('#govAction').selectOption('');
  await find('#govQuery').fill('references/topic.md');
  assert.deepEqual(await visibleNames(),['test-1']);
  await button('test-1').click();
  assert((await dialog.innerText()).includes('主题已并入主技能'));
  assert((await dialog.innerText()).includes('references/topic.md'));
  assert.equal(await dialog.locator('img').count(),0);
  assert.equal(await dialog.getByRole('button',{name:/外部/}).count(),0);
  await button('local-a',dialog).click();
  assert.equal(await dialog.locator('h2').innerText(),'local-a');
  await button('返回 test-1',dialog).click();
  assert.equal(await dialog.locator('h2').innerText(),'test-1');
  await button('关闭',dialog).click();
  assert.deepEqual(await visibleNames(),['test-1']);
  await button('重置筛选').click();
  await button('下一页').click();
  assert.equal(await find('[data-gov-open]').count(),1);
  await button('上一页').click();
  await find('#govKind').selectOption('overlap');
  assert.equal(await find('[data-gov-open]').count(),2);
  await find('#govFlag').selectOption('protected');
  assert.equal(await find('[data-gov-open]').count(),1);
  await find('#govFile').setInputFiles({name:'p.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(prefs))});
  await find('#notice').getByText('已合并 0 项偏好，跳过 1 项。',{exact:true}).waitFor();
  await noOverflow();
  const dismissed={schema:1,decisions:{p0:{hash:'c'.repeat(64),value:'ignore'}}};
  await find('#govFile').setInputFiles({name:'p.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(dismissed))});
  await button('精简候选 4').click();
  assert.deepEqual(await visibleNames(),['test-1','test-2','test-3','test-4']);
  await find('#govChoice').selectOption('ignore');
  assert.deepEqual(await visibleNames(),['test-0']);
  await find('#govFlag').selectOption({label:'精简候选'});
  assert.deepEqual(await visibleNames(),['test-1','test-2','test-3','test-4']);
  await find('#govChoice').selectOption('ignore');
  await button('test-0').click();
  await button('清除偏好',dialog).click();
  await button('关闭',dialog).click();
  await button('精简候选 5').click();
  assert.equal(await button('test-0').count(),1);
  await button('工作概览').click();
  await page.locator('h1').getByText('工作概览').waitFor();
  assert.deepEqual(errors,[]);
  console.log('Governance UI OK');
 }finally{await browser.close()}
}
check().catch(e=>{console.error(e);process.exitCode=1});

