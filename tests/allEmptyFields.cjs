const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{
 const real=process.env.WUKONG_WIFI_TEST==="1";
 for(const step of real?[0]:[0,1,2,3,5,6,7,8,10,11]){
  const p=await b.newPage();
  p.setDefaultTimeout(6500);
  await p.clock.install();
  await p.addInitScript(step=>{
   sessionStorage.setItem("writing.model","on");
   localStorage.setItem("writing.social.v1",JSON.stringify({step, texts:{},stance:"positive"}));
  },step);
  await p.route("**/api/social/robot/**",r=>r.fulfill({json:{transport:"fixture",finished:[]}}));
  let n=0;
  if(real) p.on("response",r=>{if(r.url().endsWith("/vision/frame")&&r.ok())n++});
  else await require("./poseFixture.cjs")(p,()=>n++);
  await p.route("**/api/social/vision/judge",r=>r.fulfill({json:{source:"model",decision:"wait",checked:true}}));
  await p.goto("http://127.0.0.1:5173/?unit=unit-3");
  await p.getByRole("button",{name:"连接悟空",exact:true}).click();
  await p.getByRole("button",{name:"断开悟空",exact:true}).waitFor();
  const fields=p.locator("article .readingFields input,article textarea");
  assert.equal(await fields.count(),step===0?4:step===1?2:1);
  for(const f of await fields.all()){
   await f.focus();
   if(await f.inputValue()) await f.fill("");
   let before=n;
   const timer=p.getByRole("timer");
   await timer.filter({hasText:"20 秒后悟空将取景"}).waitFor();
   await p.clock.fastForward(10000);
   assert.match(await timer.innerText(),/10 秒后悟空将取景/);
   await p.clock.fastForward(9000);
   assert.match(await timer.innerText(),/1 秒后悟空将取景/);
   assert.equal(n,before);
   await p.clock.fastForward(1100);
   await p.locator(".posePopup canvas").waitFor();
   await p.waitForResponse(r=>r.url().endsWith("/vision/frame"));
   assert(n>before);
   if(real) await p.waitForFunction(()=>document.querySelector(".posePopup canvas")?.getContext("2d").getImageData(0,0,320,240).data.some((x,i)=>i%4!==3&&x>0));
   await f.blur();
   await p.locator(".posePopup canvas").waitFor({state:"detached"});
  }
  console.log("PASS",step+1,await fields.count());
  await p.close();
 }
 }finally{await b.close()}
})();
