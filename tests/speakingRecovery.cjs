// Real persistence, simulated service and device. No TTS, LLM, or physical output.
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const origin = process.env.LESSON_URL || 'http://127.0.0.1:8000';
    const p = await browser.newPage();
    p.setDefaultTimeout(8000);
    const f = p.frameLocator('iframe');
    const btn = (root,name) => root.getByRole('button',{name,exact:true});
    let claim, calls=0, creates=0;
    let unlock;
    const hold = new Promise(resolve=>{unlock=resolve});
    p.on('request',req=>{ if(req.url().endsWith('/sessions') && req.method()==='POST') creates++ });
    await p.route('**/api/speaking/agent/check', r=>r.fulfill({json:{model:'deepseek-flash'}}));
    async function receipt(info, status) {
      const response=await p.request.post(info.url,{data:{...info.data,type:'receipt',status}});
      assert.ok(response.ok());
      const current=await response.json();
      info.data.version=current.sessionVersion;
      return current;
    }
    await p.route('**/api/speaking/sessions/*/robot',async r=>{
      calls++;
      const {studentId,version,directiveId,motionConfirmed}=r.request().postDataJSON();
      const info={url:r.request().url().replace(/robot$/,'input'),data:{studentId,version,directiveId}};
      await receipt(info,'sent');
      await receipt(info,'running');
      if(calls===1){
        assert.equal(motionConfirmed,true);
        claim=info;
        await hold;
        return r.abort().catch(()=>{});
      }
      assert.equal(motionConfirmed,false);
      const current=await receipt(info,'completed');
      return r.fulfill({json:current});
    });
    await p.goto(origin+'/tablet.html?unit=unit-speaking-welcome');
    p.once('dialog',d=>d.accept());
    await btn(f,'站姿互动').click();
    for(let i=0;!claim && i<80;i++) await p.waitForTimeout(50);
    assert.ok(claim);
    await p.getByRole('link',{name:'正常窗口'}).click();
    await p.getByText('正在恢复课堂进度').waitFor();
    const saved=await receipt(claim,'completed');
    unlock();
    await p.getByTestId('workshop-stage').waitFor();
    await p.reload();
    await p.getByText('轮到你了',{exact:true}).waitFor();
    assert.equal(calls,1);
    assert.equal(creates,1);
    const bookmark=()=>p.evaluate(()=>sessionStorage.getItem('speaking.activeWorkshop'));
    assert.deepEqual(JSON.parse(await bookmark()),{id:saved.sessionId});
    // Leave a server-generated repeat unclaimed, as if navigation happened before dispatch.
    const normal=p.url();
    await p.goto('about:blank');
    const input=await p.request.post(claim.url,{headers:{Origin:origin,'X-Classroom':'speaking'},
      data:{studentId:claim.data.studentId,version:saved.sessionVersion,type:'asr_final',text:'slow down',speechId:'example'}});
    assert.ok(input.ok());
    assert.equal((await input.json()).currentDirective.status,'generated');
    await p.goto(normal);
    await btn(p,'继续播报本句').waitFor();
    assert.equal(calls,1);
    await btn(p,'继续播报本句').click();
    await p.getByText('轮到你了',{exact:true}).waitFor();
    assert.equal(calls,2);
    await btn(p,'退出情境').click();
    await btn(p,'开始练习').waitFor();
    assert.equal(await bookmark(),null);
    await p.reload();
    await btn(p,'开始练习').waitFor();
    assert.equal(creates,1);
    console.log('PASS in-flight switch, refresh, explicit unplayed line, motion reset and exit');
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
