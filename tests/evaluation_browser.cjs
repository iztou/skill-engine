const {isolated} = require('./isolated_console.cjs');
const assert = require('node:assert/strict');
isolated(`
from skill_engine.hybrid_runtime import record
from time import monotonic
for i in range(1,4):
    record(console.work.events,'codex',str(i),'initial',{},'',monotonic(),False)
`,async page=>{
  await page.locator('#nav [data-value="evaluation"]').click();
  const area=page.locator('#page');
  await area.getByText('待判定 3').waitFor();
  assert((await area.innerText()).includes('N/A'));
  await page.locator('[data-action="evaluate"]').first().click();
  await page.locator('#need').selectOption('native');
  await page.locator('#quality').selectOption('pass');
  await page.locator('#saveEvaluation').click();
  await area.getByText('无需加载 1').waitFor();
  await page.locator('[data-action="evaluate"]').nth(1).click();
  await page.locator('#need').selectOption('required');
  await page.locator('#expected').fill('sample-check');
  await page.locator('#quality').selectOption('fail');
  await page.locator('#saveEvaluation').click();
  await area.getByText('技能漏加载 1').waitFor();
  await page.locator('#grade').selectOption('missing');
  await area.getByText(/共 1 条/).waitFor();
  await page.locator('#evidence').selectOption('executable');
  await area.getByText('暂无匹配的回合').waitFor();
  console.log('Evaluation UI OK');
}).catch(e=>{console.error(e);process.exitCode=1});
