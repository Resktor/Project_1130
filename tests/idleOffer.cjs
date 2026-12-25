const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
const real = process.env.WUKONG_USB_TEST === "1";
(async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const p = await browser.newPage();
    p.setDefaultTimeout(real ? 30000 : 19000);
    await p.clock.install();
    await p.addInitScript(() => {
      localStorage.setItem("writing.social.v1", JSON.stringify({ step: 1 }));
      localStorage.setItem("writing.volume", "20");
      sessionStorage.setItem("writing.model", "on");
    });
    let calls = [],
      frames = 0,
      guidance = 0;
    p.on("request", (r) => {
      if (r.url().includes("/robot/")) calls.push(r.url().split("/robot/")[1]);
      if (r.url().includes("vision/frame")) frames++;
    });
    if (!real)
      await p.route("**/api/social/robot/**", (r) =>
        r.fulfill({ json: { transport: "fixture" } }),
      );
    await p.route("**/api/social/guidance", (r) => {
      guidance++;
      const req = r.request().postDataJSON();
      return r.fulfill({
        json:
          req.dialogue.intent === "start"
            ? {
                action: "ask",
                model: "fixture",
                feedback: "先想一个动作",
                question: "你分享了什么？",
              }
            : {
                action: "resume",
                model: "fixture",
                feedback: "可以把照片写进经历里。",
              },
      });
    });
    if(!real){
      await require("./poseFixture.cjs")(p);
      await p.route("**/api/social/vision/judge",r=>{
        assert.equal(r.request().postDataJSON().context.reason,"idle");
        return r.fulfill({json:{source:"model",decision:"offer",checked:true}});
      });
    }
    await p.goto("http://127.0.0.1:5173/tablet.html?unit=unit-3");
    const f = p.frameLocator("iframe"),
      button = (name) => f.getByRole("button", { name, exact: true }),
      field = f.locator("textarea").nth(1),
      yes = button("需要"),
      guide = f.getByRole("dialog", { name: "悟空写作引导" }),
      answer = f.getByLabel("我的思路");
    await button("连接悟空").click();
    await button("断开悟空").waitFor();
    assert.equal(await button("请悟空帮忙").count(), 0);
    await field.focus();
    await p.clock.fastForward(7000);
    await field.fill("我");
    await p.clock.fastForward(2200);
    assert.equal(await yes.count(), 0);
    await field.fill("");
    await field.blur();
    await p.clock.fastForward(26000);
    assert.equal(await yes.count(), 0);
    await button("静默陪写").click();
    await field.focus();
    await p.clock.fastForward(26000);
    assert.equal(await yes.count(), 0);
    await button("恢复动作与讲解").click();
    await field.focus();
    const receipt = p.waitForResponse((r) =>
      r.url().includes("/robot/teach-offer"),
    );
    await p.clock.fastForward(20100);
    await yes.waitFor();
    const offer = f.getByRole("dialog", { name: "悟空询问是否需要帮助" });
    assert.ok(
      await offer.evaluate((el) => {
        const r = el.getBoundingClientRect();
        return (
          Math.abs(r.top + r.height / 2 - innerHeight / 2) < 2 &&
          Math.abs(r.left + r.width / 2 - innerWidth / 2) < 2 &&
          r.bottom <= innerHeight
        );
      }),
    );
    assert.equal(await guide.count(), 0);
    assert.equal(guidance, 0);
    assert.ok(frames>0);
    const data = await (await receipt).json();
    console.log("offer", data);
    if (real) assert.ok(data.finished?.includes("headphones"));
    await yes.click();
    await guide.waitFor();
    await f.getByText("你分享了什么？").waitFor();
    assert.ok(await answer.evaluate((e) => e === document.activeElement));
    await answer.fill("我分享了照片");
    await button("发送给悟空").click();
    await button("再给我英文表达").waitFor();
    await button("回到写作").click();
    await guide.waitFor({ state: "hidden" });
    await p.waitForFunction(
      () =>
        document.querySelector("iframe").contentDocument.activeElement
          .tagName === "TEXTAREA",
    );
    assert.equal(await field.inputValue(), "");
    await p.clock.fastForward(55000);
    assert.equal(await yes.count(), 0);
    assert.equal(calls.filter((c) => c.startsWith("teach-offer")).length, 1);
    if (!real) {
      await field.fill("我");
      await field.fill("");
      await p.clock.fastForward(20100);
      await yes.waitFor();
      assert.equal(calls.filter(c=>c.startsWith("teach-offer")).length,2);
    }
    console.log(
      "PASS edit after returning rearms, silent, blur, input, audio before dialog, click, submit, resume, once",
    );
  } finally {
    await browser.close();
  }
})();
