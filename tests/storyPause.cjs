// Ordinary tablet entry, no query flags. Mock all sensors and model requests.
const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"chrome"});
 try {
  for (const enabled of [true,false]) {
   const p=await browser.newPage();
   p.setDefaultTimeout(5000);
   await p.clock.install();
   await p.addInitScript(enabled=>{
     localStorage.setItem("writing.social.v1",JSON.stringify({step:1}));
     if(enabled)sessionStorage.setItem("writing.model","on");
   },enabled);
   let frames=0;
   await require("./poseFixture.cjs")(p,()=>frames++);
   await p.route("**/api/social/robot/**",r=>r.fulfill({json:{transport:"fixture",finished:[]}}));
   await p.route("**/api/social/guidance",r=>r.fulfill({json:{action:"correct",source:"model",model:"fixture",feedback:"检查重复的内容。"}}));
   await p.route("**/api/social/vision/judge",r=>r.fulfill({json:{decision:"wait",checked:true,source:"model"}}));
   await p.goto("http://127.0.0.1:5173/tablet.html?unit=unit-3");
   const f=p.frameLocator("iframe");
   await f.getByRole("button",{name:"连接悟空",exact:true}).click();
   await f.getByRole("button",{name:"断开悟空",exact:true}).waitFor();
   const field=f.locator("article textarea").first();
   await field.click();
   for(const part of ["小雨和小安在不同的大学。每周日，小雨","小雨和小安","小雨和小安在不同的大学。每"])
     await p.keyboard.insertText(part);
   await p.clock.fastForward(6200);

   if(enabled){
     await f.locator(".posePopup").getByText(/重复输入/).waitFor();
     await f.locator(".posePopup canvas").waitFor();
     await p.waitForTimeout(400);
     assert.ok(frames>0);
     await field.press("End");
     await field.fill("小雨和小安在不同的大学。");
     await p.clock.fastForward(6200);
     assert.equal(await f.locator(".posePopup").count(),0);
     await p.clock.fastForward(14000);
     await f.locator(".posePopup").getByText(/20 秒/).waitFor();
   }else{
     await f.getByText(/模型陪写未启用/).first().waitFor();
     assert.equal(frames,0);
     await f.getByRole("button",{name:"打开模型配置"}).click();
     const enable = f.getByTestId("global-model-settings-dialog")
       .getByRole("checkbox",{name:/本标签页启用大模型/});
     await enable.waitFor();
     assert.equal(await enable.isChecked(),false);
     assert.equal(frames,0);
   }
   console.log("PASS", {enabled,frames});
   await p.close();
  }
 }finally{await browser.close()}
})();
