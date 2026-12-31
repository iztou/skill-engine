const {isolated}=require('./isolated_console.cjs');
const path=require('node:path');
const assert=require('node:assert/strict');
const setup=String.raw`
from datetime import datetime,timedelta
from unittest.mock import patch
from skill_engine.usage import return_read
db=sqlite3.connect(home/"skills-manager.db")
for name,hits in [('spec-writer',14),('staff-handbook',2),('create-page',1),('generate-doc',4),('doc-alternate',2)]:
    path=home/"skills"/name
    path.mkdir()
    (path/"SKILL.md").write_text('---\nname: '+name+'\n---\n## About\nprivate seed text')
    desc="Create and export a structured business document with its order history" if 'doc' in name else name
    db.execute("INSERT INTO skills VALUES (?,?,?,?,1,'ok')",(name,name,desc,str(path)))
    for i in range(hits):
        with patch("skill_engine.events.time.time",return_value=(datetime.now()-timedelta(days=i)).timestamp()):
            console.work.events.add('generic','cli',dict(decision="select",selected=name,reason="intent",
               document=dict(bytes=2222)),10+i,"private prompt")
db.commit()
db.close()
console.work.change("generic",0,changes={"staff-handbook":"on_demand"})
ref="s1-"+"a"*72
console.work.events.add("pi","hook",dict(decision="select",selected="spec-writer",reason="intent",
    document=dict(bytes=18500)),12,"secret input",returned=dict(bytes=2100,reference=ref,count=6,initial_parts=[1,3]))
return_read(console.work.events.path,ref,"4",250)
`;
async function check(page,tmp){
 const nav=key=>page.click('#nav [data-value="'+key+'"]');
 const shot=async key=>{
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,key);
  if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,key+'.png'),fullPage:true});
 };
 await nav('insights');
 await page.locator('#recommendations [data-plan=core]').waitFor();
 for(const key of ['core','on_demand','low','overlap'])assert.ok(await page.locator('[data-plan='+key+']').count());
 await page.getByText('14 / 14',{exact:true}).waitFor();
 await shot('insights');
 await page.locator('[data-plan=core] button').first().click();
 await page.fill('#simulationQuery','spec-writer');
 await page.click('#simulate');
 await page.locator('#simulationResult').getByText('常驻命中').waitFor();
 assert.ok(!(await page.locator('#simulationResult').innerText()).includes('private'));
 await page.click('#close');
 await page.click('#viewAudit');
 await page.locator('#auditLog').getByText('staff-handbook').first().waitFor();
 await page.click('#close');
 await page.selectOption('#client','pi');
 await page.locator('#observationGate').getByText('1 / 14',{exact:true}).waitFor();
 await nav('logs');
 await page.selectOption('#loading','returned');
 await page.waitForFunction(()=>document.querySelectorAll('[data-event]').length===1);
 await page.locator('[data-event]').first().click();
 const record=page.locator('#contextDetail');
 await record.getByText(/仅返回/).first().waitFor();
 assert.match(await record.innerText(),/2,100 B/);
 assert.match(await record.innerText(),/第 4 段/);
 await page.selectOption('#routeFeedback','wrong');
 await page.selectOption('#expectedSkill','staff-handbook');
 await page.selectOption('#trafficKind','test');
 await page.click('#saveFeedback');
 await page.locator('dialog').waitFor({state:'hidden'});
 await page.selectOption('#traffic','test');
 await page.locator('[data-event]').getByText(/选错/).first().waitFor();
 await page.locator('[data-event]').first().click();
 assert.equal(await page.inputValue('#routeFeedback'),'wrong');
 // Reopening the dialog fetches the choices asynchronously. Check the
 // persisted selection after the choices arrive, without changing it.
 await page.locator('#expectedSkill option[value="staff-handbook"]').waitFor({state:'attached'});
 assert.equal(await page.inputValue('#expectedSkill'),'staff-handbook');
 await shot('returned');
 await page.click('#close');
 await nav('chart');
 await page.locator('#returnedUsage').getByText(/2,100 B/).first().waitFor();
 await nav('debug');
 await page.fill('#query','spec-writer');
 await page.click('[data-action=run]');
 await page.locator('#rankExplanation').waitFor();
 await page.locator('#rankExplanation summary').click();
 assert.match(await page.locator('#rankExplanation').innerText(),/前两名分差/);
 await shot('explanation');
 await nav('agent');
 await page.locator('[data-host=pi]').getByText('分段补读').waitFor();
 await page.click('[data-action=stage][data-value=pi]');
 await page.selectOption('#stageMode','segmented');
 await page.click('#confirm');
 await page.locator('dialog h2').filter({hasText:'工作区入口'}).waitFor();
 await page.click('#close');
 await nav('insights');
 await page.setViewportSize({width:390,height:844});
 await page.selectOption('#client','generic');
 await page.locator('#recommendations [data-plan=core]').waitFor();
 await shot('insights-mobile');
 await page.selectOption('#client','pi');
 await page.locator('#observationGate').getByText('0 / 14',{exact:true}).waitFor();
}
isolated(setup,check).then(()=>console.log('Insights, simulation, audit, delivery, feedback, explain and mobile passed.'))
 .catch(e=>{console.error(e);process.exitCode=1});
