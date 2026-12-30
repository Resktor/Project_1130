// Compiled classroom + disposable local account. All device responses are synthetic.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { randomBytes, randomUUID } = require('node:crypto');

const origin = process.env.LESSON_URL;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);

(async () => {
  const browser = await chromium.launch({ channel: process.env.CLASSROOM_BROWSER || 'chrome' });
  try {
    const p = await browser.newPage({ viewport: { width: 1238, height: 787 }, hasTouch: true });
    p.setDefaultTimeout(6500);
    const post = async (path, data) => {
      const r = await p.request.post(origin + '/api/classroom/' + path, {
        data, headers: { Origin: origin, 'X-Classroom': 'learning' },
      });
      assert.equal(r.status(), 200);
      return r.json();
    };
    await post('register', { alias: '课堂回执', password: randomBytes(16).toString('hex') });
    const lesson = await post('lessons', {
      course: { book: 'campus-english', unit: 'unit-speaking-welcome', proactive: false },
    });
    const markTablet = async route => {
      const r = await route.fetch();
      await route.fulfill({ response: r, body: (await r.text()).replace('<head>', '<head><meta name="wk-tablet-output">') });
    };
    await p.route(origin + '/?lesson=*', markTablet);
    await p.route(origin + '/', markTablet);
    const launches = [];
    await p.route(origin + '/open-original-classroom', async route => {
      launches.push(route.request().url());
      await route.fulfill({ status: 204 });
    });
    const requests = [];
    let interruptedReads = 0;
    let receipt = { status: 'idle', seq: 0 };
    let release;
    const waitForRelease = new Promise(resolve => { release = resolve; });
    await p.route('**/api/classroom/output/**', async route => {
      const path = new URL(route.request().url()).pathname.split('/').at(-1);
      if (path === 'status') return route.fulfill({ json: { state: 'ready' } });
      if (path === 'receipt') {
        if (interruptedReads > 0) {
          interruptedReads--;
          return route.abort();
        }
        return route.fulfill({ json: { voices: ['xiaoyu', 'heart', 'emma'], ...receipt } });
      }
      assert.equal(path, 'send');
      requests.push(route.request().postDataJSON());
      if (requests.length === 1) {
        receipt = { status: 'claimed', seq: 0 };
        await waitForRelease;
        receipt = { status: 'unconfirmed', channel: 'voice', seq: 31 };
        return route.abort();
      }
      receipt = { status: 'completed', channel: 'voice', seq: 33 };
      return route.fulfill({ json: receipt });
    });
    const button = name => p.getByRole('button', { name, exact: true });
    const notice = p.locator('.device-receipt');
    const open = () => button('悟空与音色').click();
    const close = () => button('关闭音色设置').click();
    await p.goto(origin + '/');
    await button('打开原版课堂').waitFor();
    assert.deepEqual(launches, []);
    await Promise.all([
      p.waitForResponse(origin + '/open-original-classroom'),
      button('打开原版课堂').click(),
    ]);
    assert.deepEqual(launches, [origin + '/open-original-classroom']);
    assert.equal(requests.length, 0);
    await p.goto(origin + '/?lesson=' + lesson.id);
    await open();
    assert.deepEqual(await p.locator('.speaker-choices strong').allTextContents(), ['Heart', 'Emma']);
    await button('中文题目').click();
    assert.deepEqual(await p.locator('.speaker-choices strong').allTextContents(), ['小雨']);
    await button('悟空朗读并同步表情').click();
    await notice.filter({ hasText: '等待' }).waitFor();
    await close();
    const answer = p.getByLabel('我的英文回答', { exact: true });
    await answer.fill('I am still working.');
    await answer.blur();
    release();
    await open();
    await notice.filter({ hasText: '执行结果未知' }).waitFor();
    await button('查询回执').click();
    assert.equal(requests.length, 1);
    await button('再读一次并同步表情').click();
    await notice.filter({ hasText: '上次朗读和表情已完成' }).waitFor();
    await close();
    assert.equal(await answer.inputValue(), 'I am still working.');
    await p.reload();
    await open();
    await notice.filter({ hasText: '上次朗读和表情已完成' }).waitFor();
    assert.deepEqual(requests.map(r => r.previous), [0, 31]);
    assert(requests.every(r => r.version === lesson.version && r.voice === 'xiaoyu'));
    await close();
    let live = await post('lessons', {
      course: { book: 'campus-english', unit: 'unit-1', proactive: false },
    });
    const turn = (action, answer = '') => post('lessons/' + live.id + '/turns', {
      event_id: randomUUID(), action, answer, version: live.version, use_model: false,
    });
    for (let i = 0; i < 2 && !live.graded; i++) live = await turn('answer', 'B');
    live = await turn('next');
    assert.equal(live.required_id, null);
    assert.equal(live.exercise.question, '听录音，用两个英文单词写出故事的主题。');
    receipt = { status: 'completed', channel: 'face', seq: 54 };
    interruptedReads = 1;
    await p.goto(origin + '/?lesson=' + live.id);
    await open();
    await button('英文题目').click();
    await p.locator('.speaker-choices button').filter({ hasText: 'Heart' }).click();
    await notice.filter({ hasText: '上次表情已完成' }).waitFor();
    assert(await button('悟空朗读并同步表情').isEnabled());
    assert.equal(requests.length, 2);
    await button('悟空朗读并同步表情').click();
    await notice.filter({ hasText: '上次朗读和表情已完成' }).waitFor();
    assert.deepEqual(requests[2], { version: live.version, voice: 'heart', previous: 54 });
    await button('中文题目').click();
    assert(await button('再读一次并同步表情').isEnabled());
    console.log('P0 output recovery + listening practice in both languages passed');
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(e); process.exitCode = 1; });
