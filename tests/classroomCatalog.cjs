// Local classroom only. Use a disposable DB and simulated devices.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { randomBytes } = require('node:crypto');
const { mkdirSync, readFileSync } = require('node:fs');
const { join } = require('node:path');
const origin = process.env.LESSON_URL || 'http://127.0.0.1:5173';
const dir = process.env.CLASSROOM_SCREENSHOTS;
const samples = JSON.parse(readFileSync(process.env.CLASSROOM_EXAMPLES, 'utf8'));
const questions = JSON.parse(readFileSync(join(__dirname, '../backend/kb/unit1_kb.json'), 'utf8')).quizBank;
const errors = [];
const calls = [];
const credentials = randomBytes(18).toString('base64url');

(async () => {
  const browser = await chromium.launch({ channel: 'chrome' });
  try {
    const landscape = { width: 1366, height: 1024 };
    const page = await browser.newPage({ viewport: landscape });
    page.setDefaultTimeout(6000);
    let mediaOffline = false;
    page.on('pageerror', (err) => errors.push(err.message));
    await page.route('**/*', async (route) => {
      const url = new URL(route.request().url());
      if (
        url.origin !== new URL(origin).origin ||
        url.pathname.endsWith('/robot') ||
        url.pathname.endsWith('/microphone') ||
        url.pathname.startsWith('/api/wukong/')
      ) {
        calls.push(url.pathname);
        return route.abort();
      }
      if (mediaOffline && route.request().resourceType() === 'media') return route.abort();
      await route.continue();
    });
    const button = (name, root = page) => root.getByRole('button', { name, exact: true });
    const click = async (name, root) => button(name, root).click();
    const shot = async (name) => {
      await page.evaluate(() => document.fonts.ready);
      const overflow = await page.evaluate(() =>
        [
          document.documentElement,
          ...document.querySelectorAll(
            '.course-module-canvas,.student-space,.class-login,.course-setup[open],.exercise-card',
          ),
        ]
          .filter((el) => el.scrollWidth > el.clientWidth + 2)
          .map((el) => el.className),
      );
      assert.deepEqual(overflow, [], name + ' contained horizontally');
      if (dir) {
        mkdirSync(dir, { recursive: true });
        await page.screenshot({ path: join(dir, name + '.png') });
      }
    };
    const sizes = async (name) => {
      for (const [width, height] of [
        [1366, 1024],
        [1280, 800],
        [1024, 768],
        [768, 1024],
        [800, 1280],
        [720, 1280],
      ]) {
        await page.setViewportSize({ width, height });
        await shot(width === 1366 ? name : name + '-' + width);
        if (name === 'routes') {
          const targets = page.locator('.class-route-grid .class-routes button');
          assert.equal(await targets.count(), 3);
          assert.ok(await targets.evaluateAll((rows) => rows.every((el) => el.offsetHeight >= 44)));
          assert.equal(await targets.filter({ hasText: 'Market Ramp' }).getAttribute('aria-pressed'), 'true');
          assert.equal(await answer.inputValue(), samples.speaking[7]);
          assert.equal(await page.locator('.exercise-actions button[aria-label*="语音"]').count(), 0);
          assert.equal(await button('悟空收音设置').count(), 1);
          const submit = await button('提交回答').boundingBox();
          assert.ok(submit && submit.height >= 44, 'visible tablet submit control');
          if (width >= 1024) {
            assert.ok(submit.y + submit.height <= height, 'visible map answer button at ' + width);
          }
        }
      }
      await page.setViewportSize(landscape);
    };
    const alias = '英语小树';
    const signIn = async (register) => {
      if (register) await click('创建学习账号');
      await page.getByLabel('学习名', { exact: true }).fill(alias);
      await page.getByLabel('密码', { exact: true }).fill(credentials);
      await click(register ? '创建并进入书架' : '登录并进入书架');
      await page.getByRole('heading', { name: '我的书架' }).waitFor();
    };
    const answer = page.getByLabel('我的英文回答');
    const study = async (text) => {
      await answer.fill(text);
      await page.locator('.exercise-actions button[type=submit]').click();
    };
    const chapter = page.getByTestId('course-unit-speaking-welcome');
    const start = async () => {
      await click('开始学习', chapter);
      await page.getByText('按掌握情况追加练习').waitFor();
      assert.equal(await page.getByText(/这次练多少题|起始难度/).count(), 0);
      await click('运动');
      await page.getByLabel('停顿时，让悟空问我是否需要提示').check();
      await shot('setup');
      await click('开始本章学习');
      await answer.waitFor();
    };
    await page.goto(origin);
    await button('创建学习账号').waitFor();
    await sizes('login');
    await signIn(true);
    await sizes('shelf');
    await page.reload();
    await click('查看章节');
    await chapter.waitFor();
    await sizes('catalog');
    assert.equal(await page.locator('.course-book').count(), 3);
    await start();
    await sizes('lesson');
    assert.match(await page.locator('.material-scene').innerText(), /basketball/);
    assert.equal(await button('跳过加练').count(), 0);
    assert.equal(await button('换一题').count(), 0);
    const initial = await page.locator('.source-text').innerText();
    await click('开启安静模式');
    await button('关闭安静模式').waitFor();
    assert.equal(await page.locator('.robot-controls').count(), 0);
    await click('关闭安静模式');
    await page.locator('.coach-ask summary').click();
    await page.getByLabel('向悟空提问').fill('这题怎么填写？');
    await click('发送问题');
    await page.locator('.coach-clarification').waitFor();
    await page.locator('.coach-ask summary').click();
    await study('When do you want to go?');
    await button('再次提交').waitFor();
    await shot('correction');
    await study('When will you arrive?');
    await page.locator('.lesson-example').waitFor();
    await shot('review');
    await click('下一题');
    await answer.waitFor();
    const variant = await page.locator('.source-text').innerText();
    assert.notEqual(variant, initial);
    const savedUrl = page.url();
    await page.reload();
    await answer.waitFor();
    assert.equal(await page.locator('.source-text').innerText(), variant);
    await click('暂停');
    await click('继续学习');
    await click('退出登录');
    await click('确认退出');
    await button('创建学习账号').waitFor();
    assert.equal(await page.locator('.student-space').count(), 0);
    await page.goto(savedUrl);
    await button('创建学习账号').waitFor();
    assert.equal(await page.locator('.source-text').count(), 0);
    await page.goto(origin);
    await signIn(false);
    await click('继续 Unit 2');
    await answer.waitFor();
    assert.equal(await page.locator('.source-text').innerText(), variant);
    const tx = 'Where are you going?';
    await page.route('**/turns', (route) => route.abort(), { times: 1 });
    await study(tx);
    await page.getByRole('alert').waitFor();
    assert.equal(await answer.inputValue(), tx);
    await study(tx);
    await page.locator('.lesson-feedback.independent').waitFor();
    await click('下一题');
    await answer.waitFor();
    await click('给我提示');
    await page.locator('.lesson-feedback.hint').waitFor();
    await study(samples.speaking[1]);
    await page.locator('.lesson-feedback.assisted').waitFor();
    await click('下一题');
    await button('跳过加练').waitFor();
    await study(samples.speaking[1]);
    await click('下一题');
    for (let n = 2; n < 20; n++) {
      await answer.waitFor();
      assert.match(
        await page.locator('.lesson-progress strong').innerText(),
        new RegExp('教材 ' + (n + 1) + ' / 20'),
      );
      if (n === 7 || n === 16) {
        await answer.fill(samples.speaking[n]);
        assert.equal(await button('提交回答').isDisabled(), true);
        await click(n === 7 ? '指向 Market Ramp' : '指向 Glass Hall');
        if (n === 7) await sizes('routes');
      }
      if (n === 13) {
        await study('I need to avoid stairs. Could you tell me what time it is?');
        await page.locator('.lesson-feedback').filter({ hasText: '不计入对错' }).waitFor();
        assert.match(await page.locator('.lesson-progress strong').innerText(), /教材 14 \/ 20/);
      }
      await study(samples.speaking[n]);
      if (n === 13) await page.locator('.lesson-feedback.independent').waitFor();
      if (n !== 19) await click('下一题');
    }
    await page.getByText('本次学习小结', { exact: true }).waitFor();
    assert.equal(await page.locator('.lesson-summary li').count(), 22);
    await shot('summary');
    await click('返回课程目录');
    await page.getByTestId('learning-records').click();
    await chapter.waitFor();
    await shot('records');
    assert.match(await chapter.innerText(), /重点复练.*询问目的地/);
    await click('查看上次小结', chapter);
    await page.getByText('本次学习小结', { exact: true }).waitFor();
    await page.reload();
    await page.getByText('本次学习小结', { exact: true }).waitFor();
    assert.equal(await page.locator('.lesson-summary li').count(), 22);
    await click('返回学习记录');
    await page.getByRole('heading', { name: '我的学习记录' }).waitFor();
    await page.getByTestId('catalog-home').click();
    await click('查看章节');
    await start();
    assert.match(await page.locator('.coach-reason').innerText(), /上次的重点/);
    await button('自己试试').waitFor({ timeout: 30000 });
    await click('自己试试');
    await button('自己试试').waitFor({ state: 'hidden' });
    await button('结束').waitFor();
    await click('结束');
    await click('结束本节课');
    await click('开始学习', page.getByTestId('course-unit-1'));
    mediaOffline = true;
    await click('开始本章学习');
    await button('播放教材原音').waitFor();
    const audio = page.locator('.material audio');
    const mediaError = page.getByText(/原音暂时无法播放/);
    const retryAudio = async () => {
      await mediaError.waitFor();
      assert.equal(await page.getByText('已完整播放本题原音').count(), 0);
      mediaOffline = false;
      await click('播放教材原音');
      await page.waitForFunction(() => document.querySelector('.material audio')?.played.length);
      await mediaError.waitFor({ state: 'hidden' });
    };
    const submit = () => click('提交回答');
    for (const [n, q] of questions.entries()) {
      await page.getByText(q.promptEn, { exact: true }).waitFor();
      assert.equal(await button('跳过加练').count(), 0);
      const choices = page.getByRole('group', { name: '教材选项' });
      if (n === 0) {
        await sizes('listening');
        await page.getByText(/原版视频暂未收录/).waitFor();
        await audio.evaluate((el) => {
          el.muted = true;
        });
        await retryAudio();
        // Interrupt playback and make the same source unavailable again.
        mediaOffline = true;
        await audio.evaluate((el) => el.load());
        await retryAudio();
        await click('暂停播放');
      } else if (q.id === 'voc-q2') {
        // An unavailable recording cannot have given away the word form.
        await mediaError.waitFor();
        await click('播放教材原音');
        await page.waitForFunction(() => document.querySelector('.material audio')?.error);
        await mediaError.waitFor();
        assert.equal(await page.getByText(/已播放答案线索/).count(), 0);
        mediaOffline = false;
      }
      if (q.type === 'fill_blank') await answer.fill(q.answerKey);
      else if (q.type === 'stress_mark') {
        for (const word of q.answerKey) await click(word, choices);
        if (n === 6) await shot('stress');
      } else {
        const keys = Array.isArray(q.answerKey) ? q.answerKey : [q.answerKey];
        for (const id of keys)
          await choices.getByText(q.options.find((o) => o.id === id).label, { exact: true }).click();
      }
      await submit();
      if (q.id === 'voc-q2') await page.locator('.lesson-feedback.independent').waitFor();
      if (questions[n + 1]?.id === 'voc-q2') mediaOffline = true;
      if (n !== questions.length - 1) await click('下一题');
    }
    await page.getByText('本次学习小结', { exact: true }).waitFor();
    assert.equal(await page.locator('.lesson-summary li').count(), 11);
    await click('返回课程目录');
    await click('开始学习', page.getByTestId('course-unit-3'));
    await click('开始本章学习');
    for (const [i, key] of [
      'start',
      'story',
      'draft',
      'outline',
      'model',
      'point',
      'example',
      'explain',
      'solo',
      'identify',
      'ending',
      'revise',
    ].entries()) {
      await page.getByText('教材 ' + (i + 1) + ' / 12', { exact: true }).waitFor();
      const sample = samples.writing[key];
      if (key === 'start' || key === 'draft' || key === 'story') {
        if (key === 'start') await sizes('writing');
        const parts = sample.split('\n');
        if (key === 'draft') await page.locator('.answer-fields select').selectOption(parts.shift());
        for (const [j, value] of parts.entries())
          await page.locator('.answer-fields input').nth(j).fill(value);
      } else if (key === 'model') await page.locator('.answer-choices button').nth(2).click();
      else if (key === 'identify') {
        for (const [j, role] of sample.split(',').entries()) {
          const selector = page.locator('.answer-fields select').nth(j);
          await selector.selectOption(role);
          if (j === 0) {
            await page.reload();
            assert.equal(await selector.inputValue(), role);
            assert.equal(await button('提交回答').isDisabled(), true);
          }
        }
      } else if (key === 'revise') {
        const essay = page.getByLabel('我的四段作文');
        assert.equal(await essay.inputValue(), sample);
        const edited = sample + ' My own wording.';
        await essay.fill(edited);
        await page.reload();
        assert.equal(await essay.inputValue(), edited);
        await essay.fill(sample);
        await shot('essay');
      } else await answer.fill(key === 'solo' ? sample.replaceAll('. ', '.\n') : sample);
      await submit();
      if (i !== 11) await click('下一题');
    }
    await page.getByText('本次学习小结', { exact: true }).waitFor();
    assert.equal(await page.locator('.lesson-summary li').count(), 12);
    const exported = page.getByText('导出全文', { exact: true });
    await exported.waitFor();
    assert.equal(
      decodeURIComponent((await exported.getAttribute('href')).split(',')[1]),
      samples.writing.revise,
    );
    assert.equal(
      await page.evaluate(() => Object.keys(sessionStorage).some((k) => k.startsWith('wk.classroom.draft.'))),
      false,
    );
    await click('返回课程目录');
    await page.getByTestId('learning-records').click();
    await click('查看上次小结', page.getByTestId('course-unit-3'));
    await page.getByText('导出全文', { exact: true }).waitFor();
    assert.equal(await page.locator('.essay-review p').textContent(), samples.writing.revise);
    await click('返回学习记录');
    const panel = page.locator('dialog.memory-panel');
    const closeMemory = async () => {
      await Promise.all([
        page.waitForResponse((r) => r.url().endsWith('/api/classroom/courses') && r.ok()),
        click('关闭学习记忆'),
      ]);
    };
    await click('查看与管理记忆', chapter);
    const failed = panel.locator('li').filter({ hasText: '仍需练习' });
    await failed.waitFor();
    await sizes('memory');
    await panel.getByText('复测与主动提醒').click();
    assert.match(await panel.innerText(), /2 个已换题复测，2 个在首次换题时独立完成/);
    assert.match(await panel.innerText(), /主动查看提示 1 次/);
    assert.match(await panel.innerText(), /累计发出提示邀请 1 次/);
    await shot('reviews');
    await click('排除判定', failed);
    await click('取消', panel);
    await click('排除判定', failed);
    await click('确认排除', panel);
    await panel.getByText('已排除 · 判定有误').waitFor();
    await closeMemory();
    await chapter.getByText('已练 21 题').waitFor();
    assert.doesNotMatch(await chapter.innerText(), /重点复练.*询问目的地/);
    await click('查看上次小结', chapter);
    await page.locator('.lesson-summary li').getByText('判定已排除', { exact: true }).waitFor();
    assert.equal(
      await page
        .locator('.lesson-summary dt', { hasText: '判定已排除' })
        .locator('..')
        .locator('dd')
        .textContent(),
      '1',
    );
    assert.equal(await page.locator('.lesson-summary li').count(), 22);
    await click('返回学习记录');
    const writing = page.getByTestId('course-unit-3');
    await click('查看与管理记忆', writing);
    await click('清除本章记录', panel);
    const includeWork = panel.getByLabel('同时删除本章全部课堂、小结和作文');
    assert.equal(await includeWork.isChecked(), false);
    await includeWork.check();
    await button('删除本章全部记录', panel).waitFor();
    await click('取消', panel);
    await click('清除本章记录', panel);
    await panel.getByLabel('输入登录密码确认').fill(credentials);
    await click('仅清除学习记忆', panel);
    await panel.getByText('暂无可查看的逐题判定。').waitFor();
    await closeMemory();
    await page.reload();
    await click('查看上次小结', writing);
    assert.equal(await page.locator('.essay-review p').textContent(), samples.writing.revise);
    await click('返回学习记录');
    await chapter.getByText('已练 21 题').waitFor();
    await page.getByTestId('catalog-home').click();
    await click('查看章节');
    await click('原版课堂', page.getByTestId('course-unit-3'));
    await page.getByLabel('主题', { exact: true }).waitFor();
    assert.deepEqual(errors, []);
    assert.ok(!calls.some((p) => /\/(robot|microphone)$/.test(p)));
    console.log(
      'PASS 43 mandatory tasks + 2 targeted extras, student sign-in, book and chapter, typed answers, variant, pause, login recovery, network failure, long-term review, idle hint, audio, saved essay, exclusion, scoped reset and original lesson',
    );
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
