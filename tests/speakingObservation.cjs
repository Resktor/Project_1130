// Scripted time, real classroom state. No physical camera or device commands.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const simulateHands=process.env.SIMULATE_HANDS==='1';
 const b=await chromium.launch({channel:'chrome'});
 try {
  const p=await b.newPage({viewport:{width:1365,height:925}});
  p.setDefaultTimeout(5500);
  await p.clock.install();
  const png=await p.screenshot({clip:{x:0,y:0,width:10,height:10}}); // Blank fixture before navigation.
  const f=p.frameLocator('iframe'), btn=name=>f.getByRole('button',{name,exact:true});
  const field=f.getByLabel('志愿者英文回答');
  const mode=f.getByLabel('主动观察');
  let frames=0,offers=[],outputs=0;
  if(simulateHands){
    await p.route('**/assets/vision_bundle-*.js',r=>r.fulfill({contentType:'application/javascript',body:`
      const joints=Array.from({length:17},(_,i)=>({x:i%2?.3:.7,y:i>=15?.2:.6,visibility:1}));
      export const FilesetResolver={forVisionTasks:async()=>({})};
      export const PoseLandmarker={createFromOptions:async()=>({
        detectForVideo:()=>({landmarks:[joints]}),close(){}
      })};
    `}));
  }
  await p.route('**/api/social/vision/frame',r=>{
    frames++;
    if(!simulateHands)return r.fulfill({status:503});
    return r.fulfill({contentType:'image/png',body:png});
  });
  await p.route('**/api/speaking/agent/check',r=>r.fulfill({json:{model:'mock'}}));
  await p.route('**/api/speaking/sessions/*/input',r=>{
    const data=r.request().postDataJSON();
    if(data.type==='offer_help'){
      assert.ok(!data.text && !data.llmOverride);
      offers.push(data.trigger);
    }
    return r.continue();
  });
  await p.route('**/api/speaking/sessions/*/robot',async r=>{
    outputs++;
    const {studentId,version,directiveId,motionConfirmed}=r.request().postDataJSON();
    assert.equal(motionConfirmed,false);
    let v=version,state;
    for(const status of ['sent','running','completed']){
      const res=await p.request.post(r.request().url().replace(/robot$/,'input'),{data:{studentId,version:v,directiveId,type:'receipt',status}});
      assert.ok(res.ok());state=await res.json(); v=state.sessionVersion;
    }
    return r.fulfill({json:state});
  });
  await p.goto((process.env.LESSON_URL||'http://127.0.0.1:8000')+'/tablet.html?unit=unit-speaking-welcome');
  const start=async()=>{
    await btn('开始练习').click();
    await f.getByText('轮到你了',{exact:true}).waitFor();
    await field.focus();
  };
  await start();
  const wait=ms=>p.clock.fastForward(ms);
  await wait(10000);
  await f.getByText(/3 秒后悟空会询问/).waitFor();
  await field.fill('Could you');
  await wait(5000);
  assert.equal(offers.length,0);
  await wait(21000);
  await btn('让我再想想').waitFor();
  await p.screenshot({path:'output/playwright/offer.png'});
  assert.deepEqual(offers,['idle']);
  assert.equal(await field.inputValue(),'Could you');
  await btn('让我再想想').click();
  await f.getByText('轮到你了',{exact:true}).waitFor();
  await wait(90000);
  assert.equal(outputs,2);
  assert.equal(await field.inputValue(),'Could you');
  await btn('退出情境').click();
  await start();
  // Quiet mode now persists on the server. Advance the virtual clock only
  // after both the versioned reply and the controlled select have settled.
  const changeMode=async value=>{
    const reply=p.waitForResponse(r=>r.url().endsWith('/input') &&
      r.request().postDataJSON().type===(value==='off'?'quiet_on':'quiet_off'));
    await mode.selectOption(value);
    const response=await reply;
    assert.ok(response.ok());
    assert.equal((await response.json()).workshop.quiet,value==='off');
    await mode.locator('option[value="'+value+'"]:checked').waitFor({state:'attached'});
    await field.focus();
  };
  await changeMode('off');
  await wait(60000);
  assert.equal(outputs,3);
  await changeMode('activity');
  for(const phrase of ['Where do', 'Where', 'Where are', 'Where'])await field.fill(phrase);
  await wait(8200);
  await btn('给我提示').waitFor();
  assert.deepEqual(offers,['idle','edits']);
  assert.equal(await field.inputValue(),'Where');
  assert.equal(frames,0);
  await btn('退出情境').click();
  await start();
  p.once('dialog',d=>d.accept());
  await mode.selectOption('camera');
  await field.focus();
  await wait(10000);
  await f.getByText(/3 秒后观察举手/).waitFor();
  await field.fill('Hello');
  await wait(4000);
  assert.equal(frames,0);
  const frame=p.waitForRequest(req=>req.url().endsWith('/vision/frame'));
  await wait(22000);
  await frame;
  if(simulateHands){
    await btn('给我提示').waitFor({timeout:7500}).catch(async e=>{console.log('frames',frames,offers,await f.locator('.lesson-observe').innerText());throw e});
    assert.equal(offers.at(-1),'hands');
    assert.ok(frames>=5);
    assert.equal(outputs,6);
    console.log('PASS simulated hand raise, single proactive offer');
    return;
  }
  await f.getByText(/无法取景/).waitFor();
  assert.equal(frames,1);
  assert.equal(outputs,5);
  console.log('PASS idle, typing cancellation, decline, silence, edits, camera opt-in, failed camera');
 } finally { await b.close() }
})().catch(e=>{console.error(e);process.exitCode=1});