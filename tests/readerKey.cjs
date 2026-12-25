// Offline device and model. A press must refer to this paragraph only.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try {
  const p=await b.newPage();
  p.setDefaultTimeout(6500);
  let press=12, questionCount=0;
  const device=[];
  await p.addInitScript(()=>{
    sessionStorage.setItem("writing.model","on");
    sessionStorage.setItem("writing.onlineVoice","1");
    localStorage.setItem("writing.social.v1",JSON.stringify({step:7,texts:{
      5:"Sharing helps friends stay close.",6:"We share photos every Sunday."
    }}));
  });
  await p.route("**/api/social/battery",r=>r.fulfill({json:{battery:null}}));
  await p.route("**/api/social/robot/**",r=>{
    device.push([r.request().headers()["x-writing-feedback"],r.request().postData()]);
    return r.fulfill({json:{transport:"fixture",finished:["blink"]}});
  });
  await p.route("**/api/social/reader-key",r=>r.fulfill({json:{session:"a",press,ageMs:125}}));
  await p.route("**/api/social/guidance",r=>{
    const {dialogue,answer}=r.request().postDataJSON();
    assert.equal(dialogue.draft.example,"We share photos every Sunday.");
    if (dialogue.intent==="reader") {
      questionCount++;
      return r.fulfill({json:{action:"ask",feedback:"我读到了每周分享照片。",question:"照片让你们多了什么话题？",model:"fixture"}});
    }
    assert.equal(dialogue.question,"照片让你们多了什么话题？");
    assert.equal(answer,"周末生活");
    return r.fulfill({json:{action:"resume",feedback:"把周末生活作为共同话题写进解释。",question:"",model:"fixture"}});
  });
  await p.goto(process.env.WRITING_TEST_URL || "http://127.0.0.1:5173/?unit=unit-3");
  const btn=name=>p.getByRole("button",{name,exact:true});
  await btn("连接悟空").click();
  await btn("启用胸键").click();
  await p.getByText(/轻按悟空胸键/).waitFor();
  assert.equal(questionCount,0);
  press++;
  await p.getByText("照片让你们多了什么话题？",{exact:true}).waitFor();
  await p.waitForTimeout(1250);
  assert.equal(questionCount,1);
  assert.equal(device[1][0],"chest");
  assert.equal(JSON.parse(device[1][1]).text,"照片让你们多了什么话题？");
  await p.getByLabel("我的思路").fill("周末生活");
  await btn("发送给悟空").click();
  await p.getByText("可以回到写作了").waitFor();
  await btn("回到写作").click();
  await btn("静默陪写").click();
  press++;
  await p.waitForTimeout(1300);
  assert.equal(questionCount,1);
  assert.equal(await p.locator("textarea").first().inputValue(),"");
  console.log("PASS new press only, draft context, spoken question, reply, silent mode");
 } finally { await b.close(); }
})();
