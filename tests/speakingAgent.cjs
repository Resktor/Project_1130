// Browser contract test. Mock the provider boundary and receipts; never contact a robot.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'chrome'});
 try{
 const p=await browser.newPage({viewport:{width:1350,height:960}});
 p.setDefaultTimeout(6500);
 const f=p.frameLocator('iframe'),btn=name=>f.getByRole('button',{name,exact:true});
 let session, fail=true, calls=0, attempts=0;
 await p.route('**/api/speaking/agent/check',route=>{
   const key=route.request().postDataJSON().apiKey;
   return route.fulfill(key==='test-credential'?{json:{model:'deepseek-flash'}}:{status:401,json:{detail:'DeepSeek 认证失败，请检查 API Key。'}});
 });
 await p.route('**/api/speaking/sessions/*/robot', async route=>{
    const {studentId,version,directiveId,motionConfirmed}=route.request().postDataJSON();
    assert.equal(motionConfirmed,false);
    assert.equal(route.request().postDataJSON().onlineVoice,true);
    let v=version;
    const outage = ++attempts === 1;
    for(const status of ['sent','running',outage?'failed':'completed']){
      const res=await p.request.post(route.request().url().replace(/robot$/,'input'),{data:{studentId,version:v,directiveId,type:'receipt',status}});
      assert.ok(res.ok());session=await res.json(); v=session.sessionVersion;
    }
    if(outage)session.currentDirective.device={error:'Ava 在线合成失败，尚未播报。'};
    return route.fulfill({json:session});
 });
 await p.route('**/api/speaking/sessions/*/input', route=>{
    const data=route.request().postDataJSON();
    if(data.type!=='asr_final')return route.continue();
    calls++;
    assert.equal(data.llmOverride.apiKey,'test-credential');
    assert.equal(data.text,'Where to?');
    if(fail){fail=false;return route.fulfill({status:503,json:{detail:'DeepSeek 暂时无法回应，进度已保留，请重试。'}});}
    return route.fulfill({json:{...session,engine:'model',currentDirective:{...session.currentDirective,
      agent:{action:'probe',model:'deepseek-flash',ms:260},feedback:{kind:'partial',note:'再补一句问候。'}}}});
 });
 await p.goto((process.env.LESSON_URL||'http://127.0.0.1:8000')+'/tablet.html?unit=unit-speaking-welcome');
 await btn('开始练习').click();
 await f.getByText(/DeepSeek 认证失败/).waitFor();
 assert.equal(session,undefined);
 await f.getByText('使用临时 API Key').click();
 await f.getByLabel('DeepSeek API Key').fill('test-credential');
 await btn('验证并使用').click();
 await f.getByText('已验证 · deepseek-flash').waitFor();
 await btn('开始练习').click();
 await f.getByRole('alert').filter({hasText:'Ava 在线合成失败'}).waitFor();
 assert.equal(attempts,1);
 await btn('重新播报').click();
 const input=f.getByLabel('志愿者英文回答');
 await input.fill('Where to?');
 await btn('发送回答').click();
 await f.getByText(/DeepSeek 暂时无法回应/).waitFor();
 assert.equal(session.workshop.agent,'deepseek');
 assert.equal(await input.inputValue(),'Where to?');
 assert.ok(!JSON.stringify(session).includes('test-credential'));
 await btn('发送回答').click();
 await f.getByTestId('tutor-status').filter({hasText:'DeepSeek · 追问'}).waitFor();
 assert.equal(calls,2);
 assert.equal(attempts,2);
 assert.equal(await input.inputValue(),'');
 console.log('PASS simulated authentication, draft retention, retry and tutor feedback');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
