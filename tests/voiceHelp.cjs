const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{
 for(const camera of [false,true])for(const choice of ["yes","no","unknown"]){
 const p=await b.newPage();
 p.setDefaultTimeout(6000);await p.clock.install();
 await p.addInitScript(()=>{
  sessionStorage.setItem("writing.model","on");
  localStorage.setItem("writing.social.v1",JSON.stringify({step:1}));
 });
 let frames=0,questions=0,replies=0,helps=0;
 await p.route("**/api/social/vision/frame",r=>{frames++;return r.fulfill({status:503})});
 await p.route("**/api/social/robot/**",r=>{
   if(r.request().url().includes("teach-offer"))questions++;
   return r.fulfill({json:{transport:"fixture",finished:["offer"],channels:{voice:"offer"},helpTicket:"one"}});
 });
 await p.route("**/api/social/help-voice",r=>{
   assert.equal(r.request().headers()["x-help-ticket"],"one");
   assert.equal(questions,1);replies++;return r.fulfill({json:{choice}});
 });
 await p.route("**/api/social/guidance",r=>{helps++;return r.fulfill({json:{source:"model",model:"test",action:"ask",feedback:"一起想想。",question:"他们分享了什么？"}})});
 await p.goto("http://127.0.0.1:5173/tablet.html?unit=unit-3");
 const f=p.frameLocator("iframe"),field=f.locator("textarea").first();
 await f.getByRole("button",{name:"连接悟空",exact:true}).click();
 await f.getByRole("button",{name:"断开悟空",exact:true}).waitFor();
 await field.focus();
 if(!camera){await field.fill("小雨发照片");for(let i=0;i<3;i++)await field.press("Backspace")}
 const heard=p.waitForResponse(r=>r.url().includes("/help-voice"));
 await p.clock.fastForward(camera?20100:1700);
 await heard;
 if(choice==="yes")await f.getByText("他们分享了什么？",{exact:true}).waitFor();
 if(choice==="no")await f.locator(".posePopup").waitFor({state:"hidden"});
 if(choice==="unknown")await f.getByText(/没听清，可以点选/).waitFor();
 assert.equal(helps,choice==="yes"?1:0);assert.equal(replies,1);assert.equal(frames>0,camera);
 console.log("PASS",camera?"camera":"delete",choice);
 await p.close();
 }
 }finally{await b.close()}
})();
