// All requests stay on the disposable classroom started by run_classroom.py.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { randomBytes, randomUUID } = require('node:crypto');
const { readFileSync } = require('node:fs');

const origin = process.env.LESSON_URL;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
const url = origin + '/api/classroom/';
const headers = { 'X-Classroom': 'learning', Origin: origin };
const password = randomBytes(20).toString('base64url');
const speaking = 'unit-speaking-welcome';
const writing = JSON.parse(readFileSync(process.env.CLASSROOM_EXAMPLES, 'utf8')).writing;
const button = (root, name) => root.getByRole('button', { name, exact: true });

async function api(ctx, path, data) {
  const response = await ctx.request.fetch(url + path, { data, headers, method: data ? 'POST' : 'GET' });
  assert.equal(response.status(), 200, path);
  return response.json();
}
const start = (ctx, unit) =>
  api(ctx, 'lessons', { course: { book: 'campus-english', unit, proactive: unit === speaking } });
const turn = (ctx, lesson, action, answer = '') =>
  api(ctx, 'lessons/' + lesson.id + '/turns', {
    event_id: randomUUID(),
    version: lesson.version,
    action,
    answer,
  });

async function writeEssay(ctx, suffix) {
  let lesson = await start(ctx, 'unit-3');
  for (let i = 0; i < 12; i++) {
    const key = lesson.required_id;
    const answer =
      key === 'solo'
        ? writing.solo.replaceAll('. ', '.\n')
        : key === 'revise'
          ? lesson.exercise.draft + suffix
          : writing[key];
    lesson = await turn(ctx, lesson, 'answer', answer);
    assert.equal(lesson.outcome, 'independent', key);
    if (i !== 11) lesson = await turn(ctx, lesson, 'next');
  }
  assert.equal(lesson.essay, writing.revise + suffix);
  return lesson;
}

async function staleTabs(ctx, page) {
  const old = await ctx.newPage();
  await writeEssay(ctx, '');
  for (const target of [old, page]) {
    await target.goto(origin + '/?unit=records');
    await button(target.getByTestId('course-unit-3'), '查看与管理记忆').click();
    await button(target, '清除本章记录').click();
    await target.getByLabel('同时删除本章全部课堂、小结和作文').check();
    await target.getByLabel('输入登录密码确认').fill(password);
  }
  async function confirm(target) {
    const response = target.waitForResponse((r) => r.url() === url + 'memory/unit-3/clear');
    await button(target, '删除本章全部记录').click();
    return (await response).status();
  }
  assert.equal(await confirm(page), 200);
  const next = await writeEssay(ctx, ' My own wording.');
  assert.equal(await confirm(old), 409);
  await button(old, '刷新记录').waitFor();
  await button(old, '刷新记录').click();
  await old.locator('.memory-panel li').last().waitFor();
  assert.equal(await old.locator('.memory-panel li').count(), 12);
  assert.equal((await api(ctx, 'lessons/' + next.id)).essay, next.essay);
  await old.close();
}

// Delay just the response after the real server has accepted the invitation.
async function offer(ctx, page, mode) {
  let lesson = await start(ctx, speaking);
  const gate = Promise.withResolvers();
  const received = Promise.withResolvers();
  const sent = [];
  const hold = async (route) => {
    const body = route.request().postDataJSON();
    sent.push(body.action);
    if (body.action !== 'invite') return route.continue();
    const result = await route.fetch();
    received.resolve(result.status());
    await gate.promise;
    if (mode === 'network') return route.abort();
    return route.fulfill({ response: result });
  };
  await page.route('**/turns', hold);
  try {
    await page.goto(origin + '/?lesson=' + lesson.id);
    const field = page.getByLabel('我的英文回答');
    await field.waitFor();
    await page.waitForRequest((r) => r.url().endsWith('/turns') && r.postDataJSON().action === 'invite', {
      timeout: 30000,
    });
    assert.equal(await received.promise, 200);
    await field.fill('Where would you like to go?');
    await button(page, '提交回答').click();
    assert.ok(await button(page, '提交回答').isDisabled());
    if (mode === 'conflict') {
      const previous = lesson.task;
      lesson = await api(ctx, 'lessons/' + lesson.id);
      assert.ok(lesson.invitation);
      lesson = await turn(ctx, lesson, 'answer', 'Where are you going?');
      lesson = await turn(ctx, lesson, 'next');
      assert.notEqual(lesson.task, previous);
    }
    gate.resolve();
    if (mode === 'normal') {
      await page.locator('.lesson-feedback.independent').waitFor();
      assert.deepEqual(sent, ['invite', 'answer']);
      assert.equal(await button(page, '自己试试').count(), 0);
      lesson = await api(ctx, 'lessons/' + lesson.id);
      assert.equal(lesson.mandatory_done, 1);
      assert.equal(lesson.rounds.length, 1);
    } else {
      await page.getByRole('alert').waitFor();
      assert.equal(await field.inputValue(), 'Where would you like to go?');
      if (mode === 'conflict') {
        await button(page, '同步进度').click();
        // A priority may put a practice variant ahead of the next required task.
        await page.getByRole('heading', { name: lesson.exercise.question, exact: true }).waitFor();
        assert.equal(await page.locator('.source-text').innerText(), lesson.exercise.passage);
        assert.equal(await field.inputValue(), '');
        assert.equal((await api(ctx, 'lessons/' + lesson.id)).attempts, 0);
      } else {
        assert.deepEqual(sent, ['invite']);
        assert.equal((await api(ctx, 'lessons/' + lesson.id)).attempts, 0);
      }
    }
    await page.goto('about:blank');
    await turn(ctx, await api(ctx, 'lessons/' + lesson.id), 'stop');
  } finally {
    gate.resolve();
    await page.unroute('**/turns', hold);
  }
}

(async () => {
  const browser = await chromium.launch({ channel: 'chrome' });
  try {
    const ctx = await browser.newContext();
    ctx.setDefaultTimeout(8000);
    const errors = [];
    ctx.on('page', (p) => p.on('pageerror', (e) => errors.push(e.message)));
    await ctx.route('**/*', (route) => {
      const target = new URL(route.request().url());
      if (target.origin !== origin || /\/robot$|\/microphone$|^\/api\/wukong\//.test(target.pathname))
        return route.abort();
      return route.continue();
    });
    const page = await ctx.newPage();
    await api(ctx, 'register', { alias: '课堂回归', password });
    await staleTabs(ctx, page);
    for (let i = 0; i < 2; i++) {
      const miss = await turn(ctx, await start(ctx, speaking), 'answer', 'When are you leaving?');
      await turn(ctx, miss, 'stop');
    }
    await page.goto(origin + '/?unit=records');
    await button(page.getByTestId('course-' + speaking), '查看与管理记忆').click();
    const misses = page.locator('.memory-panel li').filter({ hasText: '未完成 · 首次错答' });
    await misses.first().waitFor();
    assert.equal(await misses.count(), 2);
    await offer(ctx, page, 'network');
    await offer(ctx, page, 'conflict');
    await offer(ctx, page, 'normal');
    assert.deepEqual(errors, []);
    console.log(
      'PASS stale clear preserves 12 grades and essay, unfinished misses, delayed offer, network error and stale task synchronization',
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
