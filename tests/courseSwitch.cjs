// No live hardware. Check that the existing v1 draft survives switching and a new tab.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
(async () => {
  const browser = await chromium.launch({ channel: 'chrome' });
  try {
    const origin = process.env.LESSON_URL || 'http://127.0.0.1:5173';
    const context = await browser.newContext();
    const page = await context.newPage();
    page.setDefaultTimeout(9000);
    const topic = p => p.frameLocator('iframe').getByLabel('主题', {exact:true});
    const draft = p => p.evaluate(() => localStorage.getItem('writing.social.v1'));
    const lesson = page.frameLocator('iframe');
    const switchTo = id => lesson.getByTestId('switch-unit-' + id).click();
    await page.goto(origin + "/tablet.html?unit=unit-3");
    await topic(page).fill('社交媒体');
    await lesson.getByLabel('对象', {exact:true}).fill('university students');
    await page.waitForFunction(() => JSON.parse(localStorage.getItem('writing.social.v1')).reading.people === 'university students');
    const original = await draft(page);
    await switchTo('unit-speaking-welcome');
    await lesson.getByTestId('wukong-mirror-drawer-toggle').click();
    await lesson.getByLabel(/手动回执模式/).check();
    await lesson.getByTestId('wukong-mirror-drawer-close').click();
    await lesson.getByRole('button', {name:'开始练习',exact:true}).click();
    await lesson.getByTestId('speaking-listening-card').waitFor();
    assert.equal(await draft(page), original);
    assert.ok(await page.evaluate(() => localStorage.getItem('writing.student') !== localStorage.getItem('welcome.student')));
    await switchTo('unit-3');
    assert.equal(await topic(page).inputValue(), '社交媒体');
    assert.equal(await draft(page), original);
    await page.close();
    const reopened = await context.newPage();
    await reopened.goto(origin + "/tablet.html?unit=unit-3");
    assert.equal(await topic(reopened).inputValue(), '社交媒体');
    assert.equal(await draft(reopened), original);
    console.log('PASS writing v1 draft, speaking session, distinct IDs, switch back, reopen');
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
