const {chromium}=require("playwright"), assert=require("node:assert/strict");
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{await Promise.all(["hands","wait","cancel"].map(async mode=>{
  const p=await b.newPage();p.setDefaultTimeout(11000);
  await p.clock.install();
  await p.addInitScript(()=>{

   localStorage.setItem("wukong_llm_config_v1",JSON.stringify({apiKey:"mock",model:"deepseek-flash"}));
  });
  let count=0, uploads=0, local=0;
  await require("./poseFixture.cjs")(p,()=>count++);
  await p.route("**/api/social/robot/**",r=>r.fulfill({json:{transport:"fixture",finished:["headphones"]}}));
  await p.route("**/api/social/vision/judge",r=>{local++;return r.abort()});
  await p.route("**/api/social/vision/snapshots",r=>{
    uploads++;
    const q=r.request(),body=q.postDataJSON();
    assert.equal(q.headers()["x-vision-mode"],"deepseek-images");
    assert.equal(body.images.length,3);
    for(const image of body.images)assert.ok(image.startsWith("/9j/"));
    return r.fulfill({json:{source:"images",scene:"desk",hands:mode==="hands"?["visible","raised","raised"]:["visible","raised","visible"],decision:mode==="hands"?"offer":"wait"}});
  });
  await p.goto("http://127.0.0.1:5173/tablet.html?vision=deepseek");
  const f=p.frameLocator("iframe");
  await f.getByRole("button",{name:"连接悟空",exact:true}).click();
  await f.getByRole("button",{name:"断开悟空",exact:true}).waitFor();
  const field=f.getByLabel("主题",{exact:true});
  await field.focus();await p.clock.fastForward(20100);
  await f.getByText(/已采集 1\/3/).waitFor();
  if(mode==="cancel"){
    await field.fill("test");await p.clock.fastForward(5500);
    assert.equal(uploads,0);assert.equal(count,1);
  }else{
    await f.getByText(/双手可见 → 双手举起/).waitFor();
    assert.equal(await f.locator(".posePopup img").count(),3);
    assert.equal(uploads,1);assert.equal(count,3);
    assert.equal(await f.getByRole("button",{name:"需要帮助",exact:true}).count(),mode==="hands"?1:0);
  }
  assert.equal(local,0);console.log("PASS",mode);await p.close();
 }))}finally{await b.close()}
})();
