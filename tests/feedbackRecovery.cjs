const {chromium}=require("playwright"),assert=require("node:assert/strict");
const real=process.env.WUKONG_WIFI_TEST==="1";
(async()=>{
 const b=await chromium.launch({channel:"chrome"});
 try{
 const p=await b.newPage();p.setDefaultTimeout(real?55000:6000);
 await p.addInitScript(()=>{
  localStorage.setItem("writing.volume","12");
  if(!localStorage.getItem("writing.social.v1"))localStorage.setItem("writing.social.v1",JSON.stringify({
    step:4,transition:"旧的社团范例",sentence:"Social media helps college students keep in touch.",
    story:"我们在群里分享照片。",effect:"我们更了解彼此的生活。",texts:{3:"Many students use social media."}
  }));
 });
 const btn=name=>p.getByRole("button",{name,exact:true});
 const actions=[];
 if(!real){
  // This fixture exercises the disconnected headset path, not browser playback.
  await p.addInitScript(()=>localStorage.setItem("writing.output","bluetooth"));
  let ready=true;
  await p.route("**/api/social/output",r=>r.fulfill({json:{name:"test headset"}}));
  await p.route("**/api/social/robot/**",r=>{
    const u=new URL(r.request().url()),cue=u.pathname.split("/").pop();
    actions.push(cue);
    if(cue==="connect"&&!ready)return r.fulfill({status:503});
    if(cue==="teach-pass_point"){ready=false;return r.fulfill({json:{deviceError:true,finished:["headphones"]}})}
    if(cue==="pass_example"){assert.equal(u.searchParams.get("standalone"),"true");ready=true}
    return r.fulfill({json:{transport:"fixture",motionPaused:true,finished:cue==="connect"?undefined:["headphones"]}})
  });
 }
 await p.goto("http://127.0.0.1:5173/?unit=unit-3");
 await p.locator(".lessonBridge").getByText(/午餐邀请/).waitFor();
 await btn("连接悟空").click();
 await p.getByText(/已连接 · 关节动作已暂停/).waitFor();
 async function submit(label,expected){
  const [r]=await Promise.all([p.waitForResponse(r=>r.url().includes("/robot/"+expected+"?")),btn(label).click()]);
  const result=await r.json();console.log(expected,result);
  assert(result.finished.includes("headphones"));
  if(real)assert(result.motionPaused&&result.finished.some(x=>["clever","smile","blink"].includes(x)));
 }
 await p.locator(".model button").nth(2).click();
 await submit("检查分析","teach-pass_point");
 await p.locator(".lessonBridge").getByText(/我们更了解彼此/).waitFor();
 await p.getByLabel("提出论点",{exact:true}).fill("Online groups help old friends stay close despite the distance.");
 await submit("继续 · 给出例证",real?"teach-pass_example":"pass_example");
 await btn("断开悟空").waitFor();
 if(!real){
  await p.reload();await btn("断开悟空").waitFor();await btn("断开悟空").click();
  await p.reload();await btn("连接悟空").waitFor();
  assert.deepEqual(actions.filter(x=>x!=="connect"),["teach-pass_point","pass_example"]);
 }
 console.log("PASS",real?"Wi-Fi":"recovery",actions)
 }finally{await b.close()}
})()
