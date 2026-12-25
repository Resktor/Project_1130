// Run with Playwright and Chrome against the development server. Hardware is opt-in.
const { chromium } = require("playwright"),
  assert = require("node:assert/strict"),
  fs = require("node:fs");
const wifi = process.env.WUKONG_WORKSHOP_WIFI === "1";
const real = wifi || process.env.WUKONG_USB_TEST === "1";
(async () => {
  const b = await chromium.launch({ channel: "chrome" });
  // Isolated model fixture for the reading step, no user key or cloud request.
  const fixture = require("node:http").createServer(async (req,res) => {
    let body="";
    for await (const chunk of req) body+=chunk;
    const {answers}=JSON.parse(JSON.parse(body).messages[1].content);
    const content=JSON.stringify({topic:"",people:"",scope:answers.scope==="人际交往"?"":{quote:"their social life",explanation:"social life 指社交生活，考试成绩属于学习表现。"},length:""});
    res.end(JSON.stringify({choices:[{message:{content}}]}));
  });
  await new Promise(resolve=>fixture.listen(0,"127.0.0.1",resolve));
  try {
    const p = await b.newPage({ viewport: { width: 1380, height: 950 } });
    const cues=[];
    let fail = "", pending = false;
    if (real) {
      // A physical run requires an already standing robot. Never issue a recovery.
      await p.route("**/api/social/robot/**", async route => {
        const id = new URL(route.request().url()).pathname.split("/").pop();
        if (fail || pending || id === "teach-offer") {
          fail ||= "unexpected " + id;
          return route.abort();
        }
        pending = true;
        try {
          const begin = Date.now();
          const reply = await route.fetch({timeout: 55000, maxRetries: 0});
          const result = await reply.json();
          const {state, channels, motions, poseIssue, armIssue} = result;
          console.log(id, Date.now()-begin, JSON.stringify({state, channels, motions, poseIssue, armIssue,transport:result.transport}));
          const valid = id === "connect"
            ? state === "connected" && result.transport === (wifi ? "Wi-Fi" : "USB")
            : state === "completed" && motions?.length && channels?.face && channels?.voice;
          if (!reply.ok() || !valid || result.motionPaused || result.deviceError ||
              result.armError || result.headError) fail = id;
          cues.push(id);
          await route.fulfill({response:reply});
        } catch (error) {
          fail = String(error);
          await route.abort();
        } finally {
          pending = false;
        }
      });
      await p.route("**/api/social/vision/**", route => route.abort());
      await p.route("**/api/social/help-voice", route => route.abort());
    }
    if(!real) await p.route("**/api/social/robot/**", r=>{
      cues.push(r.request().url().split("/robot/")[1].split("?")[0]);
      if (cues.at(-1)==="reading-passed") {
        assert.equal(r.request().headers()["x-writing-feedback"],"breakthrough");
        return r.fulfill({json:{state:"completed",finished:["nod","clever","headphones"],
          channels:{motion:"nod",face:"clever",voice:"headphones"}}});
      }
      return r.fulfill({json:{transport:"fixture",finished:["headphones"]}});
    });
    p.setDefaultTimeout(real ? 55000 : 9500);
    p.on("pageerror", console.error);
    p.on("response", async (r) => {
      if (r.status() >= 400) console.log(r.status(), r.url());

    });
    await p.goto("http://127.0.0.1:5173/tablet.html?unit=unit-3");
    const f = p.frameLocator("iframe"),
      button = (name) => f.getByRole("button", { name, exact: true }),
      click = async name => {
        if (fail) throw Error(fail);
        await button(name).click();
        if (real) {
          await p.waitForTimeout(400);
          while (pending) await p.waitForTimeout(100);
          if (fail) throw Error(fail);
        }
      };
    async function shot(name) {
      await p.waitForTimeout(150);
      fs.mkdirSync("output/playwright", {recursive:true});
      await p.screenshot({ path: "output/playwright/" + name + ".png" });
    }
    let connected=false;const done = async () => {
      if (connected && !(await f.locator("dialog[open]").count()))
        await f
          .getByRole("button", { name: "断开悟空", disabled: false })
          .waitFor();
    };
    const fill = async (name, text) =>
      f.getByLabel(name, { exact: true }).fill(text);
    const next = async (label) => {
      await click("继续 · " + label);
      await done();
    };
    if(real)await f.getByLabel("播报设备").selectOption("robot");
    await click("连接悟空");connected=true;await done();
    if(real){await click("请悟空开课");await done();}
    await click("模型配置");
    const settings=f.getByRole("dialog").locator("input");
    await settings.nth(0).fill("http://127.0.0.1:"+fixture.address().port+"/v1");
    await settings.nth(1).fill("fixture");
    await settings.nth(3).check();
    await click("保存配置");
    await f.getByRole("dialog").waitFor({state:"hidden"});
    await fill("主题","社交媒体");
    await fill("对象","university students");
    await fill("讨论范围","考试成绩");
    await fill("全文篇幅","100–150词");
    await click("提交给悟空检查");
    await f.getByText(/考试成绩属于学习表现/).waitFor();
    assert.deepEqual(await f.locator(".paper mark").allTextContents(),["their social life"]);
    assert.equal(await f.locator("#hint-scope strong").innerText(),"their social life");
    assert.equal(await f.getByLabel("讨论范围",{exact:true}).inputValue(),"考试成绩");
    assert.equal(await f.getByText("✓ 正确",{exact:true}).count(),3);
    await fill("讨论范围","人际交往");
    await fill("对象","students");
    await click("重新检查");
    await f.locator("#hint-people strong").waitFor();
    assert.deepEqual(await f.locator(".paper mark").allTextContents(),["college students"]);
    assert.equal(await f.getByText("✓ 正确",{exact:true}).count(),3);
    assert.equal(cues.includes("reading-passed"),false);
    await done();
    await fill("对象","university students");
    assert.equal(await f.locator(".paper mark").count(),0);
    await click("重新检查");
    await f.getByText("一次具体的经历",{exact:true}).waitFor();
    if (!real) await f.getByText("已完成 · 点头确认 · 机智表情 · 蓝牙耳机",{exact:true}).waitFor();
    await click("模型配置");
    await settings.nth(3).uncheck();
    await click("保存配置");
    await f.getByRole("dialog").waitFor({state:"hidden"});
    const t = f.locator("textarea");
    await t.first().fill("我和以前的室友每周日在微信群里分享照片。");
    await t.last().fill("我们更了解彼此的生活，毕业后也能保持联系。");
    await click("开始写中心句");
    await click("两面都有");
    await t
      .first()
      .fill(
        "Social media helps college students stay connected but can also reduce face-to-face conversations.",
      );
    await click("请悟空看看");
    await click("确认观点");
    await fill(
      "搭建开头",
      "Many college students use social media every day to share news with their friends.",
    );
    await next("拆解范例");
    await f.locator(".lessonBridge").getByText(/午餐邀请/).waitFor();
    assert.match(await f.locator(".lessonBridge q").innerText(), /Many college students/);
    await f.locator(".model button").nth(1).click();
    assert.equal(await f.locator(".model button p").count(),0);
    await click("检查分析");
    await f.locator(".model button").nth(1).getByText(/第 2 句是例证/).waitFor();
    await f
      .locator(".inlineNote")
      .getByText(/先区分/)
      .first()
      .waitFor();
    await f.locator(".model button").nth(2).click();
    assert.equal(await f.locator(".model button p").count(),0);
    await click("检查分析");
    await f.locator(".lessonBridge").getByText(/回到你的中心句/).waitFor();
    await fill(
      "提出论点",
      "Online groups help old friends stay close despite the distance.",
    );
    await next("给出例证");
    const ev =
      "For example, my former roommates and I share a photo in our group chat every Sunday.";
    await fill("给出例证", ev);
    await next("解释原因");
    await f.getByLabel("解释原因").waitFor();
    if (!real) {
      const attempt = async () => {
        await fill("解释原因", "This is");
        await fill("解释原因", "");
      };
      await attempt();
      await p.waitForTimeout(6250);
      assert.equal(await button("帮我理思路").count(), 0);
      await attempt();
      await click("主动求助");
      await button("帮我理思路").waitFor();
      await done();
      console.log("manual help available without camera");
      await click("帮我理思路");
      await done();
      await fill("我的思路", "我们分享了照片");
      await click("接着想");
      await f
        .getByRole("alert")
        .getByText(/发生了什么/)
        .waitFor();
      await done();
      await shot("correction");
      await fill("我的思路", "我们更了解彼此的生活，关系更亲近");
      await click("改好再试");
      await button("整理思路").waitFor();
      await done();
      await fill("我的思路", "关系会更亲近");
      await click("整理思路");
      await f.getByRole("alert").getByText(/想象/).waitFor();
      await done();
      await fill("我的思路", "我们会越来越疏远");
      await click("改好再试");
      await button("再给我英文表达").waitFor();
      await done();
      await shot("reasoning");
      await click("回到写作");
    }
    await fill("解释原因", ev);
    await next("独立成段");
    await f.locator(".inlineNote").getByText(/这句和前面很像/).waitFor();
    await done();
    await fill(
      "解释原因",
      "These small updates help us understand each other better and give us more to talk about.",
    );
    await next("独立成段");
    await fill(
      "独立成段",
      "However, phones can distract us from people nearby. For example, my friends often check their messages during dinner. As a result, we miss chances to listen to each other and discuss our problems.",
    );
    await next("回看方法");
    const roles=f.locator("article select");
    for(let i=0;i<3;i++) await roles.nth(i).selectOption(["Ex","Ev","P"][i]);
    await next("写结尾");
    await f.locator("#role-hint-2").waitFor();
    assert.equal(await f.locator(".roleIssue").count(),2);
    assert.match(await f.locator("#role-hint-2").innerText(),/As a result/);
    assert.equal(await roles.nth(1).inputValue(),"Ev");
    await roles.nth(0).selectOption("P");
    assert.equal(await f.locator(".roleIssue").count(),1);
    for (let i = 0; i < 3; i++)
      await f.locator("article select").nth(i).selectOption(["P", "Ev", "Ex"][i]);
    await next("写结尾");
    await fill(
      "写结尾",
      "Overall, students should stay in touch online but put their phones away when friends meet in person.",
    );
    await next("修订全文");
    await f.getByLabel("修订全文").waitFor();
    assert.equal((await t.inputValue()).split("\n\n").length, 4);
    await t.fill(
      (await t.inputValue()).replace("These small updates", "These weekly updates"),
    );
    await click("确认定稿");
    await f.getByText("我的议论文", { exact: true }).waitFor();
    await done();
    await shot("essay");
    await p.reload();
    await f.getByText("我的议论文", { exact: true }).waitFor();
    const [file] = await Promise.all([
      p.waitForEvent("download"),
      f.getByRole("link", {name:"导出全文",exact:true}).click(),
    ]);
    const content = fs.readFileSync(await file.path(), "utf8");
    assert.ok(
      content.includes("These weekly updates") && content.includes("These small updates"),
    );
    {
      console.log(cues);
      assert.deepEqual(cues.filter(id=>id==="reading-passed"||id.startsWith("teach-pass_")||id==="teach-finish").filter(id=>!["teach-pass_fixed","teach-pass_guide"].includes(id)),
        ["reading-passed",...["draft","ready","model","point","example","explain","solo","identify","ending","revise"].map(id=>"teach-pass_"+id),"teach-finish"]);
    }
    if (real) {
      while (pending) await p.waitForTimeout(100);
      assert.equal(fail, "");
      assert.deepEqual(cues.filter(id => id !== "connect"), [
        "teach-start","teach-scope","teach-people","reading-passed",
        ...["pass_draft","pass_ready","outline","pass_model","retry_model","pass_point",
            "pass_example","pass_explain","repeat_example","pass_solo","pass_identify",
            "label_fix","pass_ending","pass_revise","finish"].map(id=>"teach-"+id)
      ]);
    }
    console.log("four paragraphs, revision and export verified");
  } catch (e) {
    console.log(
      (
        await b
          .contexts()[0]
          .pages()[0]
          .frames()
          .at(-1)
          .locator("body")
          .innerText()
      ).slice(0, 850),
    );
    throw e;
  } finally {
    fixture.close();
    await b.close();
  }
})();
