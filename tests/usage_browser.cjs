// Optional regression: NODE_PATH=… node tests/usage_browser.cjs (Playwright + Chrome).
// No live prompts, manager database, agent config or production console are needed.
const assert = require('node:assert/strict');
const {execFileSync, spawn} = require('node:child_process');
const {once} = require('node:events');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {chromium} = require('playwright');

const project = path.resolve(__dirname, '..');
const venv = path.join(project, '.venv', 'bin', 'python');
const python = fs.existsSync(venv) ? venv : 'python3';
const seed = String.raw`
from pathlib import Path
import sqlite3, sys
from skill_engine.events import Events

home = Path(sys.argv[1])
(home / "skills").mkdir()
db = sqlite3.connect(home / "skills-manager.db")
db.executescript("""
CREATE TABLE skills (id,name,description,central_path,enabled,status);
CREATE TABLE skill_tags (skill_id,tag);
CREATE TABLE skill_targets (skill_id,tool,target_path,mode,status);
""")
db.close()
events = Events(home / "ui")

def add(name, size, usage=None, source="desktop", agent="codex"):
    result = dict(decision="select", selected=name, reason="intent", retrieval="hybrid",
                  document=dict(bytes=size, content="private-guide"), matches=[dict(score=85)])
    events.add(agent, source, result, 11, "private-question", usage=usage)

def load(initial, baseline, count=0, parts=(), key=""):
    return dict(injected_bytes=initial, baseline_bytes=baseline, legacy_bytes=min(baseline, 12000),
                part_count=count, initial_parts=list(parts), trace=key * 64)

add("manual", 20480, load(2048, 19456, 12, [2, 9], "a"))
add("overrun", 8192, load(5120, 7168, 4, [1, 2], "b"))
add("brief", 5120, load(4096, 4096))
add("manual", 5120, load(3072, 4096, 3, [1], "c"))
# A measured drill-down must leave out the older record for the very same skill.
add("manual", 16384)
add("historical", 999, source="hook", agent="generic")
# Two actual reads of part 3, one index lookup, one delivery retry per receipt.
for n, (key, part, size) in enumerate([("a","3",384), ("a","3",384), ("a","index",256),
                                        ("b","3",1536), ("b","4",1536)], 1):
    for _ in range(2):
        events.add_read(key * 64, part, size, f"{n:032x}")
`;

function listen(proc) {
  return new Promise((resolve, reject) => {
    let stderr = '';
    const timer = setTimeout(() => reject(Error('Console startup timed out')), 25000);
    proc.once('error', error => { clearTimeout(timer); reject(error); });
    proc.once('exit', code => { clearTimeout(timer); reject(Error('Console stopped: ' + code)); });
    proc.stderr.on('data', chunk => {
      stderr += String(chunk);
      const match = stderr.match(/http:\/\/127\.0\.0\.1:\d+\/#\S+(?=\s)/);
      if (match) { clearTimeout(timer); resolve(match[0]); }
    });
  });
}

function bytes(text, ...values) {
  const normalized = text.replace(/[,\u202f]/g, '').replace(/\s+B\b/g, 'B');
  for (const value of values) {
    assert.match(normalized, new RegExp('(?:^|[^0-9])' + value + 'B'), 'Missing ' + value + ' B in ' + text);
  }
}

async function check(page, url) {
  const errors = [];
  page.setDefaultTimeout(8000);
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', msg => { if (msg.type() === 'error') errors.push(msg.text().slice(0, 100)); });
  await page.route('**/*', route => {
    if (new URL(route.request().url()).origin === new URL(url).origin) return route.continue();
    errors.push('Unexpected external request');
    return route.abort();
  });
  const nav = async key => {
    await page.locator('#nav [data-value="' + key + '"]').click();
    await page.locator('#nav .active[data-value="' + key + '"]').waitFor();
  };
  const rows = page.locator('[data-event]');
  const count = n => page.waitForFunction(n => document.querySelectorAll('[data-event]').length === n, n);
  const filter = async (value, n) => {
    await page.selectOption('#loading', value);
    await count(n);
    assert.equal(await page.inputValue('#loading'), value);
  };
  const detail = async skill => {
    await rows.filter({hasText: skill}).click();
    const text = await page.locator('dialog[open] #contextDetail').innerText();
    assert.doesNotMatch(await page.locator('dialog[open]').innerText(), /private-guide|private-question|a{64}/);
    await page.locator('#close').click();
    await page.locator('dialog[open]').waitFor({state:'hidden'});
    return text;
  };
  const noOverflow = async where => assert.ok(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
    'Document overflows on mobile: ' + where
  );

  await page.goto(url);
  await nav('logs');
  await count(6);
  await filter('measured', 4);
  await filter('segmented', 3);
  await filter('extra', 2);
  const manual = await detail('manual');
  for (const label of ['源文件', '首次注入', '按需补读', '净节省']) assert.ok(manual.includes(label), label);
  bytes(manual, 20480, 2048, 1024, 16384, 384, 256);
  assert.match(manual, /第\s*3\s*段/);
  assert.match(manual, /索引|目录|index/i);
  await filter('over', 1);
  const over = await detail('overrun');
  assert.match(over, /超出|[−-]\s*1,?024/);
  bytes(over, 8192, 5120, 3072, 1024);
  await filter('', 6);
  await filter('full', 1);
  bytes(await detail('brief'), 5120, 4096);
  await filter('unmeasured', 2);
  await page.selectOption('#source', 'hook');
  await count(1);
  assert.match(await detail('historical'), /未计量/);
  await page.selectOption('#filter', 'codex');
  await count(0);
  await page.selectOption('#source', '');
  await count(1);
  assert.match(await detail('manual'), /未计量/);
  await page.locator('[data-action=reset]').click();
  await count(6);
  for (const field of ['#source', '#filter', '#loading']) assert.equal(await page.inputValue(field), '');

  await nav('chart');
  await page.locator('#days').waitFor();
  const summary = await page.locator('#contextSummary').innerText();
  // 38 KiB source, 34 KiB full context, 14 KiB initial + 4 KiB extra. Net 16 KiB saved.
  bytes(summary, 38912, 14336, 4096, 16384);
  assert.match(summary, /47(?:[.]\d+)?\s*%/);
  const bySkill = skill => page.locator('#contextSkills tr').filter({hasText: skill});
  const negative = await bySkill('overrun').innerText();
  bytes(negative, 1024);
  assert.match(negative, /超出|[−-]\s*1,?024/);
  bytes(await bySkill('manual').innerText(), 17408);
  assert.doesNotMatch(await page.locator('#contextSkills').innerText(), /historical/);

  await page.setViewportSize({width:390, height:844});
  await noOverflow('chart');
  await bySkill('manual').locator('[data-action=usageLogs]').click();
  await page.locator('#nav .active[data-value=logs]').waitFor();
  await count(2);
  assert.equal(await page.inputValue('#loading'), 'measured');
  assert.equal(await rows.filter({hasText:'manual'}).count(), 2);
  await noOverflow('logs');
  await page.locator('[data-action=reset]').click();
  await count(6);
  assert.deepEqual(errors, []);
}

async function main() {
  const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'skill-engine-usage-')));
  const env = {...process.env, HOME:tmp, CODEX_HOME:path.join(tmp, '.codex'),
               PYTHONNOUSERSITE:'1', PYTHONPATH:project};
  let browser, proc;
  try {
    execFileSync(python, ['-B', '-c', seed, tmp], {cwd:tmp, env});
    proc = spawn(python, ['-B', '-m', 'skill_engine', 'console', '--home', tmp,
                         '--workspace', path.join(tmp, 'ui')], {cwd:tmp, env, stdio:['ignore','ignore','pipe']});
    const url = await listen(proc);
    browser = await chromium.launch({channel:'chrome', headless:true});
    const page = await browser.newPage({viewport:{width:1400, height:940}});
    await page.addInitScript(lang => sessionStorage.setItem('skill-engine.language', lang), 'zh-CN');
    await check(page, url);
    console.log('Usage console regression passed (desktop + mobile).');
  } finally {
    if (browser) await browser.close();
    if (proc?.pid && proc.exitCode === null && proc.signalCode === null) {
      const exited = once(proc, 'exit');
      proc.kill('SIGINT');
      await exited;
    }
    fs.rmSync(tmp, {recursive:true, force:true});
  }
}

main().catch(error => { console.error(error.stack?.slice(0, 1200)); process.exitCode = 1; });
