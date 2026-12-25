// A local provider exercises the same route used by the configured model.
const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
const seen = [];
const provider = require("node:http").createServer(async (req, res) => {
  let text = "";
  for await (const chunk of req) text += chunk;
  const payload = JSON.parse(JSON.parse(text).messages[1].content);
  seen.push(payload);
  const reply = payload.current.includes("exam")
    ? {
        kind: "topic",
        quote: "exam results",
        feedback: "考试成绩没有解释朋友之间的联系。",
        question: "照片给你们增加了什么话题？",
      }
    : payload.current.includes("network")
      ? {}
      : {
          kind: "pass",
          quote: "",
          feedback: "说明了分享照片如何加深联系。",
          bridge: "分享照片拉近了关系。第二段换个角度，试试写线下面对面的交流。",
          question: "",
        };
  res.end(
    JSON.stringify({
      choices: [{ message: { content: JSON.stringify(reply) } }],
    }),
  );
});
(async () => {
  await new Promise((r) => provider.listen(0, "127.0.0.1", r));
  const b = await chromium.launch({ channel: "chrome" });
  try {
    const p = await b.newPage();
    p.setDefaultTimeout(6000);
    await p.addInitScript((port) => {
      sessionStorage.setItem("writing.model", "on");
      localStorage.setItem(
        "wukong_llm_config_v1",
        JSON.stringify({
          apiKey: "fixture",
          apiBaseUrl: "http://127.0.0.1:" + port + "/v1",
          model: "fixture",
        }),
      );
      localStorage.setItem(
        "writing.social.v1",
        JSON.stringify({
          step: 7,
          sentence: "Social media helps students keep in touch.",
          texts: {
            5: "Groups keep friends together.",
            6: "We send photos on Sundays.",
          },
        }),
      );
    }, provider.address().port);
    const cues = [];
    await p.route("**/api/social/robot/**", (r) => {
      cues.push(r.request().url().split("/robot/")[1].split("?")[0]);
      return r.fulfill({
        json: { transport: "fixture", finished: ["headphones"] },
      });
    });
    await p.goto("http://127.0.0.1:5173/tablet.html?unit=unit-3");
    const f = p.frameLocator("iframe"),
      click = (name) => f.getByRole("button", { name, exact: true }).click();
    await click("连接悟空");
    await f.getByRole("button", { name: "断开悟空" }).waitFor();
    const field = f.getByLabel("解释原因", { exact: true }),
      submit = () => click("继续 · 独立成段");
    const wrong = "These photos improve my exam results.";
    await field.fill(wrong);
    await submit();
    await f.locator(".submissionReview").waitFor();
    assert.equal(
      await f.locator(".submissionReview mark").innerText(),
      "exam results",
    );
    assert.equal(await field.inputValue(), wrong);
    assert.equal(seen[0].context.example, "We send photos on Sundays.");
    await field.fill("Our network is important to me.");
    const failed = p.waitForResponse(r => r.url().endsWith("/api/agent/next-step"));
    await submit();
    assert.equal((await failed).status(), 502);
    await f
      .getByTestId("writing-card")
      .getByRole("alert")
      .filter({ hasText: /后端暂时出错.*草稿还在/ })
      .waitFor();
    assert.equal(await field.inputValue(), "Our network is important to me.");
    await field.fill(
      "These photos give us more to talk about and help us stay close.",
    );
    await submit();
    await f.getByLabel("独立成段", { exact: true }).waitFor();
    await f.getByText(/上一步通过/).waitFor();
    assert.equal(seen.at(-1).revision.previous, wrong);
    assert.equal(seen.at(-1).revision.attempts, 1);
    await f
      .locator(".lessonBridge")
      .getByText(/分享照片拉近了关系/)
      .waitFor();
    assert.deepEqual(cues, [
      "connect",
      "teach-review_topic",
      "teach-pass_solo",
    ]);
    console.log(
      "PASS off-topic feedback, quote, error retained, correct revision and robot cue",
    );
  } finally {
    await b.close();
    provider.close();
    provider.closeAllConnections();
  }
})();
