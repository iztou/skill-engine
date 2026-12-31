// All sources, policies and changes use a synthetic inventory in a temporary home.
const {chromium}=require('playwright');
const {startConsole}=require('./browser_fixture.cjs');
const fs=require('node:fs'),assert=require('node:assert/strict'),path=require('node:path'),os=require('node:os');
const tmp=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'engine-edit-')));
const workspace=path.join(tmp,'workspace');
const name='local-release-guide';
const doc=(folder,version)=>{
 const dir=path.join(tmp,folder,name);
 fs.mkdirSync(dir,{recursive:true});
 fs.writeFileSync(path.join(dir,'SKILL.md'),'---\nname: '+name+'\ndescription: Release guide\nmetadata:\n  version: "'+version+'"\n---\nLocal guide '+version);
 return dir
};
const first=doc('Studio Tools','1.4.0'),second=doc('Preview Tools','2.0.0');
const proc=startConsole(tmp, workspace);
async function main(){
 const url=await new Promise((resolve,reject)=>{
  const timer=setTimeout(()=>reject(Error('Start timeout')),25000);
  proc.stderr.on('data',b=>{const m=String(b).match(/http:\/\/127\.0\.0\.1:\d+\/#\S+/);if(m){clearTimeout(timer);resolve(m[0])}})
 });
 const b=await chromium.launch({channel:'chrome',headless:true});
 const p=await b.newPage({viewport:{width:1400,height:940}}),errors=[];
 await p.addInitScript(lang => sessionStorage.setItem('skill-engine.language', lang), 'zh-CN');
 try{
  p.setDefaultTimeout(7000);
  p.on('pageerror',e=>errors.push(e.message));
  p.on('request',r=>assert.equal(new URL(r.url()).hostname,'127.0.0.1'));
  const click=s=>p.locator(s).first().click();
  const wait=s=>p.locator(s).first().waitFor();
  const action=s=>click('[data-action="'+s+'"]');
  const nav=k=>click('#nav [data-value="'+k+'"]');
  const field=(k,v)=>p.fill('#source'+k,String(v));
  const shot=async k=>{
   if(process.env.SHOTS){
    await p.waitForSelector('#notice:empty',{state:'attached'});
    await p.screenshot({path:path.join(process.env.SHOTS,k+'.png')});
   }
  };
  const save=async count=>{
   await click('#sourceSave');
   await p.waitForSelector('dialog[open]',{state:'hidden'});
   await wait('#registrations');
   await p.waitForFunction(n=>document.querySelectorAll('[data-registration]').length===n,count);
  };
  const add=async (path,provider,priority)=>{
   await action('source-add');await wait('#sourceName');
   assert.deepEqual(await p.locator('[name=sourceAgent]:checked').evaluateAll(xs=>xs.map(x=>x.value)),['codex']);
   await field('Name',name);await field('Provider',provider);await field('Path',path);
   await field('Priority',priority);
   assert.equal(await p.inputValue('#sourceRoot'),path);
   await click('#sourcePreview');await wait('#sourceReview');
  };
  const edit=i=>click('[data-action=source-edit][data-value="'+i+'"]');
  const remove=i=>click('[data-action=source-delete][data-value="'+i+'"]');
  const check=async (version,agent='codex')=>{
   const r=await p.request.post(url.split('#')[0]+'api/debug',{headers:{Authorization:'Bearer '+url.split('#')[1]},data:{agent,query:name,read:true}});
   assert.ok(r.ok());
   const result=await r.json();
   if(!version)assert.notEqual(result.selected,name);
   else{
    assert.equal(result.origin.version,version);
    assert.ok(result.document.content.includes('Local guide '+version));
   }
  };
  await p.goto(url);await nav('origins');await wait('#originSearch');
  const old=await p.locator('#originSearch').elementHandle();
  await p.selectOption('#client','codex');await old.waitForElementState('hidden');
  await add(first,'Studio Tools',10);
  assert.ok(!fs.existsSync(path.join(workspace,'sources.toml')));
  await click('#sourceBack');await shot('source-form');await field('Name','incorrect-name');
  await click('#sourcePreview');await wait('#sourceError:not(:empty)');
  await field('Name',name);
  await click('#sourcePreview');await save(1);
  await check('1.4.0');await check(null,'pi');
  await add(second,'Preview Tools',20);
  assert.match(await p.innerText('#sourceReview'),/Studio Tools.*Preview Tools/s);
  await save(2);await check('2.0.0');await shot('source-manager');
  await action('resolved');await p.fill('#originSearch',name);
  await click('[data-origin="'+name+'"] [data-action=origin]');
  await click('dialog [data-action=source-edit][data-value="0"]');
  assert.equal(await p.inputValue('#sourcePriority'),'10');
  await field('Priority',20);await click('#sourcePreview');await wait('#sourceReview');
  assert.match(await p.innerText('#sourceReview'),/并列/);
  await click('#sourceBack');await field('Priority',30);await field('Provider','Studio Tools Pro');
  await click('#sourcePreview');await wait('#sourceReview');await shot('source-review');
  await save(2);await wait('[data-registration="0"]:has-text("Studio Tools Pro")');
  await check('1.4.0');
  await p.reload();await nav('origins');await action('registry');await wait('[data-registration="0"]');
  await p.setViewportSize({width:390,height:844});
  const noOverflow=async()=>assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1&&
     [...document.querySelectorAll('dialog[open]')].every(d=>d.scrollWidth<=d.clientWidth+1)));
  await noOverflow();await shot('source-mobile');
  await edit(1);await wait('#sourceForm');await noOverflow();await click('#close');
  await remove(0);await wait('#sourceSave');await noOverflow();await click('#sourceBack');
  await check('1.4.0');await remove(0);await save(1);await check('2.0.0');
  await remove(0);await save(0);await check(null);
  for(const dir of [first,second])assert.ok(fs.existsSync(path.join(dir,'SKILL.md')));
  assert.deepEqual(errors,[]);
  console.log('OK Chrome: validate, add, agent isolation, precedence, tie preview, edit via detail, persist, mobile, cancel, delete, fallback and original files');
 }catch(err){
  console.error('UI:',(await p.locator('dialog[open],#notice').allInnerTexts()).join(' ').slice(-380));
  if(process.env.SHOTS)await p.screenshot({path:path.join(process.env.SHOTS,'failure.png')});
  throw err
 }finally{await b.close()}
}
main().catch(e=>{console.error(e.stack.slice(0,800));process.exitCode=1}).finally(()=>{
 proc.kill('SIGINT');proc.on('exit',()=>fs.rmSync(tmp,{recursive:true,force:true}))
})
