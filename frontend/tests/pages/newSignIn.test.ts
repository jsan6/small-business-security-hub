// The bell asks "Was this you?" about a sign-in from somewhere new.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startBrowser, startSite } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

test('a new sign-in can be confirmed, or leads to changing your password, and can’t be snoozed', async () => {
  const site = await startSite()
  site.answers['/reminders'] = { hidden: 0, items: [{
    key: 'sign_in:9', kind: 'new_sign_in', severity: 'urgent', title: 'New sign-in: Firefox on Linux',
    detail: 'Was this you? Dec 30 at 20:00 UTC.', page: 'Change password', on: '2026-12-30',
  }] }
  site.answers['POST /reminders/dismiss'] = {}
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Reminders, 1 including urgent ones')
    await page.shows('Was this you?')
    assert.doesNotMatch(await page.text(), /Snooze a week|Dismiss/)
    await page.click('No, change my password')
    await page.until('the password form', () => page.run('document.activeElement?.id === "password-heading" || document.activeElement?.closest("section")?.getAttribute("aria-labelledby") === "password-heading"'))

    await page.click('Reminders, 1 including urgent ones')
    await page.click('Yes, it was me: New sign-in: Firefox on Linux')
    await page.shows('Thanks. New sign-in: Firefox on Linux was you.')
    assert.deepEqual(site.sent.filter((one) => one.to.includes('/reminders')).map((one) => [one.to, one.body]), [['POST /reminders/dismiss', { key: 'sign_in:9' }]])
  } finally {
    await page.close()
    site.stop()
  }
})
