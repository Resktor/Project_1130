// With local dev servers. Device and frame requests intercepted, no API key.
const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({ channel: "chrome" });
  try {
    for (const step of [1, 11, 0, 7]) {
      const p = await b.newPage();
      await p.clock.install();
      await p.addInitScript((step) => {
        sessionStorage.setItem("writing.model", "on");
        localStorage.setItem("writing.social.v1", JSON.stringify({ step }));
      }, step);
      let n = 0;
      await p.route("**/api/social/robot/**", (r) =>
        r.fulfill({ json: { transport: "fixture" } }),
      );
      await p.route("**/api/social/guidance", r=>r.fulfill({json:{
        action:"resume",source:"model",model:"fixture",feedback:"共同话题解释了联系。"
      }}));
      await require("./poseFixture.cjs")(p);
      const failFrame = (r) => {
        n++;
        return r.fulfill({ status: 503 });
      };
      await p.route("**/api/social/vision/frame", failFrame);
      const interventions = [];
      p.on("request", (r) => {
        if (/vision\/judge|teach-offer|social\/support/.test(r.url()))
          interventions.push(r.url());
      });
      await p.goto("http://127.0.0.1:5173/tablet.html?unit=unit-3");
      const f = p.frameLocator("iframe");
      await f.getByRole("button", { name: "连接悟空", exact: true }).click();
      await f.getByRole("button", { name: "断开悟空", exact: true }).waitFor();
      const field =
        step === 0
          ? f.getByLabel("主题", { exact: true })
          : f.locator("textarea").first();
      if (step === 1) {
        for (let i = 0; i < 2; i++) {
          await field.fill("This is");
          await field.fill("");
        }
        // Repeated erasure offers help directly, without camera or model access.
        const offer = p.waitForRequest(r => r.url().includes("/robot/teach-offer?"));
        await p.clock.fastForward(1700);
        const popup = f.getByRole("dialog", { name: "悟空写作帮助" });
        await popup.getByText(/刚才你改了几次/).waitFor();
        await offer;
        assert.equal(await popup.locator("canvas,img").count(), 0);
        assert.equal(n, 0);
        assert.equal(interventions.length, 1);
        assert.match(interventions[0], /teach-offer/);
        await f.getByRole("button", { name: "我想自己写" }).click();
        await p.clock.fastForward(90000);
        assert.equal(n, 0);
        assert.equal(interventions.length, 1);
        await p.close();
        console.log("PASS declined help does not restart camera");
        continue;
      } else {
        await field.fill(step === 7 ? "These photos give us common topics to talk about and help us stay close." : "social media");
        if (step === 7) {
          await p.clock.fastForward(4200);
          await f.locator(".draftAssessment").waitFor({timeout:4000});
        }
        await p.clock.fastForward(13000);
      }
      await p.waitForTimeout(1200);
      console.log({ step, n });
      assert.equal(n, 0);
      // Even a completed draft starts observation after inactivity.
      await p.clock.fastForward(60000);
      await f.getByText(/取帧失败/).first().waitFor({timeout:5000});
      assert.equal(n, 3);
      await p.close();
    }
  } finally {
    await b.close();
  }
})();
