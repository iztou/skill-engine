const {isolated} = require('./isolated_console.cjs');
const assert = require('node:assert/strict');

isolated(`
from skill_engine.hybrid_runtime import record
from time import monotonic
for i in range(16):
    record(console.work.events, "codex", "000000000001", "initial", {"candidates":1}, "secret", monotonic(), False)
record(console.work.events, "codex", "000000000001", "load_skill",
    dict(skill="sample-check", label="A <b> B", cached=1, parts="2,4", saved=512), "private", monotonic(), False)
`, async page=>{
  await page.locator('#nav [data-value="hybrid"]').click();
  const content=page.locator('#page');
  await content.getByText('分段缓存命中',{exact:false}).first().waitFor();
  const html=await content.innerHTML();
  assert(html.includes('A &lt;b&gt; B'));
  assert(html.includes('512 B') && html.includes('2,4'));
  assert(!html.includes('private') && !html.includes('secret'));
  await page.locator('#next').click();
  await content.getByText(/第 2 页/).waitFor();
  await page.locator('#filter').selectOption('pi');
  await content.getByText('暂无混合路由记录').waitFor();
  console.log('Hybrid UI OK');
}).catch(e=>{console.error(e);process.exitCode=1});
