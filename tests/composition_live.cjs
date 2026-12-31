'use strict';
// Wired to an isolated, already running console by the integration harness. Never
// print the console URL, preview tokens or request bodies, including on failure.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const readline=require('node:readline');
const {chromium}=require('playwright');

let phase='checking isolated fixture';
async function main(){
 const {COMPOSITION_ROOT:folder,COMPOSITION_URL:url}=process.env;
 assert(/^http:\/\/127\.0\.0\.1:\d{1,5}\/#[\w-]+$/.test(url));
 assert(path.isAbsolute(folder)&&fs.lstatSync(folder).isDirectory());
 const origin=new URL(url).origin,root=fs.realpathSync(folder);
 assert(root.startsWith(fs.realpathSync('/tmp')+path.sep));
 const names=['ponytail-audit','ponytail-review'];
 const checkTargets=data=>{
  assert(Array.isArray(data.targets)&&data.targets.length);
  for(const target of data.targets){
   assert(path.isAbsolute(target)&&!target.split(path.sep).includes('..'));
   // A missing destination is expected before deployment. Verify its actual
   // parent and reject broken symlinks or links to production skill directories.
   assert(fs.realpathSync(path.dirname(target)).startsWith(root+path.sep));
   if(fs.lstatSync(target,{throwIfNoEntry:false}))assert(fs.realpathSync(target).startsWith(root+path.sep));
  }
 };
 const checkStatus=(data,state)=>{
  assert.equal(data.name,'ponytail-quality');
  assert.equal(data.state,state);
  assert(data.writable);
  assert.deepEqual(data.members.map(m=>m.name).sort(),names);
  assert(data.members.every(m=>m.repo==='skill-engine-fixture/ponytail'));
  checkTargets(data);
 };
 const env={...process.env};
 delete env.COMPOSITION_URL;
 const browser=await chromium.launch({channel:'chrome',headless:true,env});
 try{
  const page=await browser.newPage({serviceWorkers:'block',viewport:{width:1360,height:960}});
  const capture=async name=>{
   if(process.env.COMPOSITION_CAPTURE==='1'){
    await page.screenshot({path:path.join(root,name+'.png'),fullPage:true,animations:'disabled'});
   }
  };
  page.setDefaultTimeout(60000);
  const errors=[];
  page.on('pageerror',()=>errors.push('page error'));
  let approved;
  await page.route('**/*',route=>{
   const request=route.request(),{origin:host,pathname}=new URL(request.url());
   if(host!==origin)return route.abort();
   if(request.method()==='GET'&&/^\/(?:[\w.-]+\.(?:js|svg|css))?$/.test(pathname))return route.continue();
   if(request.method()!=='POST')return route.abort();
   if(/^\/api\/(?:init|stats|records|composition_status|composition_preview)$/.test(pathname))return route.continue();
   if(pathname==='/api/governance_status'||
      (pathname==='/api/governance_start'&&request.postDataJSON().online===false))return route.continue();
   if(pathname==='/api/composition_apply'&&approved){
    const {op,token}=request.postDataJSON();
    if(op===approved.op&&token===approved.token){
     approved=null;
     return route.continue();
    }
   }
   errors.push('unexpected request');
   return route.abort();
  });
  // A rejected apply can close the page before a scheduled refresh. Do not let a
  // pending Playwright rejection print a trace with the original navigation URL.
  const wait=action=>page.waitForResponse(r=>r.url()===origin+'/api/composition_'+action).catch(()=>null);
  const status=async(promise,state)=>{
   const response=await promise;
   assert(response.ok());
   const current=await response.json();
   checkStatus(current,state);
   await page.locator(`#composition[data-state="${state}"]`).waitFor();
   return current;
  };
  async function apply(op,before,after){
   phase='checking '+op+' preview';
   const preview=wait('preview');
   await page.locator(`[data-compose-preview="${op}"]`).click();
   const plan=await (await preview).json();
   checkStatus(before,before.state);
   assert(before.actions.includes(op)&&plan.op===op&&plan.writable&&plan.token);
   checkTargets(plan);
   await page.locator('#compositionReview').waitFor();
   if(op==='sync')assert(plan.diff&&await page.locator('#compositionDiff').isVisible());
   if(op==='sync')await capture('update');
   phase='applying '+op;
   const result=wait('apply'),refreshed=wait('status');
   approved={op,token:plan.token};
   await page.locator('#compositionConfirm').click();
   assert((await result).ok()&&!approved);
   phase='verifying '+op;
   const current=await status(refreshed,after);
   assert.equal(current.deployed,after==='synced');
   assert(current.members.every(m=>m.deployed!==current.deployed));
   assert.equal(errors.length,0);
   return current;
  }
  phase='opening isolated console';
  await page.goto(url);
  await page.locator('#nav [data-value=governance]').click();
  await page.locator('#govPairs>summary').click({timeout:12000});
  await page.locator('#govPairs .govCompare>summary').first().click();
  const first=wait('status');
  await page.locator('#govPairs [data-gov=compose]').click({timeout:4000});
  const created=await apply('create',await status(first,'available'),'synced');
  await capture('published');
  phase='checking composition roles';
  await page.locator('#nav [data-value=governance]').click();
  await page.locator('#govRows').getByText('组合入口',{exact:true}).waitFor({timeout:12000});
  assert.equal(await page.locator('#govRows').getByText('组合来源',{exact:true}).count(),2);
  const again=wait('status');
  await page.locator('#nav [data-value=composition]').click();
  await status(again,'synced');
  phase='awaiting Git update';
  const input=readline.createInterface({input:process.stdin,terminal:false});
  console.log('READY_FOR_UPDATE');
  const {done}=await input[Symbol.asyncIterator]().next();
  input.close();
  assert(!done);
  phase='rechecking Git sources';
  const pending=wait('status');
  await page.locator('#compositionCheck').click();
  const synced=await apply('sync',await status(pending,'pending'),'synced');
  assert(created.version&&synced.version&&created.version!==synced.version);
  await apply('restore',synced,'restored');
  await capture('restored');
  console.log('RESTORED');
 }finally{await browser.close()}
}
main().catch(()=>{console.error('Composition UI check failed while '+phase);process.exitCode=1});
