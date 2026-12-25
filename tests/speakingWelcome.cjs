// Run against an isolated DB with no model configured. Requires Playwright and Chrome.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');

const output = process.env.WELCOME_SCREENSHOTS;
const url = (process.env.LESSON_URL || 'http://127.0.0.1:5173') + '/';
const unit = 'unit-speaking-welcome';

async function run(browser) {
  if (output) fs.mkdirSync(output, { recursive: true });
  const p = await browser.newPage({ viewport: { width: 1280, height: 860 } });
  const errors = [];
  const sessions = [];
  p.on('pageerror', (e) => errors.push(e.message));
  p.on('response', async (response) => {
    if (response.url().includes('/api/speaking/sessions') && response.request().method() === 'POST') {
      if (!response.ok()) errors.push([response.status(), response.url()]);
      else sessions.push(await response.json());
    }
  });

  const button = (name) => p.getByRole('button', { name, exact: true });
  const click = async (name) => button(name).click();
  const shot = async (name) => {
    if (output) await p.screenshot({ path: path.join(output, name + '.png') });
  };
  const open = () => click('展开悟空镜像面板');
  const close = () => click('收起');
  const ack = async () => {
    for (const name of ['发送指令', '开始执行', '执行完成']) await click(name);
  };
  const line = async (text) => {
    await p.getByLabel('模拟英文转写').fill(text);
    await click('发送转写');
  };

  // 1. Verify unified global model config button in topbar across all 3 units (no duplicates in Unit 3 or Unit 1)
  await p.goto(url+'?unit=unit-3');
  await button('连接悟空').waitFor();
  await p.getByTestId('global-model-config-btn').waitFor();
  assert.equal(await p.getByRole('button', { name: '模型配置' }).count(), 1);
  await p.getByTestId('global-model-config-btn').click();
  await p.getByText('全局模型配置').waitFor();
  await p.getByText('本标签页启用大模型').waitFor();
  await p.getByText('允许悟空在停顿时短暂取景').waitFor();
  await p.getByText('让大模型直接看悟空画面').waitFor();
  await p.getByText('朗读个性化反馈').waitFor();
  await p.getByLabel('关闭配置').click();

  await p.getByTestId('switch-unit-' + unit).click();
  await p.getByTestId('global-model-config-btn').waitFor();
  await p.getByTestId('global-model-config-btn').click();
  await p.getByText('全局模型配置').waitFor();
  await p.getByText('允许悟空在停顿时短暂取景').waitFor();
  await p.getByLabel('关闭配置').click();

  // Entry workbench: merged university English task card, zero cartoon illustrations, no spoiler leak
  await p.getByTestId('speaking-entry-card').waitFor();
  await button('开始练习').waitFor();
  await p.reload();
  await p.getByTestId('speaking-entry-card').waitFor();
  assert.equal(sessions.length, 0);
  const entryText = await p.locator('main.welcome').innerText();
  assert.match(entryText, /Giving Directions on Campus/);
  assert.match(entryText, /Where is the student going\?/);
  assert.doesNotMatch(entryText, /Student Center|避开台阶|Market Ramp/);
  assert.equal(await p.locator('.welcome-map').count(), 0);
  await shot('01-entry');

  // 2. Test local trial mode real audio auto-advance + robustness against:
  //    (a) clicking already-active local mode button, (b) switching robot -> local mid-playback,
  //    (c) concurrent /api/events gaze_change during playback (must NOT 409 or hang!)
  await click('开始练习');
  await p.getByTestId('speaking-listening-card').waitFor();
  assert.doesNotMatch(await p.locator('main.welcome').innerText(), /Student Center|避开台阶|Market Ramp/);
  await shot('02-listening');

  // Click already-active local mode button, inject gaze_change via /api/events, then toggle robot -> local
  await button('本地试课 · 电脑播音').click();
  const activeSes = sessions.at(-1);
  assert.ok(
    (
      await p.request.post(url + 'api/events', {
        data: {
          studentId: activeSes.studentId,
          sessionId: activeSes.sessionId,
          type: 'gaze_change',
          source: 'video',
          t: 1,
          detected_t: 1.1,
          confidence: 0.9,
          data: { to: 'pad' },
        },
      })
    ).ok(),
  );
  await button('真机模式 · 悟空播音').click();
  await button('本地试课 · 电脑播音').click();

  // Wait for local English audio/TTS playback to auto-complete both opening lines and reveal the map!
  await p.getByTestId('speaking-map-stage').waitFor({ timeout: 35000 });
  await p.getByText('希望少走', { exact: true }).waitFor();
  await shot('03-map');
  console.log('LOCAL AUDIO AUTO-ADVANCE + MODE SWITCH + CONCURRENT GAZE EVENT: OK');

  // 3. Test hardware fault-recovery in manual receipt mode (failed -> retry -> ack x2)
  await open();
  await p.getByLabel(/手动回执模式/).check();
  await click('按配置重开');
  await p.getByTestId('speaking-listening-card').waitFor();
  await click('失败');
  await button('重试指令').waitFor();
  assert.equal(await p.locator('.welcome-map').count(), 0);
  await click('重试指令');
  await ack();
  await ack();
  await close();
  await p.getByTestId('speaking-map-stage').waitFor();
  await p.getByText('希望少走', { exact: true }).waitFor();

  // 4. Test external perception event (POST /api/events) -> Sure. (exact MP3 clip)
  const session = sessions.at(-1);
  const event = {
    studentId: session.studentId,
    sessionId: session.sessionId,
    type: 'asr_final',
    source: 'audio',
    t: 1,
    detected_t: 1.1,
    confidence: 0.96,
    data: { speech_id: 100, text: 'Let me show you the way.' },
  };
  const notify = p.waitForResponse((r) => r.url().includes('/sessions/' + session.sessionId + '?'));
  assert.ok((await p.request.post(url + 'api/events', { data: event })).ok());
  await notify;
  await open();
  await p.locator('blockquote').filter({ hasText: 'Sure.' }).waitFor();
  await ack();

  // 5. Test listening-comprehension repair requests (repeat, slow-down, part repeat, explain term)
  for (const [utterance, expectPattern] of [
    ['Could you say that again?', /avoid stairs|less walking|Student Center/i],
    ['Could you speak more slowly?', /0\.78x/],
    ['Where did you say you wanted to go?', /Student Center/],
    ['What do you mean by step-free?', /no stairs/i],
  ]) {
    await line(utterance);
    if (utterance === 'Could you speak more slowly?') {
      await p.locator('.welcome-tools b').filter({ hasText: expectPattern }).waitFor();
    } else {
      await p.locator('blockquote').filter({ hasText: expectPattern }).waitFor();
    }
    assert.equal(await p.locator('.welcome-hint').count(), 0, 'Must not show irrelevant chunk hint on listening request');
    await ack();
  }
  console.log('LISTENING REPAIR REQUESTS: OK (repeat / 0.78x slow / destination / step-free)');
  await close();

  // 6. Responsive map layout check across desktop, tablet, mobile
  for (const [width, height] of [
    [1440, 900],
    [1024, 768],
    [768, 1024],
    [390, 844],
  ]) {
    await p.setViewportSize({ width, height });
    const rect = await p.locator('.welcome-map-frame').boundingBox();
    assert.ok(rect && rect.x >= 0 && rect.x + rect.width <= width + 2, JSON.stringify(rect));
  }
  await p.setViewportSize({ width: 1280, height: 860 });

  // 7. Pointing & reference clarification branches
  await open();
  for (const [branch, name] of [
    ['中线', 'Market Ramp'],
    ['右线', 'Glass Hall'],
    ['不确定', 'Which route'],
  ]) {
    if (branch !== '中线') {
      await click('按配置重开');
      await ack();
      await ack();
    }
    await click(branch === '不确定' ? branch : '指' + branch);
    await line("I'd take this one.");
    await p.getByText(/举手申请话轮/).first().waitFor();
    await p.getByTestId('speaking-reaction').filter({hasText:'思考 · 抬手邀请'}).waitFor();
    await click('让轮');
    await p.getByTestId('speaking-reaction').filter({hasText:'侧头倾听'}).waitFor();
    await p.locator('blockquote').filter({ hasText: name }).waitFor();
    console.log('POINTING BRANCH:', branch, '->', await p.locator('blockquote').innerText());
  }

  // 8. Pause vs help scaffold + full explanation + retell & correction -> Learning Feedback stage
  await click('按配置重开');
  await ack();
  await ack();
  await click('停顿');
  assert.equal(await p.locator('.welcome-hint').count(), 0);
  await click('求助');
  await p.locator('.welcome-hint').waitFor();
  await p.getByText('注入测试表达').click();
  await click('完整说明');
  await p.getByText(/选择与逐段回述/).first().waitFor();
  assert.equal(await p.locator('.welcome-hint').count(), 0);
  for (let i = 0; i < 4; i++) await ack();
  await line('No, you missed Central Plaza.');
  await ack();
  await line('Go via Central Plaza.');
  for (let i = 0; i < 4; i++) await ack();
  await line("That's right.");
  await ack();
  await close();
  await p.getByTestId('speaking-feedback-stage').waitFor();
  await button('再来一轮').waitFor();
  await shot('04-feedback');

  // Teacher view verification on completed session
  await click('教师讲解');
  const teacherText = await p.locator('.welcome-teacher').innerText();
  assert.match(teacherText, /Market Ramp|本轮证据/);
  await p.getByLabel('关闭讲解').click();

  await click('返回入口');
  await p.getByTestId('speaking-entry-card').waitFor();

  // 9. Fresh learner: automated Scenario A (assisted) & Scenario B (independent) via manual-receipt demo queue
  const demo = await browser.newPage({ viewport: { width: 1280, height: 860 } });
  demo.on('pageerror', (e) => errors.push(e.message));
  await demo.goto(url + '?unit=' + unit);
  const mirror = demo.getByTestId('wukong-mirror-drawer-toggle');
  await mirror.click();
  await demo.getByLabel(/手动回执模式/).check();
  await demo.getByTestId('wukong-mirror-drawer-close').click();

  for (const [i, example] of ['求助完成', '独立完成'].entries()) {
    await mirror.click();
    await demo.getByRole('button', { name: '演示 · ' + example }).click();
    await demo.getByTestId('wukong-mirror-drawer-close').click();
    await demo.locator('.welcome-stop').waitFor();
    if (!i) {
      await demo.locator('.welcome-hint').waitFor({ timeout: 60000 });
      await demo.getByText(/新生选择，待确认/).waitFor({ timeout: 60000 });
    }
    await demo.getByRole('button', { name: '再来一轮' }).waitFor({ timeout: 65000 });
    const result = await demo.locator('.welcome-result').innerText();
    assert.match(result, i ? /Glass Hall/ : /Market Ramp/);
    await demo.getByText('教师讲解', { exact: true }).click();
    const review = await demo.locator('.welcome-teacher').innerText();
    assert.match(review, /[6-8] 轮往返/);
    assert.match(review, i ? /时间与距离比较 · 独立/ : /时间与距离比较 · 受助/);
    if (i) assert.match(review, /上次比较受助/);
    console.log('SCENARIO', i ? 'B' : 'A', 'OK:', result.replace(/\n/g, ' -> '), review.match(/\d+ 轮往返/)[0]);
    await demo.getByLabel('关闭讲解').click();
  }
  await demo.close();

  // 10. Official robot mode check (switchable cleanly) & regression check on Unit 1 and Unit 3
  await button('真机模式 · 悟空播音').click();
  assert.equal(await button('真机模式 · 悟空播音').getAttribute('aria-pressed'), 'true');
  await button('本地试课 · 电脑播音').click();

  await p.getByTestId('switch-unit-unit-1').click();
  await p.getByTestId('global-model-config-btn').waitFor();
  await click('教材目录');
  await p.getByTestId('catalog-chunk-chk-3').waitFor();
  await p.getByTestId('switch-unit-unit-3').click();
  await button('连接悟空').waitFor();

  assert.deepEqual(errors, []);
  console.log('PASS · textbook UI, local audio playback, listening repair, architectural map, scenarios A/B, and Unit 1/3 regression');
}

(async () => {
  const browser = await chromium.launch({
    channel: 'chrome',
    headless: process.env.WELCOME_HEADED === '1' ? false : true,
  });
  try {
    await run(browser);
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
