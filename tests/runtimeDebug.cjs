// Use an isolated server, anonymous demo data and an ephemeral teacher account.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
;(async () => {
  const browser = await chromium.launch({channel:'chrome'})
  try {
    const page = await browser.newPage()
    const errors = []
    page.on('pageerror',error => errors.push(error.message))
    page.setDefaultTimeout(7000)
    await page.goto(process.env.LESSON_URL + '/api/v1/debug')
    await page.fill('#token', process.env.DEMO_TOKEN)
    await page.click('#create')
    await page.waitForFunction(() => document.querySelector('#state').textContent.includes('meet'))
    await page.fill('#answer', 'Hi! Where are you going?')
    await page.click('#send button')
    await page.waitForFunction(() => document.querySelectorAll('#timeline section').length > 20)
    await page.click('#controls button:nth-child(2)')
    await page.waitForFunction(() => document.querySelector('#state').textContent.includes('paused'))
    let writes = 0
    page.on('request', req => { if (req.method() !== 'GET') writes++ })
    await page.click('#replay')
    await page.waitForFunction(() => document.querySelectorAll('#timeline section').length === 3)
    assert.equal(writes, 0)
    assert.deepEqual(errors, [])
    console.log('PASS authenticated demo, input, SSE, pause and read-only replay')
  } finally { await browser.close() }
})()
