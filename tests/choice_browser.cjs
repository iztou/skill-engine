'use strict';
// The isolated console uses a temporary home, a real SQLite event store and only loopback requests.
const {isolated} = require('./isolated_console.cjs');
const assert = require('node:assert/strict');

const setup = String.raw`
import json, time
from skill_engine.choice_usage import confirm_initial
events = console.work.events

def item(slot, status, label, name="invoice-check", size=0):
    return dict(slot=slot, skill=name, label=label, status=status, feedback="",
                mode="resident" if status=="resident" else "on_demand",
                implementation="v"+str(slot), provider="demo-suite", version="2026.1",
                source_bytes=size, part_count=9 if size else 0)

def task(n, decision, initial, candidates, *, parts=(), summary=0, limited=False):
    return dict(id="t"+str(n), decision=decision, reason="policy_disabled" if decision=="blocked" else "intent",
                candidates=candidates, initial_bytes=initial, summary_bytes=summary, parts=list(parts), limited=limited)

def add(groups, turn=None):
    return events.add("codex", "desktop", dict(decision="ambiguous", reason="multiple_candidates",
                      retrieval="hybrid", _choices=groups), 18, "private-test-prompt", turn=turn)

events.add("pi", "hook", dict(decision="none", reason="translation"), 7, "private-control")
add([task(1,"ambiguous",311,[item(1,"declined","已放弃甲"),item(2,"declined","已放弃乙")],summary=311),
     task(2,"select",601,[item(1,"selected","未确认正文",size=4911)],parts=[3])], "b"*32)
add([task(1,"ambiguous",412,[item(1,"offered","未决甲"),item(2,"offered","未决乙")],summary=412),
     task(2,"resident",0,[item(1,"resident","常驻实现","inventory")]),
     task(3,"blocked",0,[])])
event = add([task(1,"ambiguous",413,[item(1,"unselected","另一份候选"),item(2,"selected",
                "发票核验 <strong>财务</strong> " + "international"*12, size=12600)],summary=413),
             task(2,"select",1361,[dict(item(1,"selected","库存核对","inventory",size=7400),revoked=True)],parts=[1,4],limited=True)],
             "a"*32)
with sqlite3.connect(events.path) as db:
    assert confirm_initial(db,"a"*32,1774)
    for n,(part,parts,size,proof) in enumerate([("start",[2,5],1701,None),("7",[7],839,b"pending"),("index",[],207,None)]):
        db.execute("""INSERT INTO choice_reads(receipt,event_id,task,slot,ts,part,parts,bytes,proof)
                      VALUES (?,?,?,?,?,?,?,?,?)""",(bytes([n]),event,"t1",2,time.time()+n,part,json.dumps(parts),size,proof))
`;

const expectBytes = (text, ...amounts) => {
  const flat = text.replaceAll(',', '').replace(/\s+B\b/g, 'B');
  for (const n of amounts) assert.match(flat, new RegExp('(?:^|[^0-9])'+n+'B'));
};

async function check(page) {
  const nav = key => page.click('#nav [data-value="'+key+'"]');
  const close = () => page.click('dialog[open] #close');
  const open = id => page.click('[data-route="'+id+'"]');
  const detail = page.locator('dialog[open] #choiceDetail');
  const fits = async () => assert.ok(await page.evaluate(() =>
    [document.documentElement, ...document.querySelectorAll('dialog[open], #choiceSummary, #choiceDetail, .choice-option')]
      .every(el => el.scrollWidth <= el.clientWidth + 1)));
  await nav('logs');
  await page.locator('#loading').waitFor();
  await page.locator('[data-route="4"]').waitFor();
  assert.equal(await page.locator('#loading option[value=cooperative]').count(), 1);
  assert.match(await page.innerText('[data-route="4"]'), /2 个子任务/);
  await open(4);
  const text = await detail.innerText();
  assert.doesNotMatch(text, /private-test-prompt|undefined|NaN/);
  assert.match(text, /<strong>财务<\/strong>/);
  for (const word of ['补读已禁止', '已选', '未选', '预算受限', '初始摘要', '初始正文', '选读', '补读', '目录', '已确认', '仅返回', '缺回执', '第 2、5 段', '第 7 段']) {
    assert.ok(text.includes(word), word);
  }
  expectBytes(text, 413, 1361, 1701, 839, 207, 20000, 4521, 15479, 6000, 12000);
  await fits();
  await page.setViewportSize({width:360,height:780});
  await fits();
  const candidate = slot => detail.locator('[data-task="t1"][data-slot="'+slot+'"]');
  const submit = async (slot,label) => {
    const row = candidate(slot);
    await row.locator('select').selectOption(label);
    const posted = page.waitForResponse(r => r.url().endsWith('/api/choice_feedback'));
    await row.locator('button').click();
    const reply = await posted;
    assert.deepEqual(reply.request().postDataJSON(),{id:4,agent:'codex',task:'t1',slot,label});
    assert.ok(reply.ok());
    await row.locator('[role=status]').filter({hasText:/已保存|已清除/}).waitFor();
  };
  await page.route('**/api/choice_feedback', route=>route.fulfill({status:409}), {times:1});
  await candidate(2).locator('select').selectOption('correct');
  await candidate(2).locator('button').click();
  await candidate(2).locator('[role=status]').filter({hasText:/页面数据已过期/}).waitFor();
  assert.ok(await candidate(2).locator('button').isEnabled());
  await submit(2,'correct');
  await submit(1,'wrong');
  await close();
  await open(4);
  assert.equal(await candidate(2).locator('select').inputValue(), 'correct');
  assert.equal(await candidate(1).locator('select').inputValue(), 'wrong');
  assert.equal(await page.inputValue('#routeFeedback'), '');
  await submit(1,'');
  await close();
  await open(4);
  assert.equal(await candidate(1).locator('select').inputValue(), '');
  assert.equal(await candidate(2).locator('select').inputValue(), 'correct');
  await close();
  await open(3);
  assert.match(await detail.innerText(), /常驻/);
  assert.match(await detail.innerText(), /禁止|拦截/);
  assert.match(await detail.innerText(), /待选|待选择/);
  assert.doesNotMatch(await detail.innerText(), /比源文件少|超出源文件/);
  await close();
  await open(2);
  assert.match(await detail.innerText(), /放弃|拒选/);
  assert.match(await detail.innerText(), /缺回执/);
  await close();
  await nav('chart');
  const stats = page.locator('#choiceSummary');
  const summary = await stats.innerText();
  expectBytes(summary, 24911, 1136, 1962, 2747, 3062, 839, 601, 5845, 19066);
  assert.match(await page.innerText('.metrics'), /首轮命中率/);
  assert.match(summary, /3 次请求/);
  assert.match(summary, /7 个子任务/);
  await fits();
  await stats.locator('button').click();
  await page.waitForFunction(() => document.querySelector('#loading')?.value === 'cooperative');
  assert.equal(await page.locator('[data-route]').count(),3);
  await fits();
  await nav('chart');
  await page.locator('#days').waitFor();
  await page.selectOption('#filter','pi');
  await stats.waitFor({state:'detached'});
  await fits();
}
isolated(setup, check).then(() => console.log('Cooperative usage, feedback, policies and mobile layout passed.'))
  .catch(error => {console.error(error.stack); process.exitCode = 1;});
