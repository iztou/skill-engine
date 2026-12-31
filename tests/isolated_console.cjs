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

async function isolated(setup, check, {language = 'zh-CN'} = {}) {
  const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'skill-engine-usage-')));
  const env = {...process.env, HOME:tmp, CODEX_HOME:path.join(tmp, '.codex'),
               PYTHONNOUSERSITE:'1', PYTHONPATH:project};
  let browser, proc;
  try {
    execFileSync(python, ['-B', '-c', seed + setup, tmp], {cwd:tmp, env});
    proc = spawn(python, ['-B', '-m', 'skill_engine', 'console', '--home', tmp,
                         '--workspace', path.join(tmp, 'ui')], {cwd:tmp, env, stdio:['ignore','ignore','pipe']});
    const url = await listen(proc);
    browser = await chromium.launch({channel:'chrome', headless:true});
    const page = await browser.newPage({viewport:{width:1400, height:940}});
    if (language) await page.addInitScript(lang => sessionStorage.setItem('skill-engine.language', lang), language);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', req => {
      if (new URL(req.request().url()).origin === new URL(url).origin) return req.continue();
      errors.push('Unexpected external request');
      return req.abort();
    });
    page.setDefaultTimeout(5000);
    await page.goto(url);
    await check(page, tmp);
    assert.deepEqual(errors, []);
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
from skill_engine.cli import parser
from skill_engine.console import Console
console = Console(parser().parse_args(["console", "--home", str(home), "--workspace", str(home / "ui")]))
post = console.call
`;
module.exports = {isolated};
