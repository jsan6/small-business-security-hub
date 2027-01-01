// "Who can see what" on the Account page. What's in it is checked against the real
// server in backend/tests/test_who_sees_what.py; here, that the page says it in words.
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function table({ profile = 'personal', hosted = true, role = 'owner', width = 0 }, check: (rows: string[][], page: Page) => Promise<void> | void) {
  const site = await startSite()
  site.answers['/workspace'].profile = profile
  Object.assign(site.answers['/auth/status'].user, { server_hosted: hosted, role })
  site.answers['/helpers'] = { available: true, most: 5, helpers: [] }
  site.answers['/helping'] = { available: true, homes: [] }
  const page = await browser.newPage()
  try {
    if (width) await page.phone(width)
    await page.open(site.url)
    if (width) await page.click('Open menu')
    await page.click('Account', 'aside')
    await page.shows('Who can see what')
    await page.until('the kind of workspace', async () => (await page.text()).includes(profile === 'personal' ? 'Nobody outside your home' : 'Nobody outside this workspace'))
    await check(await page.run(`[...document.getElementById('who-sees-heading').closest('section').querySelectorAll('tr')].map((row) => [...row.cells].map((cell) => cell.textContent))`), page)
  } finally {
    await page.close()
    site.stop()
  }
}

describe('Who can see what', { concurrency: 4 }, () => {
  test('a home on a shared server: owner, member and family helper', () => table({}, (rows) => assert.deepEqual(rows, [
    ['What', 'Owner', 'Member', 'Family helper'],
    ['The security score', 'See it', 'See it', 'See it'],
    ['Things you own', 'See and change', 'See and change', 'Nothing'],
    ['Checklist', 'See and change', 'See and change', 'Nothing'],
    ['Risks', 'See and change', 'See and change', 'Nothing'],
    ['To do', 'See and change', 'See and change', 'Titles, dates and priorities'],
    ['Computers, and any domains', 'See and change', 'See', 'Nothing'],
    ['Phones and tablets', 'See and change', 'See all, change their own', 'Nothing'],
    ['Online accounts', 'See and change', 'Only their own', 'Nothing'],
    ['Network', 'See and change', 'Nothing', 'Nothing'],
    ['People, everyone’s sign-ins and the audit log', 'See and change', 'Nothing', 'Nothing'],
    ['Settings, calendar and backups', 'See and change', 'Nothing', 'Nothing'],
    ['Breach alerts, “I think I got hacked”, guides and reminders', 'Only their own', 'Only their own', 'Nothing'],
  ])))

  for (const [what, options] of [['a business', { profile: 'business' }], ['a copy of your own', { hosted: false }]] as const) {
    test(`${what} has no family helpers, so no column about them`, () => table(options, (rows, page) => {
      assert.deepEqual(rows[0], ['What', 'Owner', 'Member'])
      return page.text().then((text) => assert.ok(!text.includes('except a family helper')))
    }))
  }

  test('a member sees it too, and who they are', () => table({ role: 'member' }, (_, page) => page.shows('You’re a member.')))

  test('on a phone each answer says whose it is, and nothing sticks out', () => table({ width: 360 }, async (_, page) => {
    const cell = await page.run<{ label: string; shown: string }>(`(() => { const cell = document.querySelector('#who-sees-heading').closest('section').querySelector('td')
      return { label: getComputedStyle(cell, '::before').content, shown: getComputedStyle(cell).display } })()`)
    assert.deepEqual(cell, { label: '"Owner"', shown: 'flex' })
    assert.ok(await page.run<boolean>('document.documentElement.scrollWidth <= innerWidth'))
  }))
})
