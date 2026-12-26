// Run only with tests/run_classroom.py --listen. The server produces silent PCM.
// The simulated recognizer below consumes the remote track, never a physical device.
const assert = require('node:assert/strict');
const { randomBytes } = require('node:crypto');
const { readFileSync, mkdirSync } = require('node:fs');
const { join } = require('node:path');
const { chromium } = require('playwright');
const origin = process.env.LESSON_URL;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
const samples = JSON.parse(readFileSync(process.env.CLASSROOM_EXAMPLES, 'utf8')).speaking;
const dir = process.env.CLASSROOM_SCREENSHOTS;

(async () => {
  const browser = await chromium.launch({ channel: 'chrome' });
  const page = await browser.newPage({ viewport: { width: 1024, height: 768 }, hasTouch: true });
  const errors = [],
    captures = [],
    answers = [];
  let failMic = false;
  const button = (name, root = page) => root.getByRole('button', { name, exact: true });
  const click = (name, root) => button(name, root).tap();
  const field = page.getByLabel('我的英文回答');
  const hearing = page.getByText('悟空正在听，请用英语回答。', { exact: true });
  async function shot(name) {
    await page.evaluate(() => document.fonts.ready);
    assert.ok(
      await page.evaluate(() =>
        [
          document.documentElement,
          ...document.querySelectorAll('.student-space,.exercise-card,.lesson-listening'),
        ].every((el) => el.scrollWidth <= el.clientWidth + 2),
      ),
    );
    if (!dir) return;
    mkdirSync(dir, { recursive: true });
    await page.screenshot({ path: join(dir, name + '.png'), animations: 'disabled' });
  }
  async function say(parts, final = true) {
    await page.evaluate(({ parts, final }) => window.voiceTest.send(parts, final), { parts, final });
  }
  async function correct(n) {
    await hearing.waitFor();
    const mic = captures.at(-1);
    const previous = answers.length;
    await say([[samples[n], 0.98]]);
    await page.locator('.lesson-feedback.independent').waitFor();
    assert.equal(answers.length, previous + 1);
    const answer = answers.at(-1);
    assert.equal(answer.version, mic.version);
    assert.equal(answer.event_id, mic.event_id);
    assert.equal(answer.recognition.task, mic.task);
    assert.equal(answer.pointing, mic.pointing);
    assert.ok(await page.evaluate(() => window.voiceTest.track.readyState === 'ended'));
    await click('下一题');
  }
  try {
    page.setDefaultTimeout(7500);
    page.on('pageerror', (e) => errors.push(e.message));
    await page.addInitScript(() => {
      window.SpeechRecognition = class {
        start(track) {
          if (track?.kind !== 'audio' || track?.readyState !== 'live')
            throw Error('remote audio track required');
          this.track = track;
          window.voiceTest = this;
          this.onstart();
        }
        abort() {
          this.onend();
        }
        send(parts, final) {
          this.onresult({
            results: parts.map(([transcript, confidence]) => ({
              isFinal: final,
              0: { transcript, confidence },
            })),
          });
        }
      };
      navigator.mediaDevices.getUserMedia = () => {
        throw Error('unexpected tablet microphone');
      };
    });
    // Do not proxy the stream through Playwright: a route handler buffers
    // responses. Only intercept unrelated endpoints and the answer requests.
    page.on('request', (r) => {
      const u = new URL(r.url());
      if (u.origin !== origin) errors.push('non-local request');
      if (u.pathname.endsWith('/microphone')) captures.push(r.postDataJSON());
      if (u.pathname.endsWith('/turns') && r.postDataJSON().action === 'answer')
        answers.push(r.postDataJSON());
    });
    await page.route(/\/(robot|prepare-voice)$|\/api\/wukong\//, (r) => {
      errors.push('unexpected device or synthesis');
      return r.abort();
    });
    await page.route('**/microphone', (r) => {
      if (failMic === 'offline') return r.fulfill({ status: 503, body: '' });
      if (failMic === 'empty')
        return r.fulfill({ status: 200, headers: { 'X-Audio-Format': 'pcm16le-16000-mono' }, body: '' });
      return r.continue();
    });
    await page.goto(origin);
    await click('创建学习账号');
    await page.getByLabel('学习名', { exact: true }).fill('口语练习');
    await page.getByLabel('密码', { exact: true }).fill(randomBytes(16).toString('hex'));
    await click('创建并进入书架');
    await click('查看章节');
    const start = (id) => click('开始学习', page.getByTestId('course-' + id));
    const consent = page.getByLabel(/同意本课由悟空自动收音/);
    for (const id of ['unit-1', 'unit-3']) {
      await start(id);
      assert.equal(await consent.count(), 0);
      await click('关闭设置');
    }
    await start('unit-speaking-welcome');
    assert.equal(await consent.isChecked(), false);
    await consent.check();
    const quiet = page.getByLabel(/安静学习，关闭/);
    await quiet.check();
    assert.ok(await consent.isDisabled());
    assert.ok(!(await consent.isChecked()));
    await quiet.uncheck();
    await consent.check();
    await click('关闭设置');
    await start('unit-speaking-welcome');
    assert.ok(!(await consent.isChecked()));
    await consent.check();
    assert.ok(!(await page.getByLabel(/同意让 Ava 在线提前合成/).isChecked()));
    await shot('listen-setup');
    assert.equal(captures.length, 0);
    await click('开始本章学习');
    await hearing.waitFor();
    assert.equal(captures.length, 1);
    assert.ok(captures[0].auto_submit && captures[0].consent);
    assert.equal(await button('提交回答').count(), 0);
    await shot('listen-ready');
    await say([['Where', 0.99]], false);
    assert.equal(answers.length, 0);
    await say([
      ['Where would', 0.99],
      ['you like to go?', 0.9],
    ]);
    await page.locator('.lesson-feedback.independent').waitFor();
    assert.equal(answers[0].recognition.confidence, 0.9);
    assert.equal(answers[0].event_id, captures[0].event_id);
    await say([['late', 0.99]]);
    await shot('listen-graded');
    assert.equal(answers.length, 1);
    await click('下一题');
    await hearing.waitFor();
    await page.evaluate(() => window.voiceTest.onerror({ error: 'no-speech' }));
    await page.getByText('没听清，请再说一次或打字回答。').waitFor();
    assert.ok(await button('确认提交').isDisabled());
    await page.locator('.coach-ask summary').tap();
    await page.getByLabel('向悟空提问').fill('seconds 是什么意思？');
    await click('发送问题');
    await page.locator('.coach-clarification').waitFor();
    await page.locator('.coach-ask summary').tap();
    await page.waitForTimeout(1900);
    assert.equal(captures.length, 2);
    assert.equal(answers.length, 1);
    await click('再说一次');
    await hearing.waitFor();
    await say([
      ['Can you use', 0.98],
      ['the stairs?', 0.54],
    ]);
    await button('确认提交').waitFor();
    assert.equal(answers.length, 1);
    assert.equal(await field.inputValue(), 'Can you use the stairs?');
    assert.ok(await button('确认提交').isEnabled());
    assert.equal(captures.length, 3);
    await field.fill('editing');
    await field.fill('');
    await field.blur();
    await page.waitForTimeout(1900);
    assert.equal(captures.length, 3);
    await shot('listen-review');
    await click('再说一次');
    await hearing.waitFor();
    await say([['Unsure']]);
    await button('确认提交').waitFor();
    assert.equal(answers.length, 1);
    await field.fill(samples[1]);
    await click('确认提交');
    await page.locator('.lesson-feedback.independent').waitFor();
    assert.equal(answers.at(-1).recognition, undefined);
    await click('下一题');
    for (let i = 2; i < 7; i++) await correct(i);
    await page.getByText(/请先点选路线/).waitFor();
    const beforeMap = captures.length;
    await page.waitForTimeout(500);
    assert.equal(captures.length, beforeMap);
    await click('指向 Glass Hall');
    await hearing.waitFor();
    await page.evaluate(() => (window.oldMic = window.voiceTest));
    await click('指向 Market Ramp');
    await page.evaluate(() => window.oldMic.send([['discard old route', 0.99]], true));
    assert.equal(await page.evaluate(() => window.oldMic.track.readyState), 'ended');
    await hearing.waitFor();
    assert.equal(answers.length, 7);
    assert.equal(captures.at(-1).pointing, 'R');
    await shot('listen-map');
    await page.setViewportSize({ width: 768, height: 1024 });
    await shot('listen-map-portrait');
    assert.equal(captures.length, beforeMap + 2);
    await correct(7);
    await hearing.waitFor();
    await page.evaluate(() => window.dispatchEvent(new Event('blur')));
    await button('悟空收音设置').waitFor();
    await say([['stale', 0.99]]);
    const beforeFocus = captures.length;
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await page.waitForTimeout(500);
    assert.equal(captures.length, beforeFocus);
    assert.equal(answers.length, 8);
    assert.equal(await field.inputValue(), '');
    assert.equal(await page.evaluate(() => window.voiceTest.track.readyState), 'ended');
    async function optIn() {
      await click('悟空收音设置');
      await click('同意本课自动收音和提交');
    }
    await optIn();
    await hearing.waitFor();
    await click('改用文字');
    const beforeTyping = captures.length;
    await field.waitFor();
    await page.locator('.exercise-title').tap();
    await page.waitForTimeout(500);
    assert.equal(captures.length, beforeTyping);
    await click('改用口语');
    await hearing.waitFor();
    await click('改用文字');
    await field.fill('Keep my draft');
    await say([['stale', 0.99]]);
    assert.equal(await field.inputValue(), 'Keep my draft');
    await click('关闭自动收音');
    await field.fill('');
    await optIn();
    await hearing.waitFor();
    await click('开启安静模式');
    await button('关闭安静模式').waitFor();
    assert.equal(await page.evaluate(() => window.voiceTest.track.readyState), 'ended');
    await click('关闭安静模式');
    await button('悟空收音设置').waitFor();
    await optIn();
    await hearing.waitFor();
    await click('暂停');
    await click('继续学习');
    await button('悟空收音设置').waitFor();
    failMic = 'offline';
    await optIn();
    await page.getByText(/未能使用悟空麦克风/).waitFor();
    failMic = 'empty';
    await optIn();
    await page.getByText(/悟空收音已中断/).waitFor();
    const failed = captures.length;
    await page.waitForTimeout(550);
    assert.equal(captures.length, failed);
    assert.equal(answers.length, 8);
    failMic = false;
    await optIn();
    await hearing.waitFor();
    await page.reload();
    await button('悟空收音设置').waitFor();
    await page.waitForTimeout(450);
    assert.equal(captures.length, failed + 1);
    assert.equal(answers.length, 8);
    await optIn();
    await hearing.waitFor();
    await say([['Glass Hall is ten meters faster.', 0.99]]);
    await page.locator('.lesson-feedback.hint').waitFor();
    await hearing.waitFor();
    assert.equal(answers.length, 9);
    assert.equal(captures.at(-1).task, answers.at(-1).recognition.task);
    assert.notEqual(captures.at(-1).event_id, answers.at(-1).event_id);
    await say([[samples[8], 0.97]]);
    await page.locator('.lesson-feedback.revised').waitFor();
    await page.setViewportSize({ width: 1024, height: 768 });
    await click('下一题');
    await hearing.waitFor();
    const beforeClarification = captures.at(-1);
    await say([['Twenty seconds?', 0.99]]);
    await page.getByText(/请确认差值和英文单位，再回答一次/).waitFor();
    await hearing.waitFor();
    assert.equal(captures.at(-1).task, beforeClarification.task);
    assert.notEqual(captures.at(-1).event_id, beforeClarification.event_id);
    assert.equal(await field.count(), 0);
    assert.ok((await page.locator('.heard-answer').innerText()).includes('Twenty seconds?'));
    await page.getByText('请再确认', { exact: true }).waitFor();
    for (const control of [button('改用文字'), button('关闭自动收音')]) {
      const rect = await control.boundingBox();
      assert.ok(rect && rect.y >= 0 && rect.y + rect.height <= page.viewportSize().height);
    }
    await shot('listen-clarify');
    const count = captures.length;
    await say([['Unsure', 0.49]]);
    await button('确认提交').waitFor();
    await click('给我提示');
    await page.getByText('悟空提示', { exact: true }).waitFor();
    assert.equal(await field.inputValue(), 'Unsure');
    await field.fill('');
    await field.blur();
    await page.waitForTimeout(1900);
    assert.equal(captures.length, count);
    assert.equal(answers.length, 11);
    await click('再说一次');
    await hearing.waitFor();
    assert.equal(captures.length, count + 1);
    await click('给我提示');
    await page.getByText('悟空提示', { exact: true }).waitFor();
    await hearing.waitFor();
    assert.equal(await page.locator('.heard-answer').count(), 0);
    assert.equal(await page.getByRole('alert').count(), 0);
    await page.locator('.coach-ask summary').tap();
    await page.getByText('收音已暂停，收起面板后继续。').waitFor();
    assert.equal(await page.evaluate(() => window.voiceTest.track.readyState), 'ended');
    await say([['late answer during question', 0.99]]);
    await page.locator('.coach-ask summary').tap();
    await hearing.waitFor();
    assert.equal(answers.length, 11);
    const submitted = 'Twenty seconds';
    await page.route('**/turns', (r) => r.abort(), { times: 1 });
    await say([[submitted, 0.95]]);
    await page.getByRole('alert').waitFor();
    assert.equal(await field.inputValue(), submitted);
    await button('悟空收音设置').waitFor();
    const attempts = answers.length;
    await say([['late duplicate', 0.98]]);
    await page.waitForTimeout(500);
    assert.equal(answers.length, attempts);
    assert.equal(await field.inputValue(), submitted);
    assert.equal(new Set(captures.map((r) => r.event_id)).size, captures.length);
    assert.deepEqual(errors, []);
    console.log(
      'PASS per-lesson consent, 9 graded items, automatic high confidence, silence, review, clarification, retry and correction, offline draft, no late answers, no microphone after blur / pause / quiet / reload / failure',
    );
  } catch (error) {
    if (dir) await page.screenshot({ path: join(dir, 'listen-failure.png'), fullPage: true });
    throw error;
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
