// Browser flow with real session state and intercepted output. No physical I/O.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const answers = [
 "Hello! Where are you heading today?", "Is it okay to take the stairs?", "Would you prefer to walk less or save time?",
 "You want a shorter step-free route to the Student Center.", "Go straight ahead to Central Plaza.",
 "The Library Terrace path has steps.", "Glass Hall and Market Ramp have no stairs.",
 "Market Ramp is in the middle.", "Glass Hall is ten seconds quicker than Market Ramp.",
 "Market Ramp is forty meters shorter than Glass Hall.", "Take Market Ramp for a shorter walk.",
 "No, it's the middle path via Market Ramp.", "Could you show me the way to the Student Center?",
 "Which route is step-free?", "How far is it?",
 "At Central Plaza, take the middle path via Market Ramp to the Student Center.",
 "Go through Glass Hall instead.", "It's an extra forty meters.",
 "From the gate, go to Central Plaza. Take the right path via Glass Hall to the Student Center.",
 "Yes, enjoy your day!"
];
(async()=>{
 const browser=await chromium.launch({channel:'chrome'});
 const p=await browser.newPage({viewport:{width:1440,height:950}});
 const f=p.frameLocator('iframe'), btn=name=>f.getByRole('button',{name,exact:true}),click=name=>btn(name).click();
 p.setDefaultTimeout(7000);
 const shots=process.env.WELCOME_SCREENSHOTS || 'output/lesson';
 fs.mkdirSync(shots,{recursive:true});
 const shot=k=>p.screenshot({path:shots+'/one-'+k+'.png'});
 let state;
 try{
   // Legacy deterministic workshop regression. Agent decisions are tested separately.
   await p.route('**/api/speaking/agent/check',route=>route.fulfill({json:{model:'test'}}));
   await p.route('**/api/speaking/sessions',route=>{
     const body=route.request().postDataJSON();
     return route.continue({postData:JSON.stringify({...body,agent:null})});
   });
   await p.route('**/api/speaking/sessions/*/robot',async route=>{
     const {studentId,version,directiveId,motionConfirmed}=route.request().postDataJSON();
     assert.equal(motionConfirmed,false);
     let v=version;
     for(const status of ['sent','running','completed']){
       const res=await p.request.post(route.request().url().replace(/robot$/,'input'),{data:{studentId,version:v,directiveId,type:'receipt',status}});
       assert.ok(res.ok()); state=await res.json();v=state.sessionVersion;
     }
     await route.fulfill({json:state});
   });
   const step=async action=>{
     const done=p.waitForResponse(r=>r.url().endsWith('/robot'));
     await action();await (await done).finished();await p.waitForTimeout(100);
   };
   const say=t=>step(async()=>{await f.getByLabel('志愿者英文回答').fill(t);await click('发送回答')});
   await p.goto((process.env.LESSON_URL||'http://127.0.0.1:8000')+'/tablet.html?unit=unit-speaking-welcome');
   await btn('完整课 · 约 10 分钟').waitFor();await shot('entry');
   await step(()=>click('开始练习'));
   await f.getByTestId('workshop-stage').waitFor();
   if (process.env.TEST_FOCUS) {
     const drill=f.getByTestId('focus-practice');
     await say('When do you want to go?');
     assert.equal(await drill.count(),0);
     await say('When do you want to go?');
     await drill.getByText('___ are you going? To the library.').waitFor();
     await drill.getByRole('button',{name:'Where',exact:true}).click();
     await drill.getByText(/答对了/).waitFor();
     await say(answers[0]);
     await drill.getByRole('button',{name:'When',exact:true}).click();
     await drill.getByText(/连续两题答对/).waitFor();
     assert.equal(state.workshop.index,1);
     await p.reload();
     await step(()=>click('开始练习'));
     await say(answers[0]);
     await drill.getByText(/标记为已掌握/).waitFor();
     assert.equal(state.workshop.focus.items.destination.status,'mastered');
     console.log('Cross-session focus practice passed');
     return;
   }
   await step(()=>click('慢一点'));
   assert.equal(state.currentDirective.speechRate,.78);
   for(const [i,text] of answers.entries()){
     let answer=text;
     if(i===3)await step(()=>click('重听'));
     if(i===5)await step(()=>click('给点提示'));
     if(i===7){
       await click('指向 Glass Hall');
       await f.locator('.lesson-point').filter({hasText:'玻璃连廊'}).waitFor();
       await say(text);assert.equal(state.workshop.index,7);
       await f.getByTestId('turn-feedback').filter({hasText:'再看看地图'}).waitFor();
       await shot('mapRetry');
       await click('指向 Market Ramp');
       await f.locator('.lesson-point').filter({hasText:'指对了'}).waitFor();
     }
     if(i===8){
       await say('Glass Hall is twenty seconds quicker than Market Ramp.');
       assert.equal(state.workshop.index,8);
       assert.equal(state.currentDirective.feedback.kind,'number');
       await shot('number');answer='Ten seconds.';
     }
     if(i===9){
       await say('Glass Hall is longer than Market Ramp.');
       assert.equal(state.currentDirective.feedback.kind,'partial');
       await shot('partial');answer='Forty meters.';
     }
     if(i===16)await click('指向 Glass Hall');
     if([0,7,8,12,16,18].includes(i))await shot(i);
     await say(answer);
     const fb=f.getByTestId('turn-feedback');
     await fb.filter({hasText:state.currentDirective.feedback.note}).waitFor();
     assert.equal(await fb.getAttribute('data-kind'),state.currentDirective.feedback.kind);
     assert.ok(state.workshop.answers[i]?.note,answer);
     console.log(i+1,state.workshop.key,state.currentDirective.feedback.kind,state.currentDirective.expression,state.currentDirective.gesture);
     assert.equal(state.workshop.answers.length,i+1,text);
   }
   assert.equal(state.confirmedRoute,'H');
   await f.getByTestId('speaking-feedback-stage').waitFor();await shot('finish');
   await f.locator('.lesson-review summary').click();assert.equal(await f.locator('.lesson-review p').count(),20);
   await click('返回入口');await click('快速练习');await step(()=>click('开始练习'));await f.getByTestId('speaking-map-stage').waitFor();
   console.log('PASS guided class, map taps, repair, roles, closure, review and quick mode');
 }catch(e){await shot('error');throw e}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
