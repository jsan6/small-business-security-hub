// The pairing code stands on its own: someone once pasted the whole install command where only the code belonged.

import { after, before, test } from 'node:test'
import assert from 'node:assert/strict'
import { startBrowser, startSite } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser.stop())

test('the code can be copied alone, and the command keeps its own button', async () => {
  const site = await startSite()
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Device checks', 'aside')
    await page.click('Add a device')
    await page.shows('Copy only the code')
    await page.run(`{ window.copies = []; Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async (text) => { window.copies.push(text) } } }) }`)
    await page.click('Copy only the code')
    await page.click('Copy command')
    await page.until('both copies', async () => (await page.run<string[]>('window.copies')).length === 2)
    const [code, command] = await page.run<string[]>('window.copies')
    assert.equal(code, 'MADE-UP1')
    assert.ok(command.startsWith('curl ') && command.includes('--pair MADE-UP1'), command)
  } finally {
    await page.close()
    site.stop()
  }
})
