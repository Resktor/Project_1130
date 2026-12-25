// Offline UI contract only. Every device POST is intercepted, even on failure.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:950}});
    page.setDefaultTimeout(8000);
    const frame = page.frameLocator('iframe');
    const button = name => frame.getByRole('button',{name,exact:true});
    const sent = [];
    let finish;
    const pause = new Promise(resolve => {finish = resolve});
    await page.route('**/api/speaking/sessions/*/robot',async route => {
      const {studentId,version,directiveId,motionConfirmed} = route.request().postDataJSON();
      sent.push(motionConfirmed);
      if (sent.length === 1) await pause;
      let current = version;
      let state;
      for (const status of ['sent','running','completed']) {
        const response = await page.request.post(route.request().url().replace(/robot$/, 'input'), {
          data:{studentId,version:current,directiveId,type:'receipt',status}
        });
        assert.ok(response.ok());
        state = await response.json();
        current = state.sessionVersion;
      }
      await route.fulfill({json:state});
    });
    const requests=[];
    page.on('request', r=>{if(r.url().endsWith('/sessions')&&r.method()==='POST')requests.push(r.postDataJSON())});
    await page.route('**/api/speaking/agent/check',r=>r.fulfill({json:{model:'mock'}}));
    await page.route('**/api/speaking/sessions/*/microphone',r=>r.abort());
    await page.goto((process.env.LESSON_URL || 'http://127.0.0.1:5173')+'/tablet.html?unit=unit-speaking-welcome');
    await frame.getByLabel('展开悟空镜像面板').click();
    await frame.getByLabel('任务配置').selectOption('A');
    await button('收起').click();
    await frame.getByLabel(/演示提词/).check();
    page.once('dialog',d=>d.accept());
    await button('站姿互动').click();
    const restart=button('重新开始'),confirm=button('确认站稳并重开');
    await restart.click();
    const dialog = frame.getByRole('dialog', {name:'从第 1 轮重新开始？'});
    assert.ok(await dialog.getByRole('button', {name:'准备中…',exact:true}).isDisabled());
    assert.ok(await dialog.getByRole('status').isVisible());
    await button('取消').click();
    finish();
    const input=frame.getByLabel('志愿者英文回答');
    await button('填入例句').click();
    assert.match(await input.inputValue(),/Where would you like to go/);
    await input.fill('test');
    await frame.getByLabel('收音设备').selectOption('local');
    await restart.click();
    await button('取消').click();
    assert.equal(await input.inputValue(),'test');
    await restart.click();
    await confirm.click();
    await input.fill('next');
    assert.equal(await frame.getByLabel('收音设备').inputValue(),'local');
    await button('暂停后续动作').click();
    await restart.click();
    const restarted = page.waitForResponse(r=>r.url().endsWith('/robot') && r.ok());
    await button('确认重开').click();
    await (await restarted).finished();
    await frame.locator('.volunteer-answer input:enabled').waitFor();
    assert.equal(await input.inputValue(),'');
    assert.ok(requests.every(r=>r.demo===true));
    assert.deepEqual(sent,[true,true,false]);
    assert.deepEqual(requests.map(x=>[x.scenarioId,x.lesson]),Array(3).fill(['A','workshop']));
    await page.unrouteAll({behavior:'wait'});
    console.log('PASS restart, cancel, mic source, motion pause, busy guard');
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
