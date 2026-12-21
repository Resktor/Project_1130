// Isolated browser speech fixture. Uses real session versions, no mic, model or robot.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',args:['--use-fake-device-for-media-stream']});
 try {
  const p=await browser.newPage({viewport:{width:1365,height:925}});
  p.setDefaultTimeout(5000);
  await p.clock.install();
  await p.addInitScript(()=>{
    window.tracks=[];
    Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async constraints=>{
      if (window.deny) throw new DOMException('denied','NotAllowedError');
      if (constraints.video) throw new Error('Unexpected video request');
      const track={active:true,stop(){this.active=false}};
      tracks.push(track);
      return {getTracks:()=>[track],getAudioTracks:()=>[track]};
    }});
    window.SpeechRecognition=class {
      start(track){window.r=this;this.track=track;this.onstart()}
      abort(){this.onend()}
      result(text,final=true,confidence=.96) {
        this.onresult({results:[{0:{transcript:text,confidence},isFinal:final}]});
      }
    };
  });
  const f=p.frameLocator('iframe'),btn=name=>f.getByRole('button',{name,exact:true});
  const field=f.getByLabel('志愿者英文回答');
  const run=fn=>field.evaluate(fn);
  const active=()=>run(()=>tracks.filter(t=>t.active).length);
  let inputs=[],outputs=0,state,expectMotion=false;
  await p.route('**/api/speaking/agent/check',r=>r.fulfill({json:{model:'mock'}}));
  await p.route('**/api/speaking/sessions/*/input',async r=>{
    const data=r.request().postDataJSON();
    if(data.type!=='ready')inputs.push(data);
    if(data.type==='accept_help')return r.fulfill({json:{...state,workshop:{...state.workshop,offer:null}}});
    return r.continue();
  });
  await p.route('**/api/speaking/sessions/*/robot',async r=>{
    if(outputs++)assert.equal(await active(),0);
    const {studentId,version,directiveId,motionConfirmed}=r.request().postDataJSON();
    assert.equal(motionConfirmed,expectMotion);
    let v=version;
    for(const status of ['sent','running','completed']){
      const res=await p.request.post(r.request().url().replace(/robot$/,'input'),{data:{studentId,version:v,directiveId,type:'receipt',status}});
      assert.ok(res.ok());state=await res.json(); v=state.sessionVersion;
    }
    return r.fulfill({json:state});
  });
  await p.goto((process.env.LESSON_URL||'http://127.0.0.1:8000')+'/tablet.html?unit=unit-speaking-welcome');
  const wait=ms=>p.clock.fastForward(ms);
  const listen=async()=>{
    await f.locator('.welcome-turn button:enabled').first().waitFor();
    await wait(600);
    await f.locator('.voice-input[data-listening=true]').waitFor();
    assert.equal(await active(),1);
  };
  assert.equal(await f.getByLabel('收音设备').inputValue(),'robot');
  let robotCalls=0;
  await p.route('**/api/speaking/sessions/*/microphone',r=>{robotCalls++;return r.fulfill({status:503})});
  await btn('语音开课').click();
  await f.getByText('轮到你了',{exact:true}).waitFor();
  await wait(800);
  await f.getByText(/悟空麦克风未连接/).waitFor();
  assert.equal(robotCalls,1);
  assert.equal(await run(()=>tracks.length),0);
  await btn('退出情境').click();
  await f.getByLabel('收音设备').selectOption('local');
  await btn('语音开课').click();
  await listen();
  await run(()=>r.result('Could you',false));
  await wait(26000);
  assert.equal(inputs.length,0);
  assert.equal(await field.inputValue(),'Could you');
  await run(()=>{window.old=r;r.result('Slow down, please');r.result('Slow down, please')});
  await wait(1500);
  await f.getByText('放慢语速',{exact:true}).waitFor();
  await listen();
  await run(()=>old.result('late callback'));
  assert.deepEqual(inputs.map(i=>i.text),['Slow down']);
  await wait(26000);
  await btn('让我再想想').waitFor();
  await listen();
  await run(()=>r.result('No, thanks.'));
  await wait(1500);
  await f.getByText('轮到你了',{exact:true}).waitFor();
  await listen();
  assert.deepEqual(inputs.map(i=>i.type),['asr_final','offer_help','dismiss_help']);
  await run(()=>r.result('unclear',true,.35));
  await wait(1500);
  assert.equal(await field.inputValue(),'unclear');
  assert.equal(await active(),0);
  await field.fill('');
  await run(()=>window.deny=true);
  await btn('开启语音').click();
  await wait(600);
  await f.getByText(/未获授权/).waitFor();
  await run(()=>window.deny=false);
  await btn('开启语音').click();
  await listen();
  await run(()=>r.result('I was speaking'));
  await field.fill('Typed instead');
  await wait(1800);
  assert.equal(await active(),0);
  assert.equal(inputs.length,3);
  await field.fill('');
  await listen();
  await run(()=>{r.result('never send this');window.dispatchEvent(new Event('blur'))});
  await wait(1800);
  assert.equal(await active(),0);
  assert.equal(inputs.length,3);
  await btn('退出情境').click();
  await btn('语音开课').click();
  await listen();
  await wait(26000);
  await btn('给我提示').waitFor();
  await listen();
  await run(()=>r.result('Yes please!'));
  await wait(1500);
  await f.getByText('轮到你了',{exact:true}).waitFor();
  assert.equal(inputs.at(-1).type,'accept_help');
  await btn('退出情境').click();
  await btn('开始练习').click();
  await field.waitFor();
  await wait(1000);
  assert.equal(await active(),0);
  await btn('退出情境').click();
  const before=outputs;
  p.once('dialog',d=>d.dismiss());
  await btn('语音＋动作').click();
  assert.equal(outputs,before);
  expectMotion=true;
  p.once('dialog',d=>d.accept());
  await btn('语音＋动作').click();
  await listen();
  assert.equal(outputs,before+1);
  await btn('暂停后续动作').click();
  expectMotion=false;
  await run(()=>r.result('Repeat'));
  await wait(1500);
  await f.getByText('再听一次',{exact:true}).waitFor();
  await listen();
  assert.equal(outputs,before+2);
  console.log('PASS turn-taking, no duplicate, idle pause, spoken yes/no, draft, denial, typing, blur, opt-in');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
