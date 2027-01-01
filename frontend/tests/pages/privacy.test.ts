// The public privacy page: what it says follows what this server is set to do.
// In a real browser, on the built app.
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const FACTS = {
  contact_email: null, hosted: false, sign_in_records_days: 90, unknown_sign_in_days: 30, session_days: 14, invite_days: 7,
  signup_link_days: 14, reports_kept_per_computer: 90, checks_kept_per_phone: 20, network_device_days: 90,
  network_scans_kept: 50, network_score_days: 400, downloads_maker_list: false, downloads_weakness_list: false,
  backups: { built_in: true, daily_kept: 7, manual_kept: 20, before_upgrade_kept: 5, before_restore_kept: 5 },
  email_sending: false, sign_in_location: false, password_breach_check: false, breach_alerts: false,
}

async function textWith(facts: object) {
  const site = await startSite()
  site.answers['/privacy'] = { ...FACTS, ...facts }
  const page = await browser.newPage()
  try {
    await page.open(`${site.url}privacy`)
    await page.shows('What’s encrypted')
    return (await page.run<string>('document.body.innerText')).replace(/\s+/g, ' ')
  } finally {
    await page.close()
    site.stop()
  }
}

describe('The privacy page', { concurrency: 4 }, () => {
  test('says what the network page and door checks keep, and for how long', async () => {
    const text = await textWith({ network_device_days: 91, network_scans_kept: 51, network_score_days: 401 })
    for (const part of [
      'the damaged file is kept next to them until someone deletes it by hand',
      '91 days after a device was last seen, or until you turn scanning off',
      'the newest 51 scans',
      'kept for 401 days',
      'who agreed to the check and when',
      'what a network scan finds and which doors are open are encrypted',
      'Nothing is sent through them',
    ]) assert.ok(text.includes(part), part)
  })

  test('names a public list only when this server downloads it', async () => {
    const none = await textWith({})
    assert.doesNotMatch(none, /IEEE|CISA/)
    const makers = await textWith({ downloads_maker_list: true })
    assert.match(makers, /our server downloads the IEEE’s public list of device makers\. Your devices are compared here/)
    assert.match(makers, /For the Network page, our server downloads/)
    assert.doesNotMatch(makers, /CISA/)
    const both = await textWith({ downloads_maker_list: true, downloads_weakness_list: true })
    assert.match(both, /makers and CISA’s public list of known weaknesses\. Your devices and apps are compared here/)
    assert.match(both, /For the Network page and the app versions of your Macs, our server downloads/)
    assert.match(both, /which of 16 well-known apps are on it, such as Chrome or Word, and their versions/)
  })
})
