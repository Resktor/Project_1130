const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{await Promise.all(["side","inclined","shoulders","hands","brief","raised"].map(async scenario=>{
 const p=await b.newPage();
 await p.clock.install();
 await p.addInitScript(()=>{
   sessionStorage.setItem("writing.model","on");
   localStorage.setItem("wukong_llm_config_v1",JSON.stringify({apiKey:"mock-only",model:"deepseek-chat"}));
 });
 await require("./poseFixture.cjs")(p,undefined,scenario);
 const cues=[];
 await p.route("**/api/social/robot/**",r=>{cues.push(r.request().url().split("/robot/")[1].split("?")[0]);return r.fulfill({json:{transport:"fixture"}})});
 let payload;
 await p.route("**/api/social/vision/judge",r=>{payload=r.request().postDataJSON();return r.fulfill({json:{source:"model",decision:scenario==="raised"?"offer":"wait"}})});
 await p.goto("http://127.0.0.1:5173/?unit=unit-3");
 await p.getByRole("button",{name:"连接悟空",exact:true}).click();
 await p.getByRole("button",{name:"断开悟空",exact:true}).waitFor();
 const input=p.getByLabel("主题",{exact:true});
 await input.focus();
 await p.clock.fastForward(20100);
 const wait=async()=>p.locator(".posePopup").getByText(/继续等待/).waitFor({timeout:16000});
 if (scenario==="raised"){
   await p.locator(".posePopup").getByText("需要帮助",{exact:true}).waitFor({timeout:15000});
   assert.equal(payload.signal,"hands_up");
   assert.ok(payload.seconds>=3 && payload.raisedFrames>=5);
   assert.equal(payload.context,undefined);
   assert.deepEqual(cues,["connect","teach-offer"]);
   console.log("PASS raised");await p.close();return;
 }
 await wait();
 if (["hands","brief"].includes(scenario)){
   assert.ok(payload.bothHandFrames>0);
   assert.equal(payload.raisedFrames,0);
   assert.match(await p.locator(".posePopup").innerText(),/双手可见/);
 }
 assert.equal(payload.llmOverride.model,"deepseek-flash");
 assert.equal(payload.signal,"neutral");
 assert.equal(payload.evidenceMode,["side","hands","brief"].includes(scenario)?"face":scenario);
 assert.equal(await p.locator(".posePopup button.primary").count(),0);
 if(scenario==="side"){
   await p.locator(".posePopup button").click();
   await p.getByLabel("对象",{exact:true}).focus();
   await p.clock.fastForward(20100);
   await wait();
   assert.ok(payload.reused);
 }
 assert.deepEqual(cues,["connect"]);
 console.log("PASS",scenario,payload.reused); await p.close();
 }))}finally{await b.close()}
})();
