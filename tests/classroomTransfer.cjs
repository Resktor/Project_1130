// Run with run_classroom.py --transfer. Only a disposable student and local assets.
const assert = require('node:assert/strict');
const { randomBytes } = require('node:crypto');
const { readFileSync, mkdirSync } = require('node:fs');
const { join } = require('node:path');
const { chromium } = require('playwright');
const url = process.env.LESSON_URL;
assert.match(url, /^http:\/\/127\.0\.0\.1:\d+$/);
const bank = JSON.parse(readFileSync(join(__dirname, '../backend/kb/unit1_kb.json'), 'utf8')).quizBank;
const samples = JSON.parse(readFileSync(process.env.CLASSROOM_EXAMPLES, 'utf8')).speaking;
const dir = process.env.CLASSROOM_SCREENSHOTS;

(async () => {
  const browser = await chromium.launch({ channel: 'chrome' });
  const page = await browser.newPage({ viewport: { width: 1194, height: 834 }, hasTouch: true });
  const blocked = [];
  const errors = [];
  try {
    page.setDefaultTimeout(7000);
    page.on('pageerror', (e) => errors.push(e.message));
    await page.route('**/*', (r) => {
      const target = new URL(r.request().url());
      if (target.origin !== url || /\/(robot|microphone|prepare-voice)$/.test(target.pathname)) {
        blocked.push(target.pathname);
        return r.abort();
      }
      return r.continue();
    });
    const button = (name, root = page) => root.getByRole('button', { name, exact: true });
    const click = (name, root) => button(name, root).tap();
    const answer = page.getByLabel('我的英文回答');
    const shot = async (name) => {
      await page.evaluate(() => document.fonts.ready);
      const overflow = await page.evaluate(() =>
        [
          document.documentElement,
          ...document.querySelectorAll('.student-space,.exercise-card,.coach-card'),
        ].some((e) => e.scrollWidth > e.clientWidth + 2),
      );
      assert.equal(overflow, false, name);
      if (!dir) return;
      mkdirSync(dir, { recursive: true });
      await page.screenshot({ path: join(dir, name + '.png'), fullPage: true });
    };
    const start = async (id) => {
      await click('开始学习', page.getByTestId('course-' + id));
      await click('运动');
      await page.getByLabel('停顿时，让悟空问我是否需要提示').check();
      await click('开始本章学习');
    };
    const type = async (value) => {
      await answer.fill(value);
      await page.locator('.exercise-actions button[type=submit]').tap();
    };
    const quiz = async (i) => {
      const q = bank[i];
      await page.getByText(q.promptEn, { exact: true }).waitFor();
      const opts = page.getByRole('group', { name: '教材选项' });
      if (q.type === 'fill_blank') await answer.fill(q.answerKey);
      else if (q.type === 'stress_mark') {
        for (const word of q.answerKey) await click(word, opts);
      } else {
        for (const id of Array.isArray(q.answerKey) ? q.answerKey : [q.answerKey]) {
          await opts.getByText(q.options.find((o) => o.id === id).label, { exact: true }).tap();
        }
      }
      await click('提交回答');
      if (i + 1 < bank.length) {
        await click('下一题');
        await page.getByText(q.promptEn, { exact: true }).waitFor({ state: 'hidden' });
      }
    };
    await page.goto(url);
    await click('创建学习账号');
    await page.getByLabel('学习名', { exact: true }).fill('小禾');
    await page.getByLabel('密码', { exact: true }).fill(randomBytes(20).toString('hex'));
    await click('创建并进入书架');
    await click('查看章节');
    await start('unit-1');
    for (let i = 0; i < 5; i++) await quiz(i);
    assert.doesNotMatch(await page.locator('.exercise-title').innerText(), /prepare/i);
    await type('prepare');
    await button('再次提交').waitFor();
    assert.match(await page.locator('.lesson-feedback').innerText(), /原形/);
    await page.locator('.coach-ask summary').tap();
    await page.getByLabel('向悟空提问').fill('这道题为什么用 prepared 而不能用 prepare？');
    await click('发送问题');
    await page.locator('.coach-clarification').waitFor();
    assert.match(await page.locator('.coach-clarification').innerText(), /过去式.*加 d/);
    await shot('word-explanation');
    await page.locator('.coach-ask summary').tap();
    await type('prepareed');
    await page.locator('.lesson-example').waitFor();
    await click('下一题');
    await button('跳过加练').waitFor();
    assert.match(await page.locator('.source-text').innerText(), /\(prepare\)/);
    assert.doesNotMatch(await answer.getAttribute('placeholder'), /听到/);
    const first = await page.locator('.source-text').innerText();
    await click('换一题');
    await page.getByText(first, { exact: true }).waitFor({ state: 'hidden' });
    await button('自己试试').waitFor({ timeout: 15000 });
    assert.match(await page.locator('.coach-offer').innerText(), /动词/);
    await shot('word-practice');
    await click('自己试试');
    await type('prepared');
    await page.locator('.lesson-feedback.independent').waitFor();
    await click('下一题');
    for (let i = 6; i < bank.length; i++) await quiz(i);
    await page.getByText('本次学习小结', { exact: true }).waitFor();
    assert.equal(await page.locator('.lesson-summary li').count(), 12);
    assert.match(await page.locator('.review-note').first().innerText(), /prepare 的过去式/);
    await click('返回课程目录');
    await start('unit-1');
    await quiz(0);
    await page.reload();
    await page.getByText(bank[1].promptEn, { exact: true }).waitFor();
    await page.locator('.review-card li').getByText('prepare 的过去式', { exact: true }).waitFor();
    await shot('next-class');
    for (let i = 1; i < bank.length; i++) await quiz(i);
    await page.getByText('本次学习小结', { exact: true }).waitFor();
    assert.equal(await page.locator('.lesson-summary li').count(), 11);
    assert.doesNotMatch(await page.locator('.review-note').first().innerText(), /prepare 的过去式/);
    await click('返回课程目录');
    await require('./classroomEvidence.cjs')({ page, start, quiz, type, click, button, shot });
    await start('unit-speaking-welcome');
    for (let i = 0; i < 8; i++) {
      if (i === 6) {
        const wrong = 'Neither Glass Hall nor Market Ramp is step free.';
        await type(wrong);
        await button('再次提交').waitFor();
        await type(wrong);
        await page.locator('.lesson-example').waitFor();
        await click('下一题');
        const routes = page.getByRole('table', { name: '本题练习路线' });
        await routes.waitFor();
        const open = await routes
          .locator('tbody tr')
          .evaluateAll((rows) =>
            rows.filter((row) => row.cells[4].innerText === '无').map((row) => row.cells[0].innerText),
          );
        assert.equal(open.length, 2);
        await shot('step-free-retest');
        await type(open.join(' and ') + ' are both step-free.');
        await page.locator('.lesson-feedback.independent').waitFor();
        await click('下一题');
        continue;
      }
      if (i === 7) await click('指向 Market Ramp');
      await type(samples[i]);
      await click('下一题');
    }
    await type('Glass Hall is ten meters faster.');
    await button('再次提交').waitFor();
    await type(samples[8]);
    await click('下一题');
    const table = page.getByRole('table', { name: '本题练习路线' });
    await table.waitFor();
    assert.match(await table.locator('caption').innerText(), /新数据/);
    const read = () =>
      table
        .locator('tbody tr')
        .evaluateAll((rows) =>
          rows.filter((r) => r.cells[4].innerText === '无').map((r) => parseInt(r.cells[3].innerText, 10)),
        );
    const times = await read();
    assert.equal(times.length, 2);
    const result = Math.abs(times[1] - times[0]);
    assert.notEqual(result, 10);
    await shot('transfer-route');
    await page.reload();
    await table.waitFor();
    assert.deepEqual(await read(), times);
    await answer.fill(result + ' seconds');
    for (const [width, height] of [
      [834, 1194],
      [1024, 768],
      [768, 1024],
    ]) {
      await page.setViewportSize({ width, height });
      await shot('transfer-route-' + width);
      assert.deepEqual(await read(), times);
      assert.equal(await answer.inputValue(), result + ' seconds');
    }
    await click('提交回答');
    await page.locator('.lesson-feedback.independent').waitFor();
    await click('下一题');
    const original = page.getByRole('table', { name: '校园地图路线', exact: true });
    await original.waitFor();
    assert.match(await original.innerText(), /340 m/);
    assert.match(await original.innerText(), /270 s/);
    // Exercise the actual desktop tablet preview as well as browser resizing.
    const task = await page.locator('.exercise-question h3').innerText();
    await page.goto(url + '/tablet.html');
    const tablet = page.frameLocator('iframe[title="悟空英语课堂"]');
    await click('继续 Unit 2', tablet);
    const draft = tablet.getByLabel('我的英文回答');
    await draft.fill('Glass Hall');
    for (const [control, width] of [
      ['切换竖屏', 768],
      ['切换横屏', 1024],
    ]) {
      await click(control);
      assert.equal(await tablet.locator('body').evaluate((el) => el.clientWidth), width);
      assert.equal(await tablet.locator('.exercise-question h3').innerText(), task);
      assert.equal(await draft.inputValue(), 'Glass Hall');
      assert.match(await tablet.locator('.lesson-progress strong').innerText(), /教材 10 \/ 20/);
    }
    assert.deepEqual(blocked, []);
    assert.deepEqual(errors, []);
    console.log(
      'PASS tablet taps and rotation, /tablet.html resume, word explanation and offer, independent retest, 11+1 then 11+0, new table, reload and return to the textbook',
    );
  } catch (err) {
    if (dir) await page.screenshot({ path: join(dir, 'failure.png'), fullPage: true });
    throw err;
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
