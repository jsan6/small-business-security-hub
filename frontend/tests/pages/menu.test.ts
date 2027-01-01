// The menu: every page is in it once, in groups that are always open.

import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser.stop())

async function menu(prepare: (site: Site) => void, check: (groups: [string, string[]][], page: Page) => Promise<void> | void, width?: number) {
  const site = await startSite()
  prepare(site)
  const page = await browser.newPage()
  try {
    if (width) await page.phone(width)
    await page.open(site.url)
    await page.until('the menu', () => page.run<boolean>(`document.querySelectorAll('aside nav button').length > 5`))
    await page.until('its name', () => page.run<boolean>(`/Business Security Platform|Personal security/.test(document.querySelector('aside').textContent)`))
    // Each group by the name a screen reader gives it; "" is what comes before the first.
    await check(await page.run(`[...document.querySelector('aside nav').children].map((group) => [
      group.getAttribute('role') === 'group' ? document.getElementById(group.getAttribute('aria-labelledby')).textContent : '',
      [...group.querySelectorAll('button')].map((button) => button.innerText.trim()),
    ])`), page)
  } finally {
    await page.close()
    site.stop()
  }
}

const TO_DO = ['Security Assessments', 'Risk Register', 'Remediation', 'Guides']

describe('The menu', { concurrency: 4 }, () => {
  test('a business owner has every page, in three groups', () => menu((site) => {
    Object.assign(site.answers['/auth/status'].user, { is_admin: false })
  }, (groups) => assert.deepEqual(groups, [
    ['', ['Overview']],
    ['What you have', ['Network', 'Asset Inventory', 'Online accounts', 'Devices', 'Domain check']],
    ['What to do', TO_DO],
    ['Your workspace', ['Reports', 'Audit Log', 'Account']],
  ])))

  test('a household has the same groups, with its own names', () => menu((site) => {
    Object.assign(site.answers['/auth/status'].user, { is_admin: false })
    site.answers['/workspace'].profile = 'personal'
    site.answers['/domains'] = []
  }, (groups) => assert.deepEqual(groups, [
    ['', ['Overview']],
    ['What you have', ['Network', 'Things you own', 'Online accounts', 'Device checks']],
    ['What to do', ['Checklist', 'Risks', 'To do', 'Guides']],
    ['Your workspace', ['Reports', 'Audit Log', 'Account']],
  ])))

  test('a member doesn’t get the owner’s pages', () => menu((site) => {
    Object.assign(site.answers['/auth/status'].user, { is_admin: false, role: 'member' })
  }, (groups) => assert.deepEqual(groups, [
    ['', ['Overview']],
    ['What you have', ['Asset Inventory', 'Online accounts', 'Devices', 'Domain check']],
    ['What to do', TO_DO],
    ['Your workspace', ['Reports', 'Account']],
  ])))

  test('the server’s admin has those pages in a group of their own', () => menu((site) => {
    Object.assign(site.answers['/auth/status'].user, { is_admin: true })
  }, (groups) => assert.deepEqual(groups.at(-1), ['Server', ['Admin', 'Feedback']])))

  test('on a phone: one tap in the menu opens a page, and it closes', () => menu(() => {}, async (_, page) => {
    await page.click('Open menu')
    await page.click('Guides', 'aside')
    await page.until('the page', () => page.run<boolean>(`document.querySelector('h1')?.innerText === 'Guides'`))
    assert.equal(await page.run(`document.querySelector('aside').inert`), true)
    assert.equal(await page.run(`document.querySelector('aside [aria-current=page]').innerText.trim()`), 'Guides')
  }, 390))
})
