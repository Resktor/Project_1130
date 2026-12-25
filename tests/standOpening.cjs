const {chromium}=require("playwright"), assert=require("node:assert/strict");
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try {
 const p=await b.newPage();p.setDefaultTimeout(5000);
 const choices=[];let ready=false;
 await p.route("**/api/social/robot/**",async r=>{
   const req=r.request(), cue=new URL(req.url()).pathname.split("/").pop();
   if(cue==="arm_hello"){choices.push("wave");return r.fulfill({json:{finished:["arm_hello"]}})}
   if(cue==="connect"&&ready)return r.fulfill({json:{state:"connected",transport:"Wi-Fi",motionPaused:false}});
   if(cue==="connect")return r.fulfill({json:{transport:"Wi-Fi",motionPaused:true,poseIssue:"等待悟空站稳"}});
   if(cue.startsWith("teach-clue_")){
     assert.equal(req.headers()["x-writing-feedback"],"reader");
     return r.fulfill({json:{finished:["blink","headphones"]}});
   }
   if(cue==="read_task"){choices.push("task");return r.fulfill({json:{finished:["headphones"]}})}
   if(cue==="start"){choices.push("voice");return r.fulfill({json:{finished:["headphones"]}})}
   if(cue!=="teach-start")return r.abort();
   const choice=req.headers()["x-opening-choice"];
   choices.push(choice||"ask");
   if(!choice)return r.fulfill({json:{state:"confirm_stand",openingToken:"test"}});
   assert.equal(req.headers()["x-opening-token"],"test");
   if(choices.filter(x=>x==="stand").length===2)
     return r.fulfill({json:{motionPaused:true,poseIssue:"腰部偏离中位，已暂停手势",finished:["smile","headphones"]}});
   return r.fulfill({json:choice==="stand"?{finished:["arm_hello","smile","headphones"]}:{motionPaused:true,poseIssue:"本次坐姿开课",finished:["smile","headphones"]}});
 });
 await p.goto("http://127.0.0.1:5173/?unit=unit-3");
 const click=name=>p.getByRole("button",{name,exact:true}).click();
 await p.locator(".lessonOpening").getByText(/你来说想法/).waitFor();
 await p.locator(".lessonOpening").getByText(/先来填四个空/).waitFor();
 assert.deepEqual(await p.locator(".readingFields input").evaluateAll(inputs=>inputs.map(el=>el.getAttribute("aria-label"))),["主题","对象","讨论范围","全文篇幅"]);
 await p.getByLabel("全文篇幅",{exact:true}).focus();
 await p.locator(".readingClue:visible").filter({hasText:"at least"}).waitFor();
 await click("连接悟空");
 await click("请悟空开课");
 const modal=p.getByRole("dialog",{name:"让悟空站起来问好吗？"});
 await modal.waitFor();
 await modal.getByRole("button",{name:"取消"}).click();
 await p.getByText(/已取消开课/).waitFor();
 await click("请悟空开课");
 await click("保持原姿势开课");
 await p.getByText(/本次坐姿开课/).waitFor();
 await click("重新开始");await click("确认重新开始");
 await click("确认安全，起立开课");
 await p.getByText(/挥手致意并回位/).waitFor();
 await click("重新开始");await click("确认重新开始");
 await click("确认安全，起立开课");
 await p.getByText(/微笑、蓝牙耳机 · 腰部偏离中位/).waitFor();
 await click("重听开课提示");
 await p.getByText(/已完成 · 蓝牙耳机/).waitFor();
 await Promise.all([p.waitForResponse(r=>r.url().includes("/robot/read_task?")),click("听审题提示")]);
 assert.deepEqual(choices,["ask","ask","skip","ask","stand","ask","stand","voice","task"]);
 await click("检查挥手条件");
 await p.getByText("等待悟空站稳",{exact:true}).waitFor();
 assert.equal(await p.getByText("确认安全，挥手一次").count(),0);
 ready=true;
 await click("检查挥手条件");
 await p.getByText(/站姿检查通过/).waitFor();
 assert(!choices.includes("wave"));
 await click("确认安全，挥手一次");
 await p.getByText(/挥手致意并回位/).waitFor();
 assert.equal(choices.filter(x=>x==="wave").length,1);
 for (const [n,key] of ["topic","people","scope","length"].entries()) {
   await Promise.all([p.waitForResponse(r=>r.url().includes("/robot/teach-clue_"+key+"?")),click("听第"+(n+1)+"空提示")]);
 }
 console.log("PASS opening confirmation, cancel, skip, restart, stand once (mock)");
 }finally{await b.close()}
})();
