// Isolated tablet, real backend with local model fixture. No robot commands.
const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
const usb = process.env.WUKONG_USB_TEST === "1";
const seen = [];
const fixture = require("node:http").createServer(async (req, res) => {
  let body = "";
  for await (const c of req) body += c;
  const data = JSON.parse(JSON.parse(body).messages[1].content);
  seen.push(data);
  const reply =
    data.signal ? {decision:"check"} : data.intent === "review"
      ? data.draft.current === "我们更亲近了"
        ? { action: "resume", feedback: "写清了关系变化" }
        : {
            action: "correct",
            feedback: "成绩和人际交流无关",
            question: "关系有什么变化？",
          }
      : data.learning
        ? { decision: "offer" }
        : data.intent === "phrases"
          ? { action: "phrases", feedback: "keep in touch · 保持联系" }
          : data.answer === "更亲近"
            ? { action: "resume", feedback: "把关系变化写进正文" }
            : {
                action: data.intent === "reply" ? "correct" : "ask",
                feedback: "想想交流的变化",
                question:
                  data.intent === "simplify"
                    ? "更近还是更远？"
                    : "关系有什么变化？",
              };
  res.end(
    JSON.stringify({
      choices: [{ message: { content: JSON.stringify(reply) } }],
    }),
  );
});
(async () => {
  await new Promise((r) => fixture.listen(0, "127.0.0.1", r));
  const b = await chromium.launch({ channel: "chrome" });
  try {
    for (const reason of usb
      ? ["erased"]
      : ["erased", "retry", "unanswered", "blank", "cancel", "review"]) {
      const p = await b.newPage();
      p.setDefaultTimeout(usb ? 34000 : 18000);
      p.on("pageerror", console.error);
      p.on("response", (r) => {
        if (r.status() >= 400 && !r.url().endsWith("frame"))
          console.log(r.url(), r.status());
      });
      await p.clock.install();
      await p.addInitScript(
        ({ step, port }) => {
          sessionStorage.setItem("writing.model", "on");
          localStorage.setItem(
            "writing.social.v1",
            JSON.stringify({
              step,
              texts: { 5: "Online groups bring friends closer." },
            }),
          );
          localStorage.setItem(
            "wukong_llm_config_v1",
            JSON.stringify({
              apiKey: "fixture",
              apiBaseUrl: "http://127.0.0.1:" + port + "/v1",
              model: "fixture",
            }),
          );
        },
        {
          step: reason === "blank" ? 8 : reason === "review" ? 1 : 7,
          port: fixture.address().port,
        },
      );
      await p.route("**/api/social/robot/**", (r) =>
        r.fulfill({ json: { transport: "fixture" } }),
      );
      let frames = 0;
      p.on("response", (r) => {
        if (r.url().endsWith("vision/frame")) frames++;
      });
      if (!usb) await require("./poseFixture.cjs")(p);
      let release;
      if (reason === "cancel")
        await p.route("**/api/social/vision/judge", async (r) => {
          await new Promise((resolve) => (release = resolve));
          await r.fulfill({ json: { source: "model", decision: "offer" } });
        });
      await p.goto("http://127.0.0.1:5173/tablet.html?unit=unit-3");
      const f = p.frameLocator("iframe"),
        btn = (name) => f.getByRole("button", { name, exact: true }),
        click = (name) => btn(name).click(),
        draft = f.locator("textarea").first(),
        answer = f.getByLabel("我的思路");
      await click("连接悟空");
      await f.getByRole("button", { name: "断开悟空", exact: true }).waitFor();
      async function reply(text) {
        await answer.fill(text);
        await click("发送给悟空");
        await f.getByText("模型回复 · fixture").waitFor();
      }
      if (reason === "review") {
        const effect = f.locator("textarea").nth(1);
        await effect.fill("我的成绩提高了");
        await p.clock.fastForward(4100);
        await f.getByText("成绩和人际交流无关").waitFor();
        assert.equal(seen.at(-1).draft.field, "交流变化");
        await click("回答这个问题");
        await answer.waitFor();
        await reply("更亲近");
        await btn("再给我英文表达").waitFor();
        await click("回到写作");
        await effect.fill("我们更亲近了");
        await p.clock.fastForward(4100);
        await f.getByText("写清了关系变化").waitFor();
        assert.equal(frames, 0);
        console.log("PASS draft correction, guided answer and recheck");
        await p.close();
        continue;
      }
      if (reason === "erased" || reason === "cancel") {
        if (reason === "cancel") await draft.focus(); else
        for (let i = 0; i < 2; i++) {
          await draft.fill("Because");
          await draft.fill("");
        }
        const started =
          reason === "cancel"
            ? p.waitForRequest((r) => r.url().endsWith("vision/judge"))
            : null;
        await p.clock.fastForward(started ? 20100 : 1700);
        if (started) {
          await started;
          await draft.fill("I am writing");
          release();
          await p.waitForTimeout(300);
          assert.equal(await btn("我想自己写").count(), 0);
          console.log("PASS cancel");
          await p.close();
          continue;
        }
      } else if (reason === "blank") {
        await draft.focus();
        await p.clock.fastForward(20100);
      } else {
        await draft.focus();
        await click("主动求助");
        await click("需要，帮我理思路");
        await f.getByText("关系有什么变化？", { exact: true }).waitFor();
        if (reason === "retry") {
          await reply("天气不错");
          await reply("考试成绩");
          await f.getByRole("timer").filter({hasText:"15 秒后悟空将取景"}).waitFor();
          await p.clock.fastForward(15100);
        } else {
          await f.getByRole("timer").filter({hasText:"20 秒后悟空将取景"}).waitFor();
          await p.clock.fastForward(20100);
        }
      }
      await btn("我想自己写").waitFor();
      if (reason === "erased") assert.equal(frames,0);
      else {
        assert.equal(seen.at(-1).learning.reason, reason);
        assert.ok(frames>0);
      }
      if (reason === "blank") {
        await click("给我英文表达");
        await f
          .getByText(/keep in touch/)
          .first()
          .waitFor();
      } else {
        const simple = reason !== "erased";
        await click(simple ? "需要，换个简单问法" : "需要帮助");
        await answer.waitFor();
        if (simple) {
          await f.getByText("更近还是更远？", { exact: true }).waitFor();
          assert.equal(seen.at(-1).intent, "simplify");
          assert.equal(seen.at(-1).history.length, reason === "retry" ? 2 : 0);
        }
        await reply("考试成绩");
        await f.getByText("再想一想", { exact: true }).waitFor();
        await reply("更亲近");
        await btn("再给我英文表达").waitFor();
        await click("再给我英文表达");
        await f
          .getByText(/keep in touch/)
          .first()
          .waitFor();
      }
      await click("回到写作");
      await f.getByText("写作提示", { exact: true }).waitFor();
      assert.ok(await draft.evaluate((el) => document.activeElement === el));
      console.log("PASS", reason, frames);
      await p.close();
    }
  } finally {
    await b.close();
    fixture.close();
    fixture.closeAllConnections();
  }
})();
