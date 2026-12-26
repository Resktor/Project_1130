// Run against the writing dev server. USB opt-in, no external model calls.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const wifi = process.env.WUKONG_WIFI_TEST === "1";
const real = wifi || process.env.WUKONG_USB_TEST === "1";
(async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(8000);
    await page.clock.install();
    await page.addInitScript(() => {
      sessionStorage.setItem("writing.model", "on");
      localStorage.setItem("writing.social.v1", JSON.stringify({ step: 1 }));
    });
    let count = 0,
      ok = 0;
    const frame = "**/api/social/vision/frame";
    page.on("request", (r) => {
      if (r.url().endsWith("/vision/frame")) count++;
    });
    page.on("response", (r) => {
      if (r.url().endsWith("/vision/frame") && r.ok()) ok++;
    });
    await page.route("**/api/social/vision/judge", (r) =>
      r.fulfill({ json: { decision: "wait" } }),
    );
    if (!real) {
      await page.route("**/api/social/robot/connect**", (r) =>
        r.fulfill({ json: { transport: "fixture" } }),
      );
      await page.route("**/api/social/robot/teach-**", r =>
        r.fulfill({json:{state:"completed",finished:["headphones"]}}));
      await page.route(frame, (r) => r.fulfill({ status: 503 }));
    }
    await page.route("**/api/social/guidance",r=>r.fulfill({json:{
      action:"correct",source:"model",model:"fixture",feedback:"需要一件具体的事。",question:"你分享了什么？"
    }}));
    await page.route("**/api/social/robot/*offer**",r=>r.fulfill({json:{finished:["headphones"]}}));
    await page.goto("http://127.0.0.1:5173/?unit=unit-3");
    const link = page.waitForResponse(r => r.url().includes("/robot/connect"));
    await page.getByRole("button", { name: "连接悟空", exact: true }).click();
    await page.getByRole("button", { name: "断开悟空", exact: true }).waitFor();
    if (wifi) assert.equal((await (await link).json()).transport,"Wi-Fi");
    const field = page.locator("textarea").first();
    const advance = (ms) => page.clock.fastForward(ms);
    await advance(60000);
    await field.fill("test");
    await field.fill("");
    await advance(5000);
    await field.fill("test2");
    await field.blur();
    await advance(30000);
    await field.fill("test3");
    const waitForReview = async () => {
      await advance(4100);
      await page.locator(".draftAssessment").waitFor();
      // The vision timer defers while feedback is playing. Let the real network
      // response settle before advancing the fake clock past that boundary.
      if (!real) await page.getByRole("button", {name:"断开悟空", disabled:false}).waitFor();
    };
    await waitForReview();
    await advance(15000);
    assert.equal(count, 0);
    const next = () =>
      page.waitForResponse((r) => r.url().endsWith("/vision/frame"));
    const response = next();
    await advance(1100);
    await response;
    if (real) assert.ok(ok > 0);
    await page.locator(".posePopup canvas").waitFor();
    if (real) {
      // Require decoded, painted camera frames, not just a 200 response.
      await page.waitForFunction(() => {
        const c = document.querySelector(".posePopup canvas");
        return c && c.getContext("2d").getImageData(0, 0, c.width, c.height)
          .data.some((v, i) => i % 4 !== 3 && v > 0);
      });
      await next();
      assert.ok(ok >= 2);
    }
    await field.fill("test4");
    const before = count;
    await waitForReview();
    await advance(10000);
    assert.equal(count, before);
    await page.getByRole("timer").waitFor();
    const again = next();
    await advance(6000);
    await again;
    await advance(18500);
    await page.locator(".posePopup").waitFor();
    await page.locator(".visionActive").waitFor({ state: "detached" });
    const after = count;
    await advance(60000);
    assert.equal(count, after);
    console.log(
      { wifi, real, count, ok },
      "PASS standby, empty, blur, pause trigger, typing cancellation, timeout, no repeat",
    );
  } finally {
    await browser.close();
  }
})();
