// "Is there a copy of your backups somewhere else?" in the bell: putting it
// away is a "yes", and it can wait a week.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startBrowser, startSite } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

test('the question is answered with “Yes, I copied it”, and others are still dismissed', async () => {
  const site = await startSite()
  const page = await browser.newPage()
  const title = 'Is there a copy of your backups somewhere else?'
  site.answers['/reminders'].items.push({
    key: 'backup-copy:2026-12', kind: 'backup_copy', severity: 'info', title, detail: 'If this computer breaks…', page: 'Account', on: null,
  })
  site.answers['POST /reminders/dismiss'] = null
  try {
    await page.open(site.url)
    await page.shows('Security Overview')
    await page.run(`document.querySelector('header button[aria-label*="eminder"]').click()`)
    await page.shows(title)
    assert.equal(await page.run(`[...document.querySelectorAll('button')].filter((b) => b.innerText.trim() === 'Yes, I copied it').length`), 1)
    assert.ok(await page.run<number>(`[...document.querySelectorAll('button')].filter((b) => b.innerText.trim() === 'Dismiss').length`) > 0)
    assert.equal(await page.run(`Boolean(document.querySelector('button[aria-label="Snooze for a week: ${title}"]'))`), true)
    await page.run(`{ const send = XMLHttpRequest.prototype.send; XMLHttpRequest.prototype.send = function (body) { window.body = body; send.call(this, body) } }`)
    await page.click(`Yes, I copied it: ${title}`)
    await page.until('the answer to be sent', () => page.run('Boolean(window.body)'))
    assert.deepEqual(JSON.parse(await page.run('window.body')), { key: 'backup-copy:2026-12' })
    assert.ok(site.asked.some((one) => /reminders\/dismiss/.test(one)), site.asked.join())
  } finally {
    await page.close()
    site.stop()
  }
})
