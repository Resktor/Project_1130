const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{await Promise.all(["look_away","away","posture_tilt"].map(async scenario=>{
 const p=await b.newPage();
 await p.clock.install();
 await p.addInitScript(()=>{
 sessionStorage.setItem("writing.model","on");
 localStorage.setItem("writing.social.v1",JSON.stringify({step:1}));
 });
 await require("./poseFixture.cjs")(p,undefined,scenario);
 const cues=[];
 await p.route("**/api/social/robot/**",r=>{cues.push(r.request().url().split("/robot/")[1].split("?")[0]);return r.fulfill({json:{transport:"fixture"}})});
 await p.route("**/api/social/guidance",r=>r.fulfill({json:{
   action:"ask",source:"model",model:"fixture",feedback:"回到刚才的经历。",question:"你和室友分享了什么？"
 }}));
 let payload;
 await p.route("**/api/social/vision/judge",r=>{payload=r.request().postDataJSON();return r.fulfill({json:{source:"model",decision:"remind"}})});
 await p.goto("http://127.0.0.1:5173/?unit=unit-3");
 await p.getByRole("button",{name:"连接悟空",exact:true}).click();
 await p.getByRole("button",{name:"断开悟空",exact:true}).waitFor();
 await p.locator("textarea").first().focus();
 await p.clock.fastForward(20100);
 await p.waitForResponse(r=>r.url().includes("robot/teach-"),{timeout:21000});
 assert.equal(payload.signal,scenario);
 assert.equal(payload.context,undefined);
 assert.deepEqual(cues.slice(1),["teach-"+(scenario==="away"?"look_away":scenario==="look_away"?"offer":scenario)]);
 assert.equal(await p.getByRole("button",{name:"需要",exact:true}).count(),0);
 if(scenario==="look_away"){
   await p.getByRole("button",{name:"需要帮助"}).click();
   await p.getByText("你和室友分享了什么？",{exact:true}).waitFor({timeout:5000});
   assert.equal(await p.locator(".posePopup").count(),0);
 }else assert.equal(await p.getByRole("button",{name:"需要帮助",exact:true}).count(),0);
 console.log("PASS reminder",scenario);await p.close();
 }))}finally{await b.close()}
})();
