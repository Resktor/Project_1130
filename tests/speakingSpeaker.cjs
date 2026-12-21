// Opt-in test for one paired Wukong. Sends English speech and faces, no capture or joint motion.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const full = "From the Main Gate, go straight to Central Plaza. Library Terrace has stairs. Market Ramp and Glass Hall are step-free. Glass Hall is ten seconds faster but forty meters longer than Market Ramp. I'd take Market Ramp.";
const url = 'http://127.0.0.1:5173/tablet.html?unit=unit-speaking-welcome&output=robot';
async function lesson(browser, scenario) {
  const p = await browser.newPage({viewport:{width:1440,height:950}});
  p.setDefaultTimeout(45000);
  await p.addInitScript(() => {
    window.localSpeech = 0;
    speechSynthesis.speak = HTMLMediaElement.prototype.play = () => { window.localSpeech++; throw Error('unexpected local audio'); };
  });
  const frame = p.frameLocator('iframe');
  const button = name => frame.getByRole('button', {name, exact:true});
  const click = name => button(name).click();
  const log = [];
  const seen = new Set();
  async function perform(action, count = 1) {
    const done = p.waitForResponse(r => r.url().endsWith('/robot') && r.request().method()==='POST');
    await action();
    let response = await done;
    let state;
    for (let i = 0; i < count; i++) {
      if (i) response = await p.waitForResponse(r => r.url().endsWith('/robot'));
      assert.equal(response.status(), 200);
      const id = response.request().postDataJSON().directiveId;
      state = await response.json();
      const d = state.trace.find(x => x.directiveId === id);
      assert.ok(d && !seen.has(id));
      seen.add(id);
      assert.equal(d.device.directiveId, id);
      log.push({intent:d.intent, line:d.utteranceEn, rate:d.speechRate, status:d.status, ...d.device});
      fs.writeFileSync('output/speaker-' + scenario + '.json', JSON.stringify(log,null,2));
      console.log(scenario, d.intent, d.utteranceEn, d.speechRate, d.device.voice, d.device.face, d.device.error || '');
      if (d.allowSpeech) { assert.ok(d.speechRate <= 0.90); assert.equal(d.device.voiceSource,'Ava-online'); assert.ok(d.device.preparedOnline || d.device.synthesisMs > 0); }
      assert.equal(d.status, 'completed');
      assert.equal(d.device.motion,'disabled');
      assert.equal(d.device.face,'completed');
      assert.equal(d.device.voice,d.allowSpeech ? 'completed' : 'silent');
    }
    assert.equal(state.floorOwner, state.completed ? 'none' : 'student');
    return state;
  }
  const say = (text, count) => perform(async () => {
    await frame.getByLabel('志愿者英文回答').fill(text);
    await click('发送回答');
  },count);
  await p.goto(url);
  await click("快速练习");
  assert.equal(await button('真机模式 · 悟空播音').getAttribute('aria-pressed'),'true');
  await click('展开悟空镜像面板');
  await frame.getByLabel('任务配置').selectOption(scenario);
  await perform(() => frame.locator('.welcome-tools').getByRole('button',{name:'开始练习'}).click(),2);
  await frame.getByTestId('speaking-map-stage').waitFor();
  await click('收起');
  await p.screenshot({path:'output/playwright/tablet-'+scenario+'.png'});
  if (scenario === 'A') {
    await say('Let me show you the way.');
    await say('Could you say that again?');
    await say('Could you speak more slowly?');
    assert.equal(log.at(-1).rate,0.78);
    assert.ok(log.at(-1).audioMs > log.at(-2).audioMs * 1.12);
    await say('What do you mean by step-free?');
    assert.match(log.at(-1).line,/no stairs/);
    await click('展开悟空镜像面板');
    await click('指中线');
    await click('收起');
    await say("I'd take this one.");
    assert.equal(log.at(-1).intent,'request_turn');
    await perform(() => click('请讲'));
    assert.match(log.at(-1).line,/Market Ramp/);
    await say(full,4);
  } else {
    await say(full.replace('ten seconds faster','twenty seconds faster'));
    await perform(() => click('请讲'));
    assert.match(log.at(-1).line,/times/);
    const corrected = await say('Actually Glass Hall is ten seconds quicker than Market Ramp.',4);
    assert.ok(corrected.corrected);
  }
  const state = await say("That's right.");
  assert.equal(state.confirmedRoute,scenario === 'A' ? 'R':'H');
  assert.equal(state.retellIndex,4);
  assert.ok(state.completed);
  await frame.getByTestId('speaking-feedback-stage').waitFor();
  assert.equal(await frame.locator('body').evaluate(() => window.localSpeech),0);
  await p.screenshot({path:'output/playwright/speaker-'+scenario+'.png'});
  console.log('PASS', scenario, state.confirmedRoute, log.length);
  await p.close();
}
(async () => {
  if (process.env.WUKONG_SPEAKER_TEST !== '1') return console.log('Skipped live speaker test');
  const browser = await chromium.launch({channel:'chrome'});
  try {
    for (const scenario of ['A','B']) await lesson(browser,scenario);
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode=1; });
