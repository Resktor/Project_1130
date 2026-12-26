// Opt-in camera, real time in tablet. No external API requests, images or hardware actions saved.
const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
if (process.env.WUKONG_USB_TEST !== "1")
  throw Error("Set WUKONG_USB_TEST=1 for USB test");
(async () => {
  const b = await chromium.launch({ channel: "chrome" });
  try {
    const p = await b.newPage();
    await p.addInitScript(() => {
      sessionStorage.setItem("writing.model", "on");
      localStorage.setItem("writing.social.v1", JSON.stringify({ step: 1 }));
    });
    let pose = 0,
      voice = 0;
    await p.route("**/api/social/vision/judge", (r) => {
      const payload = r.request().postDataJSON();
      assert.ok(!("learning" in payload));
      pose++;
      return r.fulfill({
        json: { decision: "wait", checked:true, source: "model", model: "fixture" },
      });
    });
    await p.route("**/api/social/guidance", (r) =>
      r.fulfill({
        json: {
          action: "resume",
          source: "model",
          model: "fixture",
          feedback: "写清了线上行为。",
        },
      }),
    );
    await p.route("**/api/social/robot/*offer**",r=>r.fulfill({json:{finished:["headphones"]}}));
    await p.goto("http://127.0.0.1:5173/tablet.html?unit=unit-3");
    const f = p.frameLocator("iframe");
    await f.getByRole("button", { name: "连接悟空", exact: true }).click();
    await f.getByRole("button", { name: "断开悟空" }).waitFor();
    const t = Date.now();
    let calls = [],
      ok = 0;
    p.on("request", (r) => {
      if (r.url().endsWith("/vision/frame")) calls.push(Date.now() - t);
      if (r.url().includes("/robot/")) voice++;
    });
    p.on("response", (r) => {
      if (r.url().endsWith("/vision/frame") && r.ok()) ok++;
    });
    await f
      .locator("textarea")
      .nth(1)
      .fill("我们经常在群里聊近况，关系更亲近了。");
    await f.getByText("这部分写对了").waitFor({ timeout: 8000 });
    const popup = f.getByRole("dialog", { name: "悟空摄像头观察" });
    await popup.locator("canvas").waitFor({ timeout: 24000 });
    await popup.getByText(/帧/).first().waitFor({ timeout: 14000 });
    await popup
      .getByText("悟空观察结果", { exact: true })
      .waitFor({ timeout: 22000 });
    await popup.getByText(/暂无需要帮助|不作姿态判断|继续等待/).waitFor({ timeout: 4000 });
    console.log({
      ok,
      first: calls[0],
      last: calls.at(-1),
      pose,
      voice,
      status: await popup.innerText(),
    });
    assert.ok(
      ok > 1 && calls[0] >= 20000 && calls.at(-1) < 39000 && voice === (await popup.getByRole("button",{name:"需要帮助"}).count()),
    );
    await popup.getByText("关闭").click();
    await popup.waitFor({ state: "hidden" });
  } finally {
    await b.close();
  }
})();
