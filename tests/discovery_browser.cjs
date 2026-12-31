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
  await shot('discovery');
  assert.equal(scan.stats.resolved_groups+scan.stats.manual_groups,scan.stats.original_groups);
  assert.equal(scan.stats.recommended+scan.stats.retained_groups,scan.stats.resolved_groups);
  assert.ok(scan.stats.content_recommended && scan.stats.content_groups > 1);
  {
   const rows=scan.items.filter(x=>x.decision?.analysis);
   const wins=rows.filter(x=>x.status==='recommended');
   const reviews=rows.filter(x=>x.status==='review');
   assert.equal(wins.length,scan.stats.content_recommended);
   assert.equal(new Set(rows.map(x=>x.name.toLowerCase())).size,scan.stats.content_groups);
   await click('[data-filter-state=content]');
   assert.ok((await p.innerText('#discoverRows .pager')).startsWith(rows.length+' 项'));
   for(const [filter,group] of [['content_recommended',wins],['content_review',reviews]]){
    if(!group.length)continue;
    await click('[data-filter-state='+filter+']');
    assert.ok((await p.innerText('#discoverRows .pager')).startsWith(group.length+' 项'));
    if(filter==='content_recommended'){
     await click('#discoverRecommended');
     assert.ok((await p.innerText('#discoverCount')).includes('已选 '+Math.min(group.length,scan.limit)+' /'));
     await click('#discoverPreview');await wait('#importSave');await click('#importBack');await click('#discoverClear')
    }else assert.ok(await p.isDisabled('#discoverRecommended'));
    const x=group.find(i=>i.name===(filter==='content_review'?'openbot-export':'html-ppt'))||group[0];
    await p.fill('#discoverSearch',x.name);
    await click('[data-discovery-detail="'+x.id+'"]');await wait('.contentVerdict');
    assert.equal(await p.locator('.contentProfile').count(),x.decision.options.length);
    assert.ok((await p.innerText('.contentVerdict')).includes(x.decision.analysis.category));
    await shot(filter==='content_review'?'content-manual':'content-compare');
    await p.setViewportSize({width:390,height:844});
    assert.ok(await p.evaluate(()=>document.querySelector('dialog').scrollWidth<=document.querySelector('dialog').clientWidth+1));
    if(filter==='content_review')await shot('content-mobile');
    await p.setViewportSize({width:1440,height:980});await click('#close');
   }
   await p.fill('#discoverSearch','');await p.selectOption('#discoverStatus','');
   assert.ok(!fs.existsSync(file));
   console.log('OK real content filters, evidence, scoped batch preview, cancel and mobile')
  }
  const recommended=scan.items.find(x=>x.status==='recommended'&&x.decision.rule==='manifest');
  assert.ok(recommended);
  {
   await wait('#conflictSummary');
   await click('[data-filter-state=recommended]');
   await p.fill('#discoverSearch',recommended.name);
   await click('[data-discovery-detail="'+recommended.id+'"]');await wait('#conflictComparison');
   assert.equal(await p.locator('[data-discovery-option][data-choice=true]').count(),1);
   await shot('source-compare');
   const alternative=recommended.decision.options.find(o=>!o.selected);
   await click('[data-use-source="'+alternative.id+'"]');
   assert.ok(await p.isDisabled('#discoverRecommended'));
   await click('#discoverPreview');await wait('#importSave');
   assert.match(await p.innerText('#importReview'),/备选/);
   await click('#importBack');await click('#discoverClear');await click('#discoverRecommended');
   assert.ok(await p.isChecked('[data-discovery-check="'+recommended.id+'"]'));
   await click('#discoverPreview');await wait('#importSave');
   assert.match(await p.innerText('#importReview'),/推荐保留/);
   await click('#importBack');assert.ok(!fs.existsSync(file));
   await click('#discoverClear');await p.fill('#discoverSearch','');await p.selectOption('#discoverStatus','');
   await p.setViewportSize({width:390,height:844});
   assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
   await shot('recommend-mobile');await p.setViewportSize({width:1440,height:980});
   const retained=scan.items.find(x=>x.status==='retained');
   assert.ok(retained);
   {
    await p.selectOption('#discoverStatus','retained');await p.fill('#discoverSearch',retained.name);
    assert.ok(await p.isDisabled('[data-discovery-check="'+retained.id+'"]'));
    await p.fill('#discoverSearch','');await p.selectOption('#discoverStatus','');
   }
   console.log('OK recommendation comparison, alternatives, manual override, retained protection and mobile');
  }
  const ego=scan.items.find(x=>x.name==='ego-browser'&&x.status==='builtin');
  assert.ok(ego);
  {
   await p.fill('#discoverSearch','ego-browser');
   assert.ok(await p.isDisabled('[data-discovery-check="'+ego.id+'"]'));
   await click('[data-discovery-detail="'+ego.id+'"]');
   assert.match(await p.innerText('dialog'),/ego lite/);
   await shot('discovery-ego');await click('#close');
   await p.fill('#discoverSearch','');
  }
  const ready=scan.items.filter(x=>x.status==='ready');
  const chosen=['app','agent','plugin'].map((kind,i)=>ready.find(x=>x.kind===kind&&
   ['openbot-charts','v4-best-practices','swift-testing'][i]===x.name)||ready.find(x=>x.kind===kind));
  assert.ok(chosen.every(Boolean),'Requires at least one new app, Agent and plugin skill');
  await p.selectOption('#discoverStatus','ready');
  await p.selectOption('#discoverProvider',chosen[0].provider);
  await click('#discoverSelect');assert.ok(await p.isEnabled('#discoverClear'));await click('#discoverClear');
  await p.selectOption('#discoverProvider','');
  for(const x of chosen){
   await p.fill('#discoverSearch',x.name);await click('[data-discovery-check="'+x.id+'"]');
  }
  await p.fill('#discoverSearch','');await p.selectOption('#discoverStatus','selected');
  assert.equal(await p.locator('[data-discovery-check]:checked').count(),3);
  await p.fill('#discoverPriority','12');await shot('discovery-selection');
  await p.setViewportSize({width:390,height:844});
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await shot('discovery-mobile');
  await click('#discoverPreview');await wait('#importSave');
  assert.ok(await p.evaluate(()=>document.querySelector('dialog').scrollWidth<=document.querySelector('dialog').clientWidth+1));
  await click('#importBack');assert.ok(!fs.existsSync(file));
  await p.setViewportSize({width:1440,height:980});
  await click('#discoverPreview');await wait('#importSave');await shot('discovery-preview');
  assert.equal(await p.locator('#importReview .originEntry').count(),3);
  assert.ok(!fs.existsSync(file));
  await click('#importSave');await wait('#registrations');
  assert.equal(await p.locator('[data-registration]').count(),3);
  const registry=await post('registry',{});
  assert.ok(registry.entries.every(e=>e.priority===12&&e.agents.join(',')==='codex'&&e.valid));
  const pi=await post('skills',{agent:'pi'});
  for(const x of chosen){
   assert.ok(!pi.items.some(i=>i.name===x.name));
   const result=await post('debug',{agent:'codex',query:x.name,read:true});
   assert.equal(result.selected,x.name);
   assert.equal(result.origin.provider,x.provider);
   if(result.decision==='select')assert.equal(result.document.content,fs.readFileSync(path.join(x.path,'SKILL.md'),'utf8'));
   console.log(x.name,x.provider,result.decision,result.document?.bytes||0);
  }
  const after=await discover();
  for(const x of chosen)assert.ok(after.items.some(i=>i.name===x.name&&i.status==='registered'));
  await p.selectOption('#discoverStatus','registered');await shot('discovery-registered');
  assert.equal(await p.locator('[data-discovery-check]:disabled').count(),3);
  assert.deepEqual(errors,[]);
  console.log('OK Chrome: scan, dedup, filter, select across sources, cancel, confirm, read, isolation, rescan');
 }catch(err){
  console.error('UI:',(await p.locator('#discoverError,#importError,#notice').allInnerTexts()).join(' ').slice(-380));
  if(process.env.SHOTS)await p.screenshot({path:path.join(process.env.SHOTS,'failure.png')});
  throw err
 }finally{await b.close()}
}
main().catch(e=>{console.error(e.stack.slice(0,800));process.exitCode=1}).finally(()=>{
 proc.kill('SIGINT');proc.on('exit',()=>fs.rmSync(tmp,{recursive:true,force:true}))
})
