// tests/run_classroom.py --voice uses a local WAV fixture. No provider or device calls.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { randomBytes } = require('node:crypto');
const { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } = require('node:fs');
const { dirname, join } = require('node:path');
const { setTimeout: wait } = require('node:timers/promises');
const origin = process.env.LESSON_URL;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
const tmp = dirname(process.env.CLASSROOM_EXAMPLES);
const folder = join(tmp, 'ava');
const count = () =>
  existsSync(join(tmp, 'calls')) ? readFileSync(join(tmp, 'calls'), 'utf8').trim().split('\n').length : 0;
const files = () =>
  existsSync(folder) ? readdirSync(folder).filter((name) => name.endsWith('.wav')).length : 0;
async function until(check) {
  for (let i = 0; i < 200; i++) {
    if (check()) return;
    await wait(25);
  }
  assert.ok(check(), 'voice fixture did not reach expected state');
}

(async () => {
  const browser = await chromium.launch({ channel: 'chrome' });
  try {
    const landscape = { width: 1280, height: 800 };
    const portrait = { width: 800, height: 1280 };
    const page = await browser.newPage({ viewport: landscape, hasTouch: true });
    page.setDefaultTimeout(6500);
    const errors = [],
      requests = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await page.route('**/*', (route) => {
      const req = route.request();
      const url = new URL(req.url());
      if (url.origin !== origin || /\/(robot|microphone)$|\/api\/wukong\//.test(url.pathname)) {
        errors.push(url.pathname);
        return route.abort();
      }
      if (url.pathname.endsWith('/prepare-voice')) requests.push(req.postDataJSON());
      return route.continue();
    });
    const click = (name, root = page) => root.getByRole('button', { name, exact: true }).tap();
    const shot = async (name) => {
      await page.evaluate(() => document.fonts.ready);
      const dir = process.env.CLASSROOM_SCREENSHOTS;
      assert.equal(
        await page.evaluate(() =>
          Array.from(document.querySelectorAll('.course-setup[open],.student-space,.lesson-narration')).some(
            (el) => el.scrollWidth > el.clientWidth + 2,
          ),
        ),
        false,
      );
      if (dir) {
        mkdirSync(dir, { recursive: true });
        await page.screenshot({ path: join(dir, name + '.png') });
      }
    };
    await page.goto(origin);
    await click('创建学习账号');
    await page.getByLabel('学习名', { exact: true }).fill('口语学习');
    await page.getByLabel('密码', { exact: true }).fill(randomBytes(16).toString('hex'));
    await click('创建并进入书架');
    await click('查看章节');
    const start = (unit) => click('开始学习', page.getByTestId('course-' + unit));
    const opt = page.getByLabel(/同意让 Ava 在线提前合成/);
    for (const unit of ['unit-1', 'unit-3']) {
      await start(unit);
      await page.getByRole('dialog').waitFor();
      assert.equal(await opt.count(), 0);
      await click('关闭设置');
    }
    await start('unit-speaking-welcome');
    assert.equal(await opt.isChecked(), false);
    await opt.check();
    const quiet = page.getByLabel(/安静学习，关闭/);
    await quiet.check();
    assert.ok(await opt.isDisabled());
    assert.equal(await opt.isChecked(), false);
    await quiet.uncheck();
    await opt.check();
    await click('关闭设置');
    await start('unit-speaking-welcome');
    assert.equal(await opt.isChecked(), false);
    await opt.check();
    await shot('voice-setup');
    await page.setViewportSize(portrait);
    await shot('voice-setup-portrait');
    assert.ok(await opt.isChecked(), 'turning the tablet keeps the selected voice preference');
    await page.setViewportSize(landscape);
    assert.equal(count(), 0);
    assert.equal(requests.length, 0);
    writeFileSync(join(tmp, 'hold'), '');
    await click('开始本章学习');
    const answer = page.getByLabel('我的英文回答');
    await answer.waitFor();
    await until(() => count() === 1);
    await shot('voice-pending');
    assert.equal(files(), 0);
    await answer.fill('Where would you like to go?');
    await click('提交回答');
    await page.locator('.lesson-feedback.independent').waitFor();
    assert.equal(files(), 0, 'lesson should not wait for speech');
    rmSync(join(tmp, 'hold'));
    await page.getByText('已备好 4 句教材语音').waitFor();
    assert.equal(count(), 5);
    assert.equal(files(), 5);
    await click('下一题');
    await answer.waitFor();
    await shot('voice-ready');
    await page.setViewportSize(portrait);
    await page.locator('.lesson-narration').scrollIntoViewIfNeeded();
    await shot('voice-portrait');
    await page.setViewportSize(landscape);
    await click('给我提示');
    await page.locator('.lesson-feedback.hint').waitFor();
    assert.equal(requests.length, 2);
    writeFileSync(join(tmp, 'offline'), '');
    await answer.fill('Can you use the stairs with your suitcase?');
    await click('提交回答');
    await page.getByText(/部分语音暂未备好/).waitFor();
    await shot('voice-retry');
    rmSync(join(tmp, 'offline'));
    await click('重试合成');
    await page.getByText('已备好 4 句教材语音').waitFor();
    assert.equal(count(), 7);
    assert.equal(files(), 6);
    await click('停止提前合成');
    await page.locator('.lesson-narration').waitFor({ state: 'detached' });
    await click('下一题');
    // Viewing a cue inserts an optional transfer exercise before task three.
    await click('跳过加练');
    await click('下一题');
    await answer.fill('Do you prefer a shorter walk or a faster route?');
    await click('提交回答');
    await page.locator('.lesson-feedback.independent').waitFor();
    assert.equal(requests.length, 4);
    const samples = JSON.parse(readFileSync(process.env.CLASSROOM_EXAMPLES, 'utf8')).speaking;
    for (const text of samples.slice(3, 6)) {
      await click('下一题');
      await answer.fill(text);
      await click('提交回答');
      await page.locator('.lesson-feedback.independent').waitFor();
    }
    assert.equal(requests.length, 4, 'disabled while advancing');
    await page.locator('.robot-controls summary').click();
    writeFileSync(join(tmp, 'hold'), '');
    await opt.check();
    await until(() => count() === 8);
    const aborted = page.waitForEvent('requestfailed', (r) => r.url().endsWith('/prepare-voice'));
    await click('停止提前合成');
    await aborted;
    rmSync(join(tmp, 'hold'));
    await until(() => files() === 7);
    await wait(200);
    assert.equal(count(), 8, 'stop must prevent the next three calls');
    await opt.check();
    await page.getByText('已备好 4 句教材语音').waitFor();
    assert.equal(count(), 11);
    await click('开启安静模式');
    await page.getByRole('button', { name: '关闭安静模式' }).waitFor();
    assert.equal(await page.locator('.lesson-narration').count(), 0);
    await click('关闭安静模式');
    await page.reload();
    await page.locator('.robot-controls summary').waitFor();
    assert.equal(await opt.isChecked(), false);
    assert.equal(requests.length, 6);
    for (const data of requests) {
      assert.deepEqual(Object.keys(data).sort(), ['online_voice', 'version']);
      assert.equal(data.online_voice, true);
    }
    assert.deepEqual(errors, []);
    console.log(
      'PASS opt-in after selection, nonblocking first answer, rolling dialogue, offline retry, stop and quiet mode',
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
