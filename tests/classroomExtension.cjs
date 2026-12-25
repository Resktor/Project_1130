// Run via tests/run_classroom.py --extension against the disposable test app.
const assert = require('node:assert/strict');
const { randomBytes } = require('node:crypto');
const { chromium } = require('playwright');
const origin = process.env.LESSON_URL;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);

(async () => {
  const browser = await chromium.launch({ channel: 'chrome' });
  try {
    const page = await browser.newPage({ viewport: { width: 768, height: 1024 } });
    page.setDefaultTimeout(6000);
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.route('**/*', (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== origin || /\/robot$|^\/api\/wukong\//.test(url.pathname)) {
        errors.push('unexpected request ' + url.pathname);
        return route.abort();
      }
      return route.continue();
    });
    const button = (name, root = page) => root.getByRole('button', { name, exact: true });
    const click = (name, root) => button(name, root).click();
    const target = page.getByTestId('course-demo-vocabulary');
    const start = async (chapter) => {
      await click('开始学习', chapter);
      await click('开始本章学习');
      await page.getByLabel('我的英文回答').waitFor();
    };
    const study = async (text) => {
      await page.getByLabel('我的英文回答').fill(text);
      await page.locator('.exercise-actions button[type=submit]').click();
    };
    await page.goto(origin);
    await click('创建学习账号');
    await page.getByLabel('学习名', { exact: true }).fill('拓展测试');
    await page.getByLabel('密码', { exact: true }).fill(randomBytes(18).toString('base64url'));
    await click('创建并进入书架');
    await click('查看章节');
    await target.waitFor();
    assert.equal(await page.locator('.course-book').count(), 4);
    assert.match(await target.innerText(), /词汇课/);
    assert.equal(await button('原版课堂', target).count(), 0);
    await start(target);
    await study('west');
    await button('再次提交').waitFor();
    await study('east');
    await click('下一题');
    await button('跳过加练').waitFor();
    await page.reload();
    await page.getByText('east', { exact: true }).waitFor();
    await study('west');
    await page.getByText('本次学习小结', { exact: true }).waitFor();
    assert.equal(await page.locator('.lesson-summary li').count(), 2);
    await click('返回课程目录');
    assert.match(await target.innerText(), /重点复练.*方向反义词/);
    await start(target);
    await study('north');
    await page.getByText('本次学习小结', { exact: true }).waitFor();
    assert.equal(await page.locator('.lesson-summary li').count(), 1);
    await click('返回课程目录');
    await page.getByTestId('learning-records').click();
    await target.getByText(/已掌握.*方向反义词/).waitFor();
    await start(page.getByTestId('course-unit-speaking-welcome'));
    await study('Hi! Which campus building are you trying to reach?');
    await page.locator('.lesson-feedback.independent').waitFor();
    await click('下一题');
    const field = page.getByLabel('我的英文回答');
    await field.fill('Do you need');
    await page.locator('.coach-ask summary').click();
    await page.getByLabel('向悟空提问').fill('What does step-free mean?');
    await click('发送问题');
    await page
      .locator('.coach-clarification')
      .getByText(/没有台阶/)
      .waitFor();
    assert.equal(await field.inputValue(), 'Do you need');
    await study('Do you need a step-free route?');
    await page.locator('.lesson-feedback.assisted').waitFor();
    assert.deepEqual(errors, []);
    console.log(
      'PASS registered vocabulary chapter, reload, targeted practice, mastery, oral paraphrase and assisted interruption',
    );
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
