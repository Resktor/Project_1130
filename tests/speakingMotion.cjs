// Offline UI contract only. Every device POST is intercepted, even on failure.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:950}});
    page.setDefaultTimeout(8000);
    const frame = page.frameLocator('iframe');
    const button = name => frame.getByRole('button',{name,exact:true});
    const sent = [];
    let finish;
    const pause = new Promise(resolve => {finish = resolve});
    await page.route('**/api/speaking/sessions/*/robot',async route => {
      const {studentId,version,directiveId,motionConfirmed} = route.request().postDataJSON();
      sent.push(motionConfirmed);
      if (sent.length === 1) await pause;
      let current = version;
      let state;
      for (const status of ['sent','running','completed']) {
        const response = await page.request.post(route.request().url().replace(/robot$/, 'input'), {
          data:{studentId,version:current,directiveId,type:'receipt',status}
        });
        assert.ok(response.ok());
        state = await response.json();
        current = state.sessionVersion;
      }
      await route.fulfill({json:state});
    });
    await page.goto((process.env.LESSON_URL || 'http://127.0.0.1:5173') + '/tablet.html?unit=unit-speaking-welcome');
    await button("快速练习").click();
    page.once('dialog',dialog => dialog.dismiss());
    await button('站姿互动').click();
    assert.equal(sent.length,0);
    page.once('dialog',dialog => dialog.accept());
    await button('站姿互动').click();
    await frame.getByTestId('speaking-reaction').filter({hasText:'微笑 · 点头'}).waitFor();
    await button('暂停后续动作').click();
    finish();
    await frame.getByLabel('志愿者英文回答').fill("I'd take this one.");
    await button('发送回答').click();
    await frame.getByTestId('speaking-reaction').filter({hasText:'思考 · 抬手邀请'}).waitFor();
    await button('请讲').waitFor();
    await page.screenshot({path:'output/playwright/gesture-preview.png'});
    await button('请讲').click();
    await frame.getByTestId('speaking-reaction').filter({hasText:'侧头倾听'}).waitFor();
    await button('退出情境').click();
    await button('开始练习').click();
    await frame.getByLabel('志愿者英文回答').waitFor();
    assert.deepEqual(sent, [true,false,false,false,false,false]);
    console.log('PASS mock only: cancel, opt-in, pause, invite, clarify, exit, no auto-enable');
  } finally {await browser.close();}
})().catch(e=>{console.error(e); process.exitCode=1});
