// All sources, policies and changes use a synthetic inventory in a temporary home.
const {chromium}=require('playwright');
const {startConsole}=require('./browser_fixture.cjs');
const fs=require('node:fs'),assert=require('node:assert/strict'),path=require('node:path'),os=require('node:os');
const tmp=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'engine-scan-')));
const file=path.join(tmp,'sources.toml');
const proc=startConsole(tmp);
async function main(){
 const url=await new Promise((resolve,reject)=>{
  const timer=setTimeout(()=>reject(Error('Start timeout')),25000);
  proc.stderr.on('data',b=>{const m=String(b).match(/http:\/\/127\.0\.0\.1:\d+\/#\S+/);if(m){clearTimeout(timer);resolve(m[0])}})
 });
 const b=await chromium.launch({channel:'chrome',headless:true});
 const p=await b.newPage({viewport:{width:1440,height:980}}),errors=[];
 await p.addInitScript(lang => sessionStorage.setItem('skill-engine.language', lang), 'zh-CN');
 try{
  p.setDefaultTimeout(13000);
  p.on('pageerror',e=>errors.push(e.message));
  p.on('request',r=>assert.equal(new URL(r.url()).hostname,'127.0.0.1'));
  const click=s=>p.locator(s).first().click();
  const wait=s=>p.locator(s).first().waitFor();
  const action=s=>click('[data-action="'+s+'"]');
  const shot=async k=>{
   if(process.env.SHOTS){
    await p.waitForSelector('#notice:empty',{state:'attached'});
    await p.screenshot({path:path.join(process.env.SHOTS,k+'.png')});
   }
  };
  const discover=async()=>{
   const response=p.waitForResponse(r=>r.url().endsWith('/api/discover'));
   await action('discover');const scan=await (await response).json();
   await wait('#discoverSearch');return scan
  };
  const post=async (op,payload)=>{
   const r=await p.request.post(url.split('#')[0]+'api/'+op,{headers:{Authorization:'Bearer '+url.split('#')[1]},data:payload});
   assert.ok(r.ok());return r.json()
  };
  await p.goto(url);await click('#nav [data-value=origins]');await wait('#originSearch');
  const old=await p.locator('#originSearch').elementHandle();
  await p.selectOption('#client','codex');await old.waitForElementState('hidden');
  if(process.env.COPY_RULES){
   // Reproduce the real policy in the disposable workspace to compare inventory statistics.
   const rules=JSON.parse(fs.readFileSync(process.env.COPY_RULES,'utf8'));
   if(Object.keys(rules).length)await post('rules',{agent:'codex',revision:0,changes:rules});
  }
  const scan=await discover();
  assert.equal(scan.agent,'codex');
  console.log('Inventory',scan.stats);
  assert.equal(scan.stats.unique+scan.stats.merged,scan.stats.found);
  assert.ok(!fs.existsSync(file));
  assert.equal(await p.locator('[data-discovery-check]:checked').count(),0);
  const row=scan.items.find(x=>x.name==='tencent-docs-sheet-generation'&&x.decision?.dynamic);
  assert.ok(row);
  await click('[data-filter-state=manual]');
  assert.equal(await p.locator('[data-filter-state=manual]').getAttribute('aria-pressed'),'true');
  await click('[data-filter-state=dynamic]');await shot('multi-discovery');
  await p.fill('#discoverSearch',row.name);
  await click('[data-discovery-detail="'+row.id+'"]');
  const query="给腾讯文档生成工作簿，按季度汇总数据";
  const trial=async(caps,status,label)=>{
   await p.fill('#trialQuery',query);await p.fill('#trialCapabilities',caps);
   await click('#trialRun');await wait('#trialResult .implementation[data-result="'+status+'"]');
   assert.ok((await p.innerText('#trialResult')).includes(label));
  };
  await trial('[]','unavailable','缺少');
  await trial('openpyxl,sheet-agent','ambiguous','不唯一');
  await trial('openpyxl','selected','直接生成工作簿');await shot('multi-trial');
  await trial('sheet-agent','selected','委派表格子代理');
  assert.equal(await p.locator('#trialResult [data-selected=true]').count(),1);
  await p.setViewportSize({width:390,height:844});
  assert.ok(await p.evaluate(()=>document.querySelector('dialog').scrollWidth<=document.querySelector('dialog').clientWidth+1));
  await shot('multi-mobile');await p.setViewportSize({width:1440,height:980});
  await click('#dynamicPreview');await wait('#importSave');await click('#importBack');
  await wait('#trialQuery');assert.ok(!fs.existsSync(file));
  await click('#dynamicPreview');await wait('#importSave');await shot('multi-preview');
  const rescan=p.waitForResponse(r=>r.url().endsWith('/api/discover'));
  await click('#importSave');const after=await (await rescan).json();
  assert.equal(after.stats.dynamic_groups,scan.stats.dynamic_groups-1);
  assert.equal((await post('registry',{})).entries.filter(e=>e.dynamic).length,2);
  await click('#nav [data-value=debug]');await wait('#debugCapabilities');
  await p.fill('#query',query);await p.check('#read');
  for(const [cap,label] of [['openpyxl','直接生成工作簿'],['sheet-agent','委派表格子代理']]){
   await p.fill('#debugCapabilities',cap);
   const done=p.waitForResponse(r=>r.url().endsWith('/api/debug'));
   await action('run');const rr=await (await done).json();
   assert.equal(rr.implementation.label,label);assert.ok(rr.document.content.length>100);
   await wait('#out .implementation');assert.match(await p.innerText('#out .implementation [data-selected=true]'),new RegExp(label));
  }
  await shot('multi-debug');
  await click('#nav [data-value=origins]');await wait('#originSearch');await action('registry');await wait('[data-registration]');
  await action('source-delete');await wait('#sourceSave');await click('#sourceSave');
  await p.waitForSelector('dialog[open]',{state:'hidden'});
  assert.equal((await post('registry',{})).entries.length,0);
  assert.deepEqual(errors,[]);
  console.log('OK Chrome dynamic discovery, trial x4, mobile, cancel, register, rescan, debug read x2 and group removal');
 }catch(err){
  console.error('UI:',(await p.locator('#discoverError,#importError,#notice').allInnerTexts()).join(' ').slice(-380));
  if(process.env.SHOTS)await p.screenshot({path:path.join(process.env.SHOTS,'failure.png')});
  throw err
 }finally{await b.close()}
}
main().catch(e=>{console.error(e.stack.slice(0,800));process.exitCode=1}).finally(()=>{
 proc.kill('SIGINT');proc.on('exit',()=>fs.rmSync(tmp,{recursive:true,force:true}))
})
