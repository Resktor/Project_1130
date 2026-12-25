const { chromium } = require("playwright");
const assert = require("node:assert/strict");

(async () => {
  const b = await chromium.launch({ channel: "chrome" });
  try {
    const p = await b.newPage();
    p.setDefaultTimeout(5000);
    await p.clock.install();
    await p.addInitScript(() => {
      sessionStorage.setItem("writing.model", "on");
      localStorage.setItem("writing.social.v1", JSON.stringify({
        step: 7, texts: {5:"Sharing helps friends stay close.",6:"We share photos."},
      }));
    });
    let frames = 0;
    await p.route("**/api/social/robot/**", r => r.fulfill({json:{transport:"fixture"}}));
    await p.route("**/api/social/vision/frame", r => {
      frames++; return r.fulfill({status:503});
    });
    await p.route("**/api/social/guidance", r => {
      const {intent} = r.request().postDataJSON().dialogue;
      return r.fulfill({json:{source:"model", model:"fixture", action:"ask",
        feedback:"先把共同兴趣和交流联系起来。", question:intent==="start"?"有什么变化？":"",
        stop:intent==="reply"}});
    });
    await p.goto("http://127.0.0.1:5173/?unit=unit-3");
    const button = name => p.getByRole("button",{name,exact:true});
    await button("连接悟空").click();
    await button("断开悟空").waitFor();
    await p.locator("textarea").focus();
    await button("主动求助").click();
    await button("需要，帮我理思路").click();
    await p.getByLabel("我的思路").fill("发现共同兴趣");
    await button("发送给悟空").click();
    await p.getByText("写作提示",{exact:true}).waitFor();
    await p.clock.fastForward(60000);
    assert.equal(await p.getByRole("dialog").count(),0);
    assert.equal(frames,0);
    assert.ok(await p.locator("textarea").evaluate(el => el===document.activeElement));
    await button("再次求助").click();
    await button("需要，帮我理思路").waitFor();
    console.log("PASS focus restored, no repeat after 60s, manual help available");
  } finally {await b.close()}
})();
