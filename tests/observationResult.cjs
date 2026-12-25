// Real USB opt-in. Model and speech simulated.
const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
const real = process.env.WUKONG_USB_TEST === "1";
(async () => {
  const b = await chromium.launch({ channel: "chrome" });
  try {
    const p = await b.newPage({ hasTouch: true });
    p.setDefaultTimeout(12000);
    await p.clock.install();
    await p.addInitScript(() => {
      sessionStorage.setItem("writing.model", "on");
      localStorage.setItem("writing.social.v1", JSON.stringify({ step: 1 }));
    });
    if (!real) {
      await require("./poseFixture.cjs")(p);
      await p.route("**/api/social/robot/**", (r) =>
        r.fulfill({ json: { transport: "fixture" } }),
      );
    }
    let frames = 0,
      offers = 0;
    p.on("request", (r) => {
      if (r.url().endsWith("/vision/frame")) frames++;
      if (r.url().includes("/robot/teach-offer?")) offers++;
    });
    await p.route("**/api/social/vision/judge", (r) =>
      r.fulfill({
        json: { source: "model", model: "fixture", decision: "uncertain" },
      }),
    );
    await p.route("**/api/social/robot/teach-offer**", (r) =>
      r.fulfill({ json: { finished: ["tilt","blink","headphones"] } }),
    );
    await p.goto("http://127.0.0.1:5173/tablet.html?unit=unit-3");
    const f = p.frameLocator("iframe");
    await f.getByRole("button", { name: "连接悟空", exact: true }).click();
    await f.getByRole("button", { name: "断开悟空", exact: true }).waitFor();
    const t = f.locator("textarea").first();
    await t.focus();
    await p.clock.fastForward(20100);
    const popup = f.locator(".posePopup");
    await popup
      .getByRole("button", { name: "需要帮助", exact: true })
      .waitFor({ timeout: 24000 });
    const count = frames;
    assert.ok(count > 0);
    assert.equal(await popup.getByText(/再观察/).count(), 0);
    assert.equal(await popup.locator("canvas").count(), 0);
    console.log(real ? "USB" : "mock", count, await popup.innerText());
    await popup.getByText("我想自己写").tap();
    await p.clock.fastForward(100000);
    assert.equal(frames, count);
    assert.equal(offers, 1);
    await t.blur();
    await t.focus();
    await p.clock.fastForward(20100);
    await popup.getByRole("button",{name:"需要帮助",exact:true}).waitFor({timeout:24000});
    assert.ok(frames>count);
    assert.equal(offers,2);
    console.log("PASS one tilt per observation, no automatic retry, refocus rearms");
  } finally {
    await b.close();
  }
})();
