const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({ channel: "chrome" });
  try {
    for (const step of [1, 0, 11, 7]) {
      const p = await b.newPage();
      p.setDefaultTimeout(10000);
      await p.clock.install();
      await p.addInitScript((step) => {
        sessionStorage.setItem("writing.model", "on");
        localStorage.setItem("writing.social.v1", JSON.stringify({ step }));
      }, step);
      const calls = [];
      await p.route("**/api/social/robot/**", (r) => {
        calls.push(r.request().url().split("/robot/")[1].split("?")[0]);
        return r.fulfill({
          json: { transport: "fixture", finished: ["headphones"] },
        });
      });
      await require("./poseFixture.cjs")(p);
      await p.route("**/api/social/vision/frame", (r) =>
        r.fulfill({ status: 503 }),
      );
      await p.route("**/api/social/guidance", (r) =>
        r.fulfill({
          json: {
            action: "ask",
            source: "model",
            model: "fixture",
            question: "你们分享了什么？",
            feedback: "说一件事。",
          },
        }),
      );
      await p.goto("http://127.0.0.1:5173/tablet.html?unit=unit-3");
      const f = p.frameLocator("iframe");
      await f.getByRole("button", { name: "连接悟空", exact: true }).click();
      await f.getByRole("button", { name: "断开悟空", exact: true }).waitFor();
      const field =
        step === 0
          ? f.getByLabel("讨论范围", { exact: true })
          : f.locator("textarea").first();
      await field.fill("");
      await field.focus();
      await p.clock.fastForward(20100);
      const dialog = f.locator(".posePopup");
      await dialog.getByText("需要帮助", { exact: true }).waitFor();
      assert.deepEqual(calls, ["connect", "teach-offer"]);
      assert.equal(await dialog.locator("canvas").count(), 0);
      await dialog
        .getByText(step === 7 ? "我想自己写" : "需要帮助", { exact: true })
        .click();
      if (step === 1)
        await f.getByText("你们分享了什么？", { exact: true }).waitFor();
      if (step === 0) await dialog.getByText(/their 后面/).waitFor();
      if (step === 11) await dialog.getByText(/首段和结尾/).waitFor();
      if (step === 7) {
        await dialog.waitFor({ state: "hidden" });
        assert.ok(await field.evaluate((el) => document.activeElement === el));
      }
      console.log("PASS fallback", step);
      await p.close();
    }
  } finally {
    await b.close();
  }
})();
