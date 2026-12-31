// Optional browser regression. Run with Node.js, Playwright and local Chrome.
// All sources, policies and changes use a synthetic inventory in a temporary home.
const {chromium}=require('playwright');
const {execFileSync}=require('node:child_process');
const {startConsole}=require('./browser_fixture.cjs');
const fs=require('node:fs'),assert=require('node:assert/strict'),path=require('node:path'),os=require('node:os');
const tmp=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'engine-ui-')));
const proc=startConsole(tmp);
const errors=[];
async function main(){
 const url=await new Promise((resolve,reject)=>{
  const timer=setTimeout(()=>reject(Error('Start timeout')),25000);
  proc.stderr.on('data',b=>{const m=String(b).match(/http:\/\/127\.0\.0\.1:\d+\/#\S+/);if(m){clearTimeout(timer);resolve(m[0])}})
 });
 const b=await chromium.launch({channel:'chrome',headless:true});
 try{
 const p=await b.newPage({viewport:{width:1400,height:940}});
 await p.addInitScript(lang => sessionStorage.setItem('skill-engine.language', lang), 'zh-CN');
 p.setDefaultTimeout(6500);
 p.on('pageerror',e=>errors.push(e.message));
 p.on('console',m=>{if(m.type()==='error') errors.push(m.text().slice(0,90))});
 p.on('request',r=>assert.equal(new URL(r.url()).hostname,'127.0.0.1'));
 const click=s=>p.locator(s).first().click();
 const wait=s=>p.locator(s).first().waitFor();
 const nav=async k=>{await click('#nav [data-value="'+k+'"]');await wait('#nav .active[data-value="'+k+'"]')};
 const shot=async name=>{if(process.env.SHOTS){
   await p.waitForSelector('#notice:empty',{state:'attached'});
   await p.screenshot({path:path.join(process.env.SHOTS,name+'.png'),fullPage:name!=='mobile'})
  }};
 const opt=(k,v)=>p.selectOption('#'+k,v);
 const confirm=async()=>{await click('#confirm');await p.waitForSelector('dialog[open]',{state:'hidden'})};
 const run=async (sample,expected)=>{
  await click('[data-action=sample][data-value="'+sample+'"]');
  await click('[data-action=run]');
  await wait('#out .outcome .chip.'+expected);
 };
 await p.goto(url);await wait('.overviewQuick');await shot('empty');
 await nav('agent');await click('[data-action=add]');await p.fill('#agentID','test-studio');await confirm();
 await wait('[data-action=policies][data-value=test-studio]');
 await click('[data-action=stage][data-value=test-studio]');await click('#confirm');await wait('dialog pre');
 const launcher=path.join(tmp,fs.readdirSync(tmp).find(x=>x.startsWith('test-studio-')),'test-studio-filter');
 const filter=()=>execFileSync(launcher,[],{input:'查一下模型排名',encoding:'utf8'});
 assert.match(filter(),/skill="modeldial"/);
 await click('#close');await click('[data-action=toggle][data-value=test-studio]');await confirm();
 assert.equal(filter(),'查一下模型排名');
 await click('[data-action=toggle][data-value=test-studio]');await confirm();
 await shot('agents');
 await click('[data-action=policies][data-value=test-studio]');await wait('#search');await p.fill('#search','modeldial');
 await click('[data-action=edit]');await opt('newmode','disabled');await confirm();
 await wait('#results .disabled');assert.equal(filter(),'查一下模型排名');
 await p.fill('#search','');await click('[data-check="code-reviewer"]');await click('[data-check="data-analyst"]');
 await click('[data-action=bulk]');await opt('newmode','resident');await confirm();
 await wait('#results .resident');await opt('mode','edited');await shot('policy');
 await nav('debug');await wait('#query');await run(1,'blocked');
 await opt('client','generic');await wait('#out .empty');await p.check('#read');await run(1,'select');
 assert.ok((await p.locator('#out pre').textContent()).length>100);
 await run(3,'none');await run(0,'select');await click('.candidate');await shot('debug');
 await p.uncheck('#read');await run(2,'select');
 await nav('logs');await wait('[data-event]');await opt('source','hook');await p.waitForFunction(()=>document.querySelectorAll('[data-event]').length===3);
 await click('[data-event]');await wait('dialog .details');await click('#close');await click('[data-action=reset]');
 await p.waitForFunction(()=>document.querySelectorAll('[data-event]').length>=8);
 await shot('logs');await nav('chart');await wait('.bars');assert.equal(await p.locator('.metric strong').first().textContent(),'8');
 await shot('stats');
 await nav('origins');await wait('#originSearch');
 const oldFilter=await p.locator('#originSearch').elementHandle();
 await opt('client','codex');await oldFilter.waitForElementState('hidden');
 await p.waitForFunction(()=>document.querySelector('#client')?.value==='codex' && document.querySelector('[data-origin]'));
 await wait('[data-action=origin]');
 await shot('origins');
 { // Check the synthetic app-owned copy alongside the managed one.
  await opt('originKind','external');await opt('originStatus','multiple');
  await p.fill('#originSearch','ego lite');await wait('[data-origin="ego-browser"]');
  await click('[data-origin="ego-browser"] [data-action=origin]');await wait('dialog .originEntry');
  const detail=await p.locator('dialog').innerText();
  for(const text of ['2.3.1','2.3.0','已链接','Skills Manager','/Applications/ego lite.app/','/.agents/skills/ego-browser']) assert.ok(detail.includes(text),text);
  await shot('ego-source');await click('#close');
  await nav('debug');await wait('#query');await p.fill('#query','用浏览器打开网站并截图');
  await click('[data-action=run]');await wait('#out .outcome .chip.resident');
  assert.match(await p.locator('#out').innerText(),/ego lite.*2[.]3[.]1/s);
  await nav('logs');await wait('[data-event]');await click('[data-event]');await wait('dialog .details');
  assert.match(await p.locator('dialog').innerText(),/ego lite.*2[.]3[.]1/s);
  await click('#close');
 }
 await nav('home');await wait('[data-event]');await shot('overview');
 await p.setViewportSize({width:390,height:844});await shot('mobile');
 for(const k of ['home','layers','origins','agent','logs','chart','debug']){
  await nav(k);await p.waitForTimeout(250);
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),k+' overflow')
 }
 assert.deepEqual(errors,[]);
 console.log('OK Chrome: onboarding, filter, pause/resume, policy + batch, debug + Markdown, logs, stats, sources, 7 mobile views')
 }finally{await b.close()}
}
main().catch(e=>{console.error(e.message.slice(0,600));process.exitCode=1}).finally(()=>{
 proc.kill('SIGINT');proc.on('exit',()=>fs.rmSync(tmp,{recursive:true,force:true}))
})
