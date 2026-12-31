// Exercise the shipped language selector with an isolated manager and real HTTP server.
const assert = require('node:assert/strict');
const {isolated} = require('./isolated_console.cjs');

isolated('', async page => {
  const heading = page.locator('h1');
  await heading.waitFor();
  assert.equal(await heading.innerText(), 'Overview');
  const language = page.locator('#language');
  const nav = page.locator('#nav [data-action="go"]');
  assert.equal(await language.inputValue(), 'en-US');
  assert.equal(await nav.count(), 12);
  const labels = await nav.allTextContents();
  assert.deepEqual(labels, ['Overview','Agent Setup','Skill Policies','Skill Sources',
    'Skill Governance','Compositions','Routing Log','Usage','Hybrid Routing',
    'Task Evaluation','Runtime & Tuning','Routing Debugger']);
  const switchTo = async (locale, title) => {
    await language.selectOption(locale);
    await page.getByRole('heading', {name:title, exact:true, level:1}).waitFor();
    assert.equal(await page.locator('html').getAttribute('lang'), locale);
    assert.equal(await language.inputValue(), locale);
    assert.equal(new URL(page.url()).hash, '');
  };
  await page.locator('#nav [data-value="debug"]').click();
  await page.locator('#query').waitFor();
  await switchTo('zh-CN', '检索调试');
  assert.equal(await nav.first().innerText(), '工作概览');
  await page.reload();
  await page.getByRole('heading', {name:'工作概览', level:1}).waitFor();
  await switchTo('en-US', 'Overview');
  await page.locator('#nav [data-value="debug"]').click();
  await page.locator('#query').fill('示例任务 <b>preserve me</b>');
  await page.locator('[data-action="run"]').click();
  await page.locator('#out .outcome').waitFor();
  assert.equal(await page.locator('#query').inputValue(), '示例任务 <b>preserve me</b>');
  assert.equal(await page.locator('#out b:has-text("preserve me")').count(), 0);
  assert.equal(await page.evaluate(() => JSON.stringify(sessionStorage).includes('preserve me')), false);
  let prompted = false;
  page.once('dialog', async dialog => {
    prompted = dialog.type() === 'confirm';
    await dialog.dismiss();
  });
  await language.selectOption('zh-CN');
  assert(prompted);
  assert.equal(await language.inputValue(), 'en-US');
  assert.equal(await page.locator('#query').inputValue(), '示例任务 <b>preserve me</b>');
  for (const k of ['home','agent','layers','origins','logs','chart','hybrid','evaluation','insights','debug']) {
    await page.locator('#nav [data-value="'+k+'"]').click();
    await page.waitForFunction(key => {
      const active = document.querySelector('#nav .active');
      return active?.dataset.value === key && active.textContent === document.querySelector('h1')?.textContent;
    }, k);
    assert.doesNotMatch(await page.locator('main').innerText(), /\p{Script=Han}/u, k);
  }
  console.log('English and Chinese console OK');
}, {language:null}).catch(error => { console.error(error); process.exitCode = 1; });
