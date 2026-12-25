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
    // No audio samples are produced. A fake stream and text-only recognizer
    // let us check the opt-in, cancellation and manual correction boundary.
    await page.addInitScript(() => {
      const request = window.fetch;
      window.micEvents = [];
      window.AudioContext = class {
        async resume() {}
        async close() {}
        createMediaStreamDestination() {
          const track = {
            readyState: 'live',
            stop() {
              this.readyState = 'ended';
            },
          };
          return { stream: { getTracks: () => [track], getAudioTracks: () => [track] } };
        }
      };
      window.SpeechRecognition = class {
        start(track) {
          this.track = track;
          window.testVoice = this;
          this.onstart();
        }
        abort() {
          this.onend();
        }
        respond(transcript, confidence) {
          this.onresult({ results: [{ isFinal: true, 0: { transcript, confidence } }] });
        }
      };
      window.fetch = async (url, opts) => {
        if (typeof url !== 'string' || !url.endsWith('/microphone')) return request(url, opts);
        window.micEvents.push(JSON.parse(opts.body));
        const body = new ReadableStream({
          start(controller) {
            window.disconnectMic = () => controller.close();
            opts.signal.addEventListener('abort', () => {
              try {
                controller.close();
              } catch {}
            });
          },
        });
        return new Response(body, { headers: { 'X-Audio-Format': 'pcm16le-16000-mono' } });
      };
    });
    page.on('pageerror', (e) => errors.push(e.message));
    await page.route('**/*', (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== origin || /\/(?:robot|microphone)$|^\/api\/wukong\//.test(url.pathname)) {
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
    const field = page.getByLabel('我的英文回答');
    await click('用悟空语音作答');
    assert.equal(await page.evaluate(() => window.micEvents.length), 0);
    const capture = async () => {
      await click('同意并收音一次');
      await page.getByText('悟空正在听，请用英语回答。').waitFor();
    };
    await capture();
    await page.evaluate(() => window.disconnectMic());
    await page.getByText(/悟空收音已中断/).waitFor();
    assert.equal(await page.evaluate(() => window.testVoice.track.readyState), 'ended');
    await capture();
    await page.evaluate(() => window.dispatchEvent(new Event('blur')));
    await page.getByRole('dialog').waitFor({ state: 'hidden' });
    assert.equal(await page.evaluate(() => window.testVoice.track.readyState), 'ended');
    await page.evaluate(() => window.testVoice.respond('late result', 0.9));
    assert.equal(await field.inputValue(), '');
    await click('用悟空语音作答');
    await capture();
    await page.evaluate(() => window.testVoice.respond('When are you arriving?', 0.42));
    await page.getByText(/识别不确定/).waitFor();
    assert.equal(await field.inputValue(), '');
    assert.equal(await page.locator('.lesson-feedback').count(), 0);
    const preview = page.getByLabel('核对识别结果');
    await preview.clear();
    assert.equal(await button('填入回答').isDisabled(), true);
    await preview.fill('Hi! Which campus building are you trying to reach?');
    await click('填入回答');
    assert.match(await field.inputValue(), /campus building/);
    assert.equal(await page.locator('.lesson-feedback').count(), 0);
    assert.equal(
      await page.evaluate(
        () => new Set(window.micEvents.filter((e) => e.consent).map((e) => e.event_id)).size,
      ),
      3,
    );
    await click('提交回答');
    await page.locator('.lesson-feedback.independent').waitFor();
    await click('下一题');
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
