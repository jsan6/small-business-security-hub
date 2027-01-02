// Dates follow the person's own calendar, not the server's. In a real browser,
// on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { startBrowser, startSite } from './browser.ts'

test('Files and reminders use the person’s own date, on a day that differs from the server’s', async () => {
  const browser = await startBrowser()
  const site = await startSite()
  try {
    site.answers['/auth/status'].user.two_step_enabled_at = null // so only the password is asked for
    site.answers['POST /audit/export.csv'] = 'made up'
    site.answers['POST /account/export'] = {}
    // At any moment it's another date than in UTC in at least one of these (12 behind, and 14 ahead).
    const [zone, hours] = new Date().getUTCHours() < 12 ? ['Etc/GMT+12', -12] : ['Pacific/Kiritimati', 14]
    const there = new Date(Date.now() + hours * 3_600_000).toISOString().slice(0, 10)
    assert.notEqual(there, new Date().toISOString().slice(0, 10))

    const page = await browser.newPage()
    await page.zone(zone)
    await page.open(site.url)
    await page.shows('Getting started')
    const catchFiles = () => page.run(`window.saved = []; HTMLAnchorElement.prototype.click = function () { window.saved.push(this.download) }`)
    const password = async () => {
      const box = `document.querySelector('form[aria-label^="Download"] input[type=password]')`
      await page.until('the password box', () => page.run<boolean>(`Boolean(${box})`))
      await page.run(`{ Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(${box}, 'made up words')
        ${box}.dispatchEvent(new Event('input', { bubbles: true })) }`)
    }
    await catchFiles()
    await page.click('Audit log', 'aside')
    await page.click('Export all events (CSV)')
    await password()
    await page.click('Export')
    await page.until('the audit log', () => page.run<boolean>('window.saved.length === 1'))
    assert.deepEqual(await page.run('window.saved'), [`audit-log-${there}.csv`])

    const asked = await page.run<string>(`performance.getEntriesByType('resource').map((one) => one.name).find((name) => name.includes('/reminders'))`)
    const sent = new URL(asked).searchParams
    assert.equal(sent.get('today'), there)
    assert.equal(sent.get('utc_offset_minutes'), String(hours * 60))

    // A member, who can download their own data without deleting anything first.
    site.answers['/auth/status'].user.role = 'member'
    // By way of an empty page, so nothing is clicked on the old one while it's going away.
    await page.open('about:blank')
    await page.open(site.url)
    await page.click('Account', 'aside')
    await catchFiles()
    await page.click('Download my data (JSON)')
    await password()
    await page.click('Download')
    await page.until('their data', () => page.run<boolean>('window.saved.length === 1'))
    assert.deepEqual(await page.run('window.saved'), [`security-hub-account-${there}.json`])
  } finally {
    await browser.stop()
    site.stop()
  }
})
