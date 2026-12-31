// Exercise the standalone file with an offline browser and a disposable profile.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium } = require('playwright');

assert.ok(process.env.REVIEW_ARCHIVE_ROOT, 'Set REVIEW_ARCHIVE_ROOT to the private archive directory');
const report = path.resolve(process.env.REVIEW_ARCHIVE_ROOT, 'v2/index.html');
const url = pathToFileURL(report).href;
const load = name => JSON.parse(fs.readFileSync(path.join(path.dirname(report), name + '.json')));
const first = load('acceptance-first');
const rows = first.candidate.suites['acceptance-v2'].cases;
const diff = first.comparison['acceptance-v2'];
const ids = list => list.map(row => row.id);
const filters = {
  all: ids(rows), regressions: diff.regressions, fixed: diff.fixed, unresolved: diff.unresolved,
  protected: ids(rows.filter(r => r.expected === 'blocked' && (r.active || r.load_allowed || r.replay.delivered))),
  missed: ids(rows.filter(r => r.group === 'multi' && r.outcome.missed)),
};

async function run(browser, width) {
  const mobile = width < 760;
  const context = await browser.newContext({ viewport: { width, height: mobile ? 790 : 960 },
                                            offline: true, hasTouch: mobile, isMobile: mobile });
  const page = await context.newPage();
  page.setDefaultTimeout(3500);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('request', req => { if (!req.url().startsWith('file:')) errors.push('network request'); });
  page.on('console', msg => { if (msg.type() === 'error') errors.push(msg.text()); });
  const $ = selector => page.locator(selector);
  const listed = () => $('[data-case]').evaluateAll(items => items.map(i => i.dataset.case));
  const checkSize = async () => assert.ok(await page.evaluate(() =>
    document.documentElement.scrollWidth <= innerWidth &&
    [...document.querySelectorAll('#detail, #list, #sources')].filter(e => e.clientWidth)
      .every(e => e.scrollWidth <= e.clientWidth + 1)), 'horizontal overflow at ' + width);
  const snap = async id => {
    await $('[data-case="' + id + '"]').click();
    assert.equal(await $('#detail').getAttribute('data-id'), id);
    assert.ok((await $('#detail').innerText()).includes(id));
    assert.equal(await $('#detail [data-version]').count(), 3);
    assert.match(await $('#detail').innerText(), /真实模型/);
    await checkSize();
  };
  const back = async () => { if (mobile) await $('#back').click(); };
  await page.goto(url);
  assert.match(await $('body').innerText(), /未通过/);
  assert.deepEqual(Object.values(filters).map(s => s.length), [300, 11, 56, 64, 4, 25]);
  await checkSize();
  for (const [name, expected] of Object.entries(filters)) {
    const control = $('[data-filter="' + name + '"]');
    await control.click();
    assert.equal(await control.getAttribute('aria-pressed'), 'true');
    assert.deepEqual((await listed()).sort(), [...expected].sort(), name);
  }
  await $('#reset').click();
  await $('#language').selectOption('zh');
  assert.equal((await listed()).length, 150);
  await $('#group').selectOption('multi');
  assert.deepEqual((await listed()).sort(), ids(rows.filter(r => r.language === 'zh' && r.group === 'multi')).sort());
  await $('#search').fill('双向文字排版');
  await snap('H2016-zh');
  const multi = await $('#detail').innerText();
  for (const s of ['书展', '固定左侧封面', '双向文字排版', 'digital-eguide', '2/2']) assert.ok(multi.includes(s), s);
  await back();
  await $('#reset').click();
  await $('#search').fill('PIXIJS-BLEND-MODES');
  assert.ok((await listed()).includes('H2015-en'));
  await $('#search').fill('Where beams cross');
  assert.deepEqual(await listed(), ['H2015-en']);
  await snap('H2015-en');
  assert.match(await $('[data-version="stable"]').innerText(), /pixijs-blend-modes/);
  assert.match(await $('[data-version="next"]').innerText(), /pixijs-scene-sprite/);
  await back();
  await $('#search').fill('h2062-en');
  await snap('H2062-en');
  const stale = (await $('#detail').innerText()).replaceAll(',', '');
  for (const s of ['html-ppt-taste-editorial', 'web-prototype', '受限误投', '受限目标', '三版对照', '636', '5167', '5803']) {
    assert.ok(stale.includes(s), s);
  }
  await back();
  await $('#search').fill('zz-no-matches-zz');
  assert.deepEqual(await listed(), []);
  assert.match(await $('body').innerText(), /没有匹配/);
  await $('#reset').click();
  await $('[data-filter="missed"]').click();
  const missing = await listed();
  await snap(missing[0]);
  assert.match(await $('#detail').innerText(), /漏项/);
  await $('#next').click();
  assert.equal(await $('#detail').getAttribute('data-id'), missing[1]);
  await $('#prev').click();
  assert.equal(await $('#detail').getAttribute('data-id'), missing[0]);
  await back();
  await $('#open-sources').click();
  assert.ok(await $('#sources').isVisible());
  await checkSize();
  assert.match(await $('#sources').innerText(), /19\s*\/\s*24/);
  const hrefs = await $('#sources a').evaluateAll(items => items.map(a => a.getAttribute('href')));
  for (const name of ['acceptance-first.json', 'legacy-candidate.json', 'desktop-first.json',
                      'desktop-recheck.json', '../quality/acceptance-v2.json']) assert.ok(hrefs.includes(name));
  const reports = ['../../VALIDATION_V2.md', 'case-changes.md', 'integrations.md'];
  const exists = href => fs.statSync(path.resolve(path.dirname(report), href), {throwIfNoEntry: false})?.isFile();
  assert.deepEqual(hrefs.filter(href => href.endsWith('.md')), reports.filter(exists));
  assert.ok(hrefs.every(exists));
  assert.ok(hrefs.every(href => /^[a-z0-9_.\/-]+$/i.test(href)));
  await page.keyboard.press('Escape');
  await page.goto(url + '#H2039-en');
  await page.reload();
  assert.equal(await $('#detail').getAttribute('data-id'), 'H2039-en');
  assert.match(await $('#detail').innerText(), /ego-browser/);
  await checkSize();
  assert.deepEqual(errors, []);
  await context.close();
  console.log(width + 'px: 300 IDs, six filters, search, paired details, byte totals, navigation, links, offline OK');
}

(async () => {
  assert.ok(fs.existsSync(report), 'Generate v2/index.html under REVIEW_ARCHIVE_ROOT with tests/render_v2_review.py');
  const html = fs.readFileSync(report, 'utf8');
  assert.doesNotMatch(html, /\/Users\/|\/home\/|file:\/\/|[cpqs][12]-[a-f0-9]{32}|<script[^>]+src=/i);
  const browser = await chromium.launch({ headless: true, channel: process.env.REVIEW_BROWSER ||
    (fs.existsSync(chromium.executablePath()) ? undefined : 'chrome') });
  try { for (const width of [1340, 360]) await run(browser, width); }
  finally { await browser.close(); }
})().catch(e => { console.error(e.message); process.exitCode = 1; });
