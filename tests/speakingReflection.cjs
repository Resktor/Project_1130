// Real API and lesson state. Only the local speech synthesizer is simulated.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');

(async () => {
  const browser = await chromium.launch({ channel: 'chrome' });
  const page = await browser.newPage({ viewport: { width: 1366, height: 960 } });
  const errors = [];
  const button = name => page.getByRole('button', { name, exact: true });
  const shot = async name => {
    if (process.env.WELCOME_SCREENSHOTS) {
      await page.screenshot({ path: path.join(process.env.WELCOME_SCREENSHOTS, name + '.png') });
    }
  };
  page.setDefaultTimeout(8000);
  page.on('pageerror', e => errors.push(e.message));
  page.on('response', r => { if (r.url().includes('/api/speaking/') && !r.ok()) errors.push(r.status()); });
  await page.route(/\/api\/speaking\/.*(robot|microphone|agent\/check)$/, route => {
    errors.push(route.request().url());
    return route.abort();
  });
  await page.addInitScript(() => {
    window.speechSynthesis.speak = line => { line.onstart(); line.onend(); };
  });
  const ready = () => page.getByText('轮到你了', { exact: true }).waitFor();
  async function answer(text) {
    await ready();
    await page.getByLabel('志愿者英文回答').fill(text);
    const response = page.waitForResponse(r => r.url().endsWith('/input') &&
      r.request().postDataJSON().type === 'asr_final');
    await button('发送回答').click();
    await (await response).finished();
  }
  try {
    await page.goto((process.env.LESSON_URL || 'http://127.0.0.1:8000') + '/?unit=unit-speaking-welcome');
    await button('体验复盘 · 4 次回应免密钥').click();
    await ready();
    assert.ok(await button('真机模式 · 悟空播音').isDisabled());
    await answer('Glass Hall is twenty seconds faster than Market Ramp.');
    await answer('Ten seconds.');
    await answer('Glass Hall is forty meters longer than Market Ramp.');
    await answer('I recommend Market Ramp because it is shorter.');
    await answer('Take the middle path via Market Ramp.');
    const review = page.getByRole('region', {name: '本轮复盘'});
    await review.waitFor();
    assert.match(await review.innerText(), /twenty seconds/);
    assert.match(await review.innerText(), /ten seconds faster/);
    assert.match(await page.locator('.welcome-evidence-list').innerText(), /修正后完成/);
    await shot('01-review');
    await button('开始专项练习 · 4 次回应').click();
    await ready();
    assert.match(await page.locator('.lesson-speech').innerText(), /in a hurry/);
    await shot('02-practice');
    await answer('Glass Hall is ten seconds faster than Market Ramp.');
    await answer('Glass Hall is forty meters longer than Market Ramp.');
    await answer('I recommend Glass Hall because it is faster.');
    await answer('Take the right path via Glass Hall.');
    await review.waitFor();
    assert.match(await review.innerText(), /首次独立完成/);
    assert.equal(await page.locator('.reflection-pair').count(), 0);
    assert.match(await page.locator('.welcome-companion').innerText(), /临时改道/);
    await shot('03-verified');
    assert.deepEqual(errors, []);
    console.log('PASS offline review, targeted follow-up and independent verification');
  } catch (error) {
    await shot('error');
    throw error;
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
