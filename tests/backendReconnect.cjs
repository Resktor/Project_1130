// Use an isolated local backend without model keys. Device endpoints stay blocked.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const origin = process.env.LESSON_URL || 'http://127.0.0.1:5173';
const step = '/api/agent/next-step';
const kb = '/api/kb/unit1';
const map = '/api/speaking/map';
const history = '/api/speaking/history';
const speaking = 'unit-speaking-welcome';

async function scenario(browser, unit, mode) {
  const page = await browser.newPage();
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.addInitScript(() => {
    sessionStorage.setItem('speaking.autoReceipt', '0');
    localStorage.setItem('writing.volume', '0');
    localStorage.setItem('writing.social.v1', JSON.stringify({ reading: { topic: '保留草稿' } }));
  });
  let online = false;
  const retried = [];
  const delayed = [];
  await page.route(origin + '/api/**', route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (online) retried.push(path);
    if (path === '/api/units' && !online) {
      if (mode === 'invalid') return route.fulfill({ json: { units: [null] } });
      if (mode === 'empty') return route.fulfill({ json: { units: [] } });
      if (mode === 'timeout') return; // Let the five-second deadline expire.
      return route.abort('connectionrefused');
    }
    if (!online && mode === 'late' && path === step) {
      delayed.push(route);
      return;
    }
    if (!online && (mode === 'offline' || mode === 'empty' || mode === 'invalid' ||
      (mode === 'kb' && path === kb) || (mode === 'active' && path === history))) {
      return route.abort('connectionrefused');
    }
    if (['/api/units', '/api/health', kb, step, map, history, '/api/speaking/sessions'].includes(path)
      || /^\/api\/speaking\/sessions\/[^/]+\/input$/.test(path)) return route.continue();
    return route.fulfill({ status: 503, json: { detail: 'Unavailable' } });
  });
  try {
    await page.goto(origin + '/?unit=' + unit);
    const banner = page.getByTestId('backend-disconnect-banner');
    const lessonError = page.getByTestId('listening-backend-error');
    const speechError = page.locator('.welcome-error');
    const topic = page.getByLabel('主题', { exact: true });
    const quiz = page.getByTestId('quiz-card-lis-q1');
    const card = page.getByTestId('speaking-listening-card');
    await banner.waitFor();
    if (unit === 'unit-3') {
      if (mode === 'offline') await page.getByText(/教材加载失败/).waitFor();
      else await topic.fill('正在修改');
    } else if (unit === speaking) {
      await speechError.waitFor();
      if (mode === 'active') {
        await page.getByRole('button', { name: '开始练习', exact: true }).click();
        await card.waitFor();
      }
    } else if (mode === 'late') {
      await page.getByText(/Agent 正在检索/).waitFor();
      assert.ok(delayed.length);
    } else {
      await lessonError.waitFor();
      if (mode === 'kb') await quiz.getByText(/Room 204/).click();
    }

    online = true;
    await banner.getByRole('button', { name: '重新连接' }).click();
    await banner.waitFor({ state: 'hidden' });
    if (unit === 'unit-3') {
      assert.equal(await topic.inputValue(), mode === 'offline' ? '保留草稿' : '正在修改');
      assert.equal(retried.filter(p => p === step).length, mode === 'offline' ? 1 : 0);
    } else if (unit === speaking) {
      await speechError.waitFor({ state: 'hidden' });
      assert.deepEqual(retried.filter(p => p.startsWith('/api/speaking/')).sort(),
        mode === 'active' ? [history] : [history, map]);
      if (mode === 'active') await card.waitFor();
    } else {
      await quiz.waitFor();
      for (const old of delayed) await old.fulfill({ status: 503 });
      await lessonError.waitFor({ state: 'hidden' });
      assert.equal(retried.filter(p => p === step).length, mode === 'kb' ? 0 : 1);
      if (mode === 'kb') assert.ok(await page.getByTestId('quiz-submit-lis-q1').isEnabled());
      await page.getByTestId('view-mode-catalog-btn').click();
      await page.getByTestId('catalog-quick-chk3-btn').waitFor();
    }
    assert.deepEqual(errors, []);
    console.log('PASS', unit, mode);
  } finally {
    await page.close();
  }
}

(async () => {
  const browser = await chromium.launch({ channel: 'chrome' });
  try {
    for (const mode of ['offline', 'timeout']) await scenario(browser, 'unit-3', mode);
    for (const mode of ['offline', 'active']) await scenario(browser, speaking, mode);
    for (const mode of ['offline', 'kb', 'empty', 'invalid', 'late']) await scenario(browser, 'unit-1', mode);
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
