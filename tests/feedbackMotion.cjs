// No hardware or remote model. Check that fresh feedback never becomes a bare replay.
const {chromium}=require("playwright"), assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try {
  const p=await browser.newPage();
  p.setDefaultTimeout(6000);
  await p.clock.install();
  await p.addInitScript(()=>{
   localStorage.setItem("writing.social.v1",JSON.stringify({step:1}));
   sessionStorage.setItem("writing.model","on");
  });
  const events=[];
  await p.route("**/api/social/robot/**",r=>{
   const url=new URL(r.request().url());
   events.push([url.pathname.split("/").pop(),r.request().headers()["x-writing-feedback"],url.searchParams.get("volume")]);
   return r.fulfill({json:{transport:"fixture",finished:["nod","smile"]}});
  });
  await p.route("**/api/social/guidance",r=>{
   const {dialogue,answer}=r.request().postDataJSON();
   const action=dialogue.intent==="reader"?"ask":answer==="保持联系"?"resume":"correct";
   return r.fulfill({json:{source:"model",model:"fixture",action,feedback:"看一看交流的变化。",question:action==="resume"?"":"有什么变化？"}});
  });
  await p.goto("http://127.0.0.1:5173/tablet.html?unit=unit-3");
  const f=p.frameLocator("iframe"), btn=name=>f.getByRole("button",{name,exact:true});
  await btn("连接悟空").click();
  await btn("断开悟空").waitFor();
  const draft=f.locator("article textarea").first();
  const sent=(cue)=>p.waitForResponse(r=>r.url().includes("/robot/"+cue+"?"));
  await draft.fill("小雨给小安发了照片。");
  await Promise.all([sent("teach-review_task"),p.clock.fastForward(4100)]);
  assert.deepEqual(events.at(-1).slice(0,2),["teach-review_task","draft"]);
  assert.ok(Number(events.at(-1)[2])>0);
  await Promise.all([sent("teach-story"),btn("问问读者").click()]);
  assert.equal(events.at(-1)[1],"question");
  for(const [text,cue] of [["天气","teach-review_task"],["保持联系","teach-pass_fixed"]]){
   await f.getByLabel("我的思路").fill(text);
   await Promise.all([sent(cue),btn("发送给悟空").click()]);
  }
  assert.equal(events.length,5);
  console.log("PASS",events);
 }finally{await browser.close()}
})();
