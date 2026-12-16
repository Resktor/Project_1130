// Only fixture frames and local responses. Exercise the tablet's actual input events.
const {chromium}=require("playwright"), assert=require("node:assert/strict");
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try {
  for(const [step,accept] of [[0,true],[1,true],[1,false],[11,true]]){
   const p=await b.newPage();
   p.setDefaultTimeout(7000);
   await p.clock.install();
   await p.addInitScript(step=>{
    localStorage.setItem("writing.social.v1", JSON.stringify({step}));
    localStorage.setItem("wukong_llm_config_v1",JSON.stringify({apiKey:"mock",model:"deepseek-flash"}));
   },step);
   let frames=0, calls=[]; p.on("request",r=>calls.push(r.url()));
   await require("./poseFixture.cjs")(p,()=>frames++);
   await p.route("**/api/social/robot/**",r=>r.fulfill({json:{transport:"fixture",finished:[]}}));
   await p.route("**/api/social/guidance",r=>r.fulfill({json:{action:"resume",source:"model",model:"fixture",feedback:"写清楚了。"}}));
   await p.route("**/api/social/vision/snapshots",r=>r.abort());
   await p.goto("http://127.0.0.1:5173/tablet.html?vision=deepseek");
   const f=p.frameLocator("iframe");
   await f.getByRole("button",{name:"连接悟空",exact:true}).click();
   await f.getByRole("button",{name:"断开悟空",exact:true}).waitFor();
   const field=step===0?f.getByLabel("主题",{exact:true}):f.locator("textarea").first();
   await field.fill("我在学校");
   if(step===1){
     await field.press("End");
     for(let i=0;i<3;i++)await field.press("Backspace");
   }else{
     await field.fill("我在家里");
     await field.fill("我在公园");
   }
   const popup=f.getByRole("dialog",{name:"悟空写作帮助"});
   await p.clock.fastForward(1700);
   await popup.waitFor();
   await p.waitForTimeout(200);
   assert.equal(calls.filter(x=>x.includes("/robot/teach-offer?")).length,1);
   assert.equal(calls.filter(x=>x.includes("/vision/")).length,0);
   assert.equal(await popup.locator("canvas,img").count(),0);
   const text=await field.inputValue();
   await popup.getByText(accept?"需要帮助":"我想自己写",{exact:true}).click();
   if(accept && step===1) await f.locator("dialog.guidancePanel[open]").waitFor();
   else if(accept) await popup.getByText(/审题提示|修订提示/).waitFor();
   else {
     await popup.waitFor({state:"detached"});
     await p.clock.fastForward(25000);
     assert.equal(await f.locator("dialog.guidancePanel[open]").count(),0);
     assert.equal(calls.filter(x=>x.includes("/guidance")).length,0);
   }
   assert.equal(await field.inputValue(),text);
   assert.equal(frames,0);
   console.log("PASS no camera",step,accept);
   await p.close();
  }
 }finally{await b.close()}
})();
