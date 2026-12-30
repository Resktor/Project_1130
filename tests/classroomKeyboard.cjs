// Run via tests/run_classroom.py --keyboard. Synthetic student and local server only.
const assert = require('node:assert/strict');
const { randomBytes, randomUUID } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { chromium } = require('playwright');

const origin = process.env.LESSON_URL;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
const examples = JSON.parse(readFileSync(process.env.CLASSROOM_EXAMPLES, 'utf8')).speaking;
const full = { width: 1238, height: 787 };
const keyboard = { width: 1238, height: 475 };

async function prepare(page) {
  async function post(path, data) {
    const r = await page.request.post(origin + '/api/classroom/' + path, {
      data,
      headers: { Origin: origin, 'X-Classroom': 'learning' },
    });
    assert.equal(r.status(), 200, path);
    return r.json();
  }
  await post('register', { alias: '平板转题', password: randomBytes(16).toString('hex') });
  let state = await post('lessons', {
    course: { book: 'campus-english', unit: 'unit-speaking-welcome', proactive: false },
  });
  const turn = (action, answer, pointing) =>
    post('lessons/' + state.id + '/turns', { action, answer, pointing, version: state.version, event_id: randomUUID() });
  for (let i = 0; i < 16; i++) {
    state = await turn('answer', examples[i], i === 7 ? 'R' : undefined);
    assert.equal(state.outcome, 'independent');
    state = await turn('next');
  }
  assert.equal(state.required_id, 'detour');
  await page.goto(origin + '/?lesson=' + state.id);
}

(async () => {
  const browser = await chromium.launch({ channel: 'chrome' });
  try {
    const page = await browser.newPage({ viewport: full, hasTouch: true });
    page.setDefaultTimeout(8000);
    const actions = [];
    page.on('request', (request) => {
      if (request.url().endsWith('/turns')) actions.push(request.postDataJSON().action);
    });
    await prepare(page);
    const button = (name) => page.getByRole('button', { name, exact: true });
    const field = page.getByLabel('我的英文回答');
    const card = page.locator('.exercise-card');
    await field.fill(examples[16]);
    assert(await button('提交回答').isDisabled());
    await button('指向 Glass Hall').tap();
    await field.tap();
    await page.setViewportSize(keyboard);
    assert.equal(await field.inputValue(), examples[16]);
    // Submit while the editor owns focus. WebView can report the full
    // viewport only after the result has replaced the answer form.
    const released = await field.evaluate((el) => {
      el.form.requestSubmit();
      return document.activeElement !== el;
    });
    await card.locator('.lesson-feedback.independent').waitFor();
    const next = button('下一题');
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => resolve())));
    const exposed = (await next.isVisible()) && (await next.isEnabled());
    await page.setViewportSize(full);
    assert.equal(exposed, false, 'next was actionable before the keyboard closed');
    assert(released, 'focus stayed on the answer field until the server responded');
    await next.waitFor();
    const target = await next.boundingBox();
    assert(
      target && target.y >= 0 && target.y + target.height <= full.height,
      'next outside visible area ' + JSON.stringify(target),
    );
    // One touch at the observed position. Locator auto-retries could hide a moving target.
    const advanced = page.waitForResponse((r) =>
      r.url().endsWith('/turns') && r.request().postDataJSON().action === 'next',
    );
    await page.touchscreen.tap(target.x + target.width / 2, target.y + target.height / 2);
    const response = await advanced;
    assert.equal(response.status(), 200);
    const state = await response.json();
    assert.equal(state.required_id, 'impact');
    assert.equal(state.mandatory_done, 17);
    assert.equal(state.rounds.filter((r) => r.required_id === 'detour').length, 1);
    await page.getByText('教材 18 / 20', { exact: true }).waitFor();
    assert.equal(await field.inputValue(), '');
    assert(!(await field.evaluate((el) => el === document.activeElement)));
    assert.deepEqual(actions, ['answer', 'next']);
    // An ungraded response still needs focus for correction. If the height
    // then stays reduced (e.g. split screen), the next action must recover.
    await field.fill('Twenty seconds?');
    await page.setViewportSize(keyboard);
    await button('提交回答').tap();
    await card.locator('.lesson-feedback.hint').waitFor();
    await page.waitForFunction(() => document.activeElement === document.querySelector('.exercise-card textarea'));
    assert.equal(await field.inputValue(), 'Twenty seconds?');
    assert.equal(await next.count(), 0);
    await field.fill(examples[17]);
    await button('提交回答').tap();
    await card.locator('.lesson-feedback.independent').waitFor();
    await next.waitFor({ timeout: 2000 });
    assert(await next.isEnabled());
    const compact = await next.boundingBox();
    assert(compact && compact.y >= 0 && compact.y + compact.height <= keyboard.height);
    await page.touchscreen.tap(compact.x + compact.width / 2, compact.y + compact.height / 2);
    await page.getByText('教材 19 / 20', { exact: true }).waitFor();
    assert.deepEqual(actions, ['answer', 'next', 'answer', 'answer', 'next']);
    console.log('PASS speaking 17 to 18, single tap, one grade, retry focus and compact viewport recovery');
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
