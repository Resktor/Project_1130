// Run against local dev server with mock/simulated device, never a physical robot.
// Optional: CHROMIUM_PATH=/path/to/chromium, LESSON_URL=http://127.0.0.1:5173,
// LAYOUT_SCREENSHOTS=/tmp/wukong-layout
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const sizes = [[1920, 1080], [1366, 768], [1024, 768], [768, 1024]];
const units = [
  { id: 'unit-3', label: 'writing', root: '.writing', control: page => page.getByLabel('主题', { exact: true }) },
  { id: 'unit-speaking-welcome', label: 'speaking', root: '.welcome', control: page => page.locator('.welcome-desk').getByRole('button', { name: '开始练习', exact: true }) },
  { id: 'unit-1', label: 'listening', root: '.listening-shell', control: page => page.getByTestId('play-pause-btn') },
];
const origin = process.env.LESSON_URL || 'http://127.0.0.1:5173';
const screenshots = process.env.LAYOUT_SCREENSHOTS;
const closeEnough = (a, b) => Math.abs(a - b) <= 1;
if (screenshots) fs.mkdirSync(screenshots, { recursive: true });

function assertSeparate(a, b, message) {
  const overlapX = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x);
  const overlapY = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y);
  assert.ok(overlapX <= 1 || overlapY <= 1, message);
}

async function assertLayout(page, unit, width, height, open) {
  const mirror = page.getByTestId(open ? 'wukong-mirror-drawer' : 'wukong-mirror-drawer-toggle');
  const canvas = page.locator('.course-module-canvas');
  const key = `${unit.label}-${width}x${height}-${open ? 'open' : 'closed'}`;
  const canvasBox = await canvas.boundingBox();
  const mirrorBox = await mirror.boundingBox();
  assert.ok(canvasBox && mirrorBox, `${key}: canvas and mirror visible`);
  assertSeparate(canvasBox, mirrorBox, `${key}: mirror overlaps lesson region`);
  assert.ok(
    mirrorBox.x >= -1 && mirrorBox.y >= -1 &&
      mirrorBox.x + mirrorBox.width <= width + 1 && mirrorBox.y + mirrorBox.height <= height + 1,
    `${key}: mirror within viewport`,
  );
  const boxes = await page.evaluate((root) => {
    const regions = [
      document.documentElement,
      document.querySelector('.course-module-canvas'),
      document.querySelector(root),
      ...document.querySelectorAll('.writing .desk, .listening-shell main'),
    ];
    return regions.map(el => ({
      name: el.className || el.tagName, scroll: el.scrollWidth, client: el.clientWidth,
    }));
  }, unit.root);
  for (const box of boxes) {
    assert.ok(box.scroll <= box.client + 1, `${key}: horizontal overflow in ${box.name} (${box.scroll} > ${box.client})`);
  }
  const control = unit.control(page);
  await control.scrollIntoViewIfNeeded();
  // A representative control must remain hittable with the mirror expanded.
  // Trial click performs the accessibility / hit-target check without triggering a course action.
  await control.click({ trial: true });
  if (unit.label === 'writing') {
    await page.getByText('查看各步检查记录', { exact: true }).scrollIntoViewIfNeeded();
    const badge = page.getByText('写作检查', { exact: true });
    await badge.waitFor({ state: 'visible' });
    const label = await badge.evaluate(el => ({
      width: el.clientWidth, scroll: el.scrollWidth,
      height: el.getBoundingClientRect().height, line: parseFloat(getComputedStyle(el).lineHeight),
    }));
    assert.ok(
      label.scroll <= label.width + 1 && (Number.isNaN(label.line) || label.height <= label.line + 2),
      `${key}: writing badge wraps or clips`,
    );
  }
  if (unit.label === 'listening') {
    for (const id of ['audio-scrubber', 'view-mode-dynamic-btn', 'mode-continuous-btn']) {
      await page.getByTestId(id).click({ trial: true });
    }
    const clipped = await page.locator('.listening-shell header span').evaluateAll(spans =>
      spans.filter(el => el.clientWidth && el.scrollWidth > el.clientWidth + 1).map(el => el.textContent),
    );
    assert.deepEqual(clipped, [], `${key}: listening title clips`);
  }
  // Return to top for consistent screenshots; the manual scroll tests above
  // also exercise controls initially below the fold.
  await page.evaluate(() => {
    const canvas = document.querySelector('.course-module-canvas');
    canvas.scrollTop = 0;
    const inner = canvas.querySelector('.writing .desk, .listening-shell main');
    if (inner) inner.scrollTop = 0;
  });
  if (screenshots) await page.screenshot({ path: path.join(screenshots, key + '.png') });
  console.log('PASS', key, `canvas=${Math.round(canvasBox.width)}x${Math.round(canvasBox.height)}`);
  return canvasBox;
}

async function checkOpenMirror(page, unit, key) {
  if (unit.label === 'writing') {
    await page.getByTestId('debug-fill-step-btn').click();
    await page.getByRole('button', { name: '提交给悟空检查' }).click();
    const bridge = page.getByLabel('悟空带你进入下一步');
    await bridge.waitFor();
    // Check the automatic scroll position before a Playwright click can correct it.
    const visible = await bridge.evaluate(async el => {
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const header = document.querySelector('.writing > header').getBoundingClientRect();
      const canvas = document.querySelector('.course-module-canvas').getBoundingClientRect();
      const box = el.getBoundingClientRect();
      return box.top >= header.bottom - 1 && box.bottom <= canvas.bottom + 1;
    });
    assert.ok(visible, `${key}: writing transition hidden after submission`);
  } else if (unit.label === 'speaking') {
    await page.getByLabel(/手动回执模式/).check();
    await page.getByRole('button', { name: '演示 · 独立完成' }).click();
    const stop = page.getByRole('button', { name: '自动演示中 · 停止' });
    await stop.click();
    await stop.waitFor({ state: 'hidden' });
  } else if (unit.label === 'listening') {
    await page.getByTestId('toggle-dev-drawer-btn').click();
    const drawer = page.getByTestId('telemetry-drawer');
    const mirror = page.getByTestId('wukong-mirror-drawer');
    assertSeparate(await drawer.boundingBox(), await mirror.boundingBox(), `${key}: drawers overlap`);
    await drawer.getByTestId('demo-reset-cooldown').click({ trial: true });
    await page.getByTestId('play-pause-btn').click({ trial: true });
    await drawer.getByRole('button', { name: '关闭抽屉' }).click();
  }
}

(async () => {
  const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH, args: ['--no-sandbox'] } : { channel: 'chrome' });
  try {
    for (const [width, height] of sizes) {
      for (const unit of units) {
        const context = await browser.newContext({ viewport: { width, height } });
        try {
          const page = await context.newPage();
          page.setDefaultTimeout(15000);
          await page.route('**/api/wukong/status', route =>
            route.fulfill({ json: { connected: false, transport: 'virtual' } }),
          );
          if (unit.label === 'writing') {
            await page.addInitScript(() => localStorage.setItem('writing.volume', '0'));
          }
          await page.goto(origin + '/?unit=' + unit.id);
          const toggle = page.getByTestId('wukong-mirror-drawer-toggle');
          await toggle.waitFor();
          if (unit.label === 'writing') await page.getByText('查看各步检查记录', { exact: true }).click();
          const collapsedCanvas = await assertLayout(page, unit, width, height, false);
          await toggle.click();
          await assertLayout(page, unit, width, height, true);
          await checkOpenMirror(page, unit, `${unit.label}-${width}x${height}`);
          await page.getByTestId('wukong-mirror-drawer-close').click();
          await toggle.waitFor();
          const restored = await page.locator('.course-module-canvas').boundingBox();
          assert.ok(
            restored && closeEnough(restored.width, collapsedCanvas.width) &&
              closeEnough(restored.height, collapsedCanvas.height),
            `${unit.label}-${width}x${height}: closing mirror restores lesson size`,
          );
        } finally { await context.close(); }
      }
    }
    console.log('PASS 4 viewports × 3 courses × 2 mirror states, writing transition, demo stop and drawer controls.');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
