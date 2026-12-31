// Real browser, private throwaway registration and guides.
const {isolated} = require('./isolated_console.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const setup = String.raw`
for folder, label in (("grok-bot","Grok Bot"),("hermes-agent","Hermes Agent")):
    base = home/"Applications/OpenBot.app/Contents/Resources/agent-import"/folder
    base.mkdir(parents=True)
    (base/"SKILL.md").write_text("---\nname: openbot-export\n---\n# Export "+label)
scan = post("discover", {"agent":"codex"})
data = dict(agent="codex",revision=scan["revision"],priority=0,dynamic=True,
            ids=[i["id"] for i in scan["items"] if i["name"]=="openbot-export"])
review = post("import_preview",data)
post("import_save",dict(data,token=review["token"]))
`;

async function check(page, tmp) {
  const guide=path.join(tmp,'Applications/OpenBot.app/Contents/Resources/agent-import/grok-bot/SKILL.md');
  const open=async () => page.click('[data-action=updates]');
  await page.click('#nav [data-value=origins]');
  await open();
  await page.getByText('暂无多实现登记').waitFor();
  await page.selectOption('#client','codex');
  const row=page.locator('[data-version-row]').filter({hasText:'Grok Bot'});
  const verify=async label=>row.getByText(label,{exact:true}).first().waitFor();
  const button=async name=>row.locator('[data-update='+name+']').click();
  const save=async()=>page.click('#saveUpdate');
  await verify('正常');
  fs.appendFileSync(guide,'\nNew <b>version</b>');
  await page.click('#refresh');
  await verify('内容变更');
  await button('accept');
  await page.locator('#versionDiff').getByText('+New <b>version</b>',{exact:false}).waitFor();
  assert.equal(await page.locator('#versionDiff b').count(),0);
  fs.appendFileSync(guide,'\nNewer version');
  await save();
  await page.locator('#updateError').filter({hasText:'过期'}).waitFor();
  await page.click('#close');
  await page.click('#refresh');
  await verify('内容变更');
  await button('reject');
  await save();
  await verify('已拒绝');
  await button('accept');
  await page.locator('#versionDiff').filter({hasText:'Newer version'}).waitFor();
  if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,'review.png')});
  await save();
  await verify('正常');
  await button('history');
  await page.locator('[data-restore]').last().click();
  await page.getByText(/旧版指南/).waitFor();
  await save();
  await verify('使用快照');
  assert.match(fs.readFileSync(guide,'utf8'), /Newer version/);
  await button('disable');
  await save();
  await verify('已禁用');
  await button('enable');
  await save();
  await verify('使用快照');
  await page.setViewportSize({width:390,height:844});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  if(process.env.SHOTS){
    await page.waitForFunction(()=>!document.querySelector('#notice').textContent);
    await page.screenshot({path:path.join(process.env.SHOTS,'updates-mobile.png'),fullPage:true});
  }
  await page.selectOption('#client','pi');
  await page.getByText('暂无多实现登记').waitFor();
}
isolated(setup,check).then(()=>console.log('Update review, stale version, reject, accept, rollback, mobile passed.'))
 .catch(err=>{console.error(err);process.exitCode=1});
