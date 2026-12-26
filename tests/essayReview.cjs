// Local mock provider, no real key or robot. Use the rehearsal's full-length drafts.
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path");
const source = fs.readFileSync(path.join(__dirname,"../frontend/public/rehearsal.html"),"utf8").split('id="s12"')[1].split('id="s13"')[0];
const drafts = Array.from(source.matchAll(/<span>(Many college students[^<]+)<\/span>/g), m=>m[1]);
assert.equal(drafts.length,3);
const seen = [];
const provider = require("node:http").createServer(async (req,res)=>{
  let body="";
  for await(const chunk of req) body+=chunk;
  const {messages}=JSON.parse(body);
  const data=JSON.parse(messages[1].content);
  seen.push(data);
  const repeat=data.current===drafts[1];
  const report={thesis:"开头提出两面影响。",argument1:"每周分享照片创造共同话题。",
    argument2:repeat?"第二个例子重复了保持联系。":"聚餐刷视频打断交谈。",
    coherence:repeat?"缺少负面影响。":"However 引出另一面。",ending:"建议放下手机。",language:"stay connected 表达自然。"};
  const reply={kind:repeat?"logic":"pass",feedback:repeat?"两个主体段重复。":"两种影响形成对照。",
    quote:repeat?"Online groups also help us stay close":"",question:repeat?"哪件事打断了当面交谈？":"",
    report,bridge:"联系与打扰形成对照。可以导出全文。"};
  res.end(JSON.stringify({choices:[{message:{content:JSON.stringify(reply)}}]}));
});
(async()=>{
  await new Promise(done=>provider.listen(0,"127.0.0.1",done));
  const browser=await chromium.launch({channel:"chrome"});
  try {
    const p=await browser.newPage();
    p.setDefaultTimeout(6000);
    await p.addInitScript(port=>{
      sessionStorage.setItem("writing.model","on");
      // Review the draft without waiting for the optional local audio narration.
      localStorage.setItem("writing.volume","0");
      if (!localStorage.getItem("writing.social.v1")) localStorage.setItem("writing.social.v1",JSON.stringify({step:11, texts:{11:""}}));
      localStorage.setItem("wukong_llm_config_v1",JSON.stringify({apiBaseUrl:"http://127.0.0.1:"+port+"/v1",apiKey:"fixture",model:"fixture"}));
    },provider.address().port);
    await p.route("**/api/social/robot/**",r=>r.fulfill({json:{finished:[]}}));
    await p.goto("http://127.0.0.1:5173/?unit=unit-3");
    const field=p.getByLabel("修订全文",{exact:true});
    for(const draft of drafts){
      await field.fill(draft);
      assert.equal(await p.locator(".essayReport").count(),0);
      await p.getByRole("button",{name:"确认定稿"}).click();
      await p.locator(".essayReport").waitFor();
      assert.equal(await p.locator(".essayReport dd").count(),6);
      assert.equal(seen.at(-1).current,draft);
      if(draft===drafts[0]) {
        assert.equal(seen.at(-1).format.paragraphs,1);
        await p.locator(".submissionReview").getByText(/四段/).first().waitFor();
      } else if(draft===drafts[1]){
        assert.equal(seen.at(-1).format.paragraphs,4);
        await p.locator(".submissionReview mark").waitFor();
        await p.locator(".essayReport").getByText(/重复/).waitFor();
      }
    }
    await p.getByText("我的议论文",{exact:true}).waitFor();
    await p.reload();
    await p.locator(".essayReport").getByText(/聚餐刷视频/).waitFor();
    assert.equal(seen.length,3);
    console.log("PASS",seen.map(x=>x.format));
  } finally {await browser.close(); provider.close();}
})().catch(e=>{console.error(e); process.exitCode=1});
