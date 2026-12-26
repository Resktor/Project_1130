// Continue the offline tablet transfer test with the same learner and pinned chapter.
const assert = require('node:assert/strict');

module.exports = async function listeningEvidence({ page, start, quiz, type, click, button, shot }) {
  const player = page.locator('.material audio');
  const playback = page.locator('.material .listen');
  const completed = page.getByText('已完整播放本题原音', { exact: true });
  const subject = '听写学科名称';
  const submit = async (text, played) => {
    const submitted = page.waitForResponse(
      (r) => r.url().endsWith('/turns') && r.request().postDataJSON().action === 'answer',
    );
    await type(text);
    const response = await submitted;
    const view = await response.json();
    assert.equal(response.status(), 200, JSON.stringify(view.detail));
    assert.equal(response.request().postDataJSON().played_task, played ? view.task : undefined);
    return view;
  };
  const finish = async () => {
    await page.getByText('本次学习小结', { exact: true }).waitFor();
    await click('返回课程目录');
  };
  const listen = async () => {
    assert.equal(await completed.count(), 0);
    await playback.tap();
    await completed.waitFor({ timeout: 18000 });
    assert.ok(await player.evaluate((el) => el.paused));
  };
  await start('unit-1');
  await playback.tap();
  await button('暂停播放').tap();
  assert.equal(await completed.count(), 0);
  await quiz(0);
  await playback.tap();
  await page.waitForFunction(() => document.querySelector('.material audio')?.readyState >= 2);
  await player.evaluate((el) => {
    el.currentTime = el.duration - 0.15;
  });
  await page.waitForFunction(() => document.querySelector('.material audio')?.paused);
  assert.equal(await completed.count(), 0);
  await quiz(1);
  for (let i = 2; i < 5; i++) await quiz(i);
  await page.locator('.coach-ask summary').tap();
  await page.getByLabel('向悟空提问').fill('headphones 是什么意思？');
  await click('发送问题');
  await page.locator('.coach-clarification').waitFor();
  assert.match(await page.locator('.coach-clarification').innerText(), /耳机/);
  const answer = await submit('prepared', false);
  assert.equal(answer.outcome, 'independent');
  assert.equal(answer.extra_total, 0);
  await page.locator('.lesson-feedback.independent').waitFor();
  await shot('unrelated-question');
  await click('下一题');
  for (let i = 6; i < 10; i++) await quiz(i);
  await type('history');
  await button('再次提交').waitFor();
  await type('history');
  await page.locator('.lesson-example').waitFor();
  await click('下一题');
  await button('跳过加练').waitFor();
  assert.equal(await player.count(), 1);
  const text = await submit('math', false);
  assert.match(text.feedback, /文字/);
  assert.ok(text.learning.priorities.includes(subject));
  await page.locator('.lesson-summary').waitFor();
  await shot('text-only');
  await finish();

  await start('unit-1');
  await listen();
  await quiz(0);
  assert.equal(await completed.count(), 0);
  for (let i = 1; i < 10; i++) await quiz(i);
  const repeated = await submit('math', false);
  assert.ok(!repeated.learning.mastered.includes(subject));
  assert.equal(repeated.extra_total, 1);
  // The original can still be replayed for review. Playback after grading
  // cannot change this answer or supply evidence for the following task.
  await button('下一题').waitFor();
  assert.equal(await page.locator('.playback-note').count(), 0);
  await playback.tap();
  await button('暂停播放').waitFor();
  await page.waitForFunction(() => document.querySelector('.material audio')?.paused);
  assert.equal(await completed.count(), 0);
  await click('下一题');
  await button('跳过加练').waitFor();
  await listen();
  await page.setViewportSize({ width: 768, height: 1024 });
  await shot('heard-dialogue');
  const heard = await submit('math', true);
  assert.ok(!heard.learning.mastered.includes(subject));
  await finish();

  await page.setViewportSize({ width: 1194, height: 834 });
  await start('unit-1');
  for (let i = 0; i < 10; i++) await quiz(i);
  await listen();
  const verified = await submit('math', true);
  assert.ok(verified.learning.mastered.includes(subject));
  assert.equal(verified.mandatory_done, 11);
  assert.equal(verified.extra_total, 0);
  await finish();
  await start('unit-1');
  for (let i = 0; i < 5; i++) await quiz(i);
  await playback.tap();
  await page.waitForFunction(() => document.querySelector('.material audio')?.ended);
  await page.reload();
  await page.getByText(/已播放答案线索/).waitFor();
  const helped = await submit('prepared', true);
  assert.equal(helped.outcome, 'assisted');
  assert.equal(helped.extra_total, 1);
  await click('下一题');
  await button('换一题').waitFor();
  const sentence = await page.locator('.source-text').innerText();
  for (let i = 0; i < 3; i++) await click('给我提示');
  await page.getByText(/过去式 prepared/).first().waitFor();
  for (let i = 0; i < 4; i++) {
    const prior = await page.locator('.source-text').innerText();
    await click('换一题');
    await page.getByText(prior, { exact: true }).waitFor({ state: 'hidden' });
  }
  assert.equal(await page.locator('.source-text').innerText(), sentence);
  assert.equal((await submit('prepared', false)).outcome, 'assisted');
  await page.locator('.lesson-feedback.assisted').waitFor();
  await click('暂停');
  await click('返回课程目录');
  console.log(
    'PASS unrelated interruption, partial/seek/text-only excluded, two independent local-audio retests across lessons',
  );
};
