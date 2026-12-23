// Live HTTP and SSE, without a camera, microphone, model or physical robot.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');

(async () => {
  const base = process.env.LESSON_URL || 'http://127.0.0.1:8000';
  const browser = await chromium.launch({channel: 'chrome'});
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(8000);
    await page.addInitScript(() => {
      speechSynthesis.speak = line => { line.onstart(); line.onend(); };
    });
    const button = name => page.getByRole('button', {name, exact:true});
    const create = async label => {
      const response = page.waitForResponse(r => r.url().endsWith('/api/speaking/sessions'));
      await button(label).click();
      const {studentId, sessionId} = await (await response).json();
      return {studentId, sessionId};
    };
    const sensor = async (ids, type, data) => {
      const response = await page.request.post(base + '/api/events', {data: {
        ...ids, type, source: type === 'asr_final' ? 'audio' : 'video',
        t: 1, detected_t: 1.1, confidence: .95, data,
      }});
      assert.ok(response.ok());
    };
    const state = async ids => (await page.request.get(
      base + '/api/speaking/sessions/' + ids.sessionId, {params:{studentId:ids.studentId}}
    )).json();
    await page.goto(base + '/?unit=unit-speaking-welcome');
    const preview = await create('体验复盘 · 4 次回应免密钥');
    await page.getByText('轮到你了', {exact:true}).waitFor();
    const mode = page.getByLabel('主动观察');
    const changeMode = async value => {
      const saved = page.waitForResponse(r => r.url().endsWith('/input') &&
        r.request().postDataJSON().type.startsWith('quiet_'));
      await mode.selectOption(value);
      assert.ok((await saved).ok());
    };
    await changeMode('off');
    await sensor(preview, 'behavior_start', {behavior:'hand_raise'});
    const quiet = (await state(preview)).workshop;
    assert.equal(quiet.quiet, true);
    assert.equal(quiet.offer, undefined);
    await changeMode('activity');
    await sensor(preview, 'behavior_start', {behavior:'hands_up'});
    await page.getByTestId('help-offer').waitFor();
    await button('给我提示').click();
    await button('填入例句').waitFor();
    assert.equal((await state(preview)).rounds, 0);
    await button('退出情境').click();
    const quick = await create('开始练习');
    await page.getByText('已轮到你用英语回应').waitFor();
    await sensor(quick, 'map_point', {x:.83,y:.45});
    await sensor(quick, 'asr_final', {speech_id:11,speaker:'student',text:"I'd take this one."});
    const wait = await state(quick);
    assert.equal(wait.candidate,'H');
    assert.equal(wait.currentDirective.allowSpeech,false);
    await sensor(quick, 'asr_final', {speech_id:12,speaker:'student',text:'Go ahead.'});
    await page.getByLabel('展开悟空镜像面板').click();
    await page.locator('.welcome-tools blockquote').filter({hasText:'Via Glass Hall?'}).waitFor();
    console.log('PASS public map and hand events, server quiet setting, SSE delivery and yielding');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
