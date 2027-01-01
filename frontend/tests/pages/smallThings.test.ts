// What a walk through the whole app turned up: each was wrong, cut off or confusing once.
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function visit(check: (page: Page, site: Site) => Promise<unknown>, { home = false, phone = false, prepare = (() => {}) as (site: Site) => void } = {}) {
  const site = await startSite()
  site.answers['/workspace'] = { ...site.answers['/workspace'], profile: home ? 'personal' : 'business' }
  prepare(site)
  const page = await browser.newPage()
  try {
    if (phone) await page.phone(360)
    await page.open(site.url)
    await page.until('the menu', () => page.run<boolean>(`document.querySelectorAll('aside nav button').length > 5`))
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}

describe('Small things', { concurrency: 4 }, () => {
  test('the Overview’s numbers are new after a change on another page', () => visit(async (page, site) => {
    const open = (number: number) => page.until(`${number} open risks`, async () => new RegExp(`Open Risks\\s+${number}\\b`).test(await page.text()))
    await open(1)
    await page.click('Risk Register', 'aside')
    await page.shows('Identified Risks')
    site.answers['/dashboard'] = { ...site.answers['/dashboard'], open_risks: 7 }
    await page.click('Overview', 'aside')
    await open(7)
  }))

  for (const home of [true, false]) {
    test(`“Needs a plan” is a sentence, for ${home ? 'a household' : 'a business'}`, () => visit(async (page) => {
      await page.click(home ? 'To do' : 'Remediation', 'aside')
      await page.shows('Needs a plan')
      assert.match(await page.text(), home ? /(item has|items have) no plan yet\./ : /(item has|items have) no remediation action yet\./)
    }, { home, prepare: (site) => { site.answers['/remediation'] = [] } }))
  }

  test('on a small phone the longest title fits in the bar, and an icon stays an icon', () => visit(async (page) => {
    await page.click('I think I got hacked', 'main')
    await page.until('that page', () => page.run<boolean>(`document.querySelector('header [class*=text-lg]').innerText === 'I think I got hacked'`))
    const bar = await page.run<{ bar: DOMRect; title: DOMRect }>(`(() => { const box = (e) => JSON.parse(JSON.stringify(e.getBoundingClientRect())); return { bar: box(document.querySelector('header')), title: box(document.querySelector('header h1, header h2, header [class*=text-lg]')) } })()`)
    assert.ok(bar.title.top >= bar.bar.top && bar.title.bottom <= bar.bar.bottom, JSON.stringify(bar))
    await page.click('Remediation', 'aside')
    await page.shows('Needs a plan')
    const widest = await page.run<number>(`Math.max(...[...document.querySelectorAll('main li svg:first-child')].map((icon) => icon.parentElement).filter((e) => e.tagName === 'DIV' && e.children.length === 1).map((e) => e.getBoundingClientRect().width))`)
    assert.ok(widest > 0 && widest < 60, String(widest))
  }, { phone: true, prepare: (site) => { site.answers['/remediation'] = [] } }))

  test('the Overview says each number once, with what needs attention next to it', () => visit(async (page) => {
    await page.until('the numbers', async () => /Controls Assessed\s+\d/i.test(await page.text()))
    const text = await page.text()
    assert.match(text, /Controls Assessed\s+1\d?\s+5 need attention/i)
    assert.equal(text.match(/controls assessed/gi)?.length, 1)
    assert.ok(!/Risk Monitoring|Assessment Status/.test(text))
  }, { prepare: (site) => { site.answers['/dashboard'] = { ...site.answers['/dashboard'], controls_assessed: 12, controls_needing_attention: 5 } } }))

  test('a household’s checklist speaks plainly', () => visit(async (page) => {
    await page.click('Checklist', 'aside')
    await page.shows('How far you are')
    await page.run(`[...document.querySelectorAll('main button')].find((e) => /^(Answer|Update)/.test(e.innerText)).click()`)
    await page.shows('Done for some, but not for all')
    const text = await page.text()
    assert.ok(text.includes('Not done yet') && !/Not implemented|inconsistently|Not reviewed/.test(text))
  }, { home: true }))

  test('Devices says shortly what the checker does, and all of it when asked', () => visit(async (page) => {
    await page.click('Devices', 'aside')
    await page.shows('It only looks: it never changes anything.')
    assert.ok(!(await page.text()).includes('files, browsing, messages or location'))
    await page.run(`[...document.querySelectorAll('main summary')].find((e) => e.innerText.startsWith('What it reads')).click()`)
    await page.shows('It doesn’t look at files, browsing, messages or location.')
    await page.shows('Nothing else can be asked of it.')
  }))

  test('nothing on the Overview looks like a promise that all is well', () => visit(async (page) => {
    await page.shows('Security Overview')
    assert.ok(!/workspace active/i.test(await page.text()))
  }))

  test('a household’s list says “In use”, as the number above it does', () => visit(async (page) => {
    await page.click('Things you own', 'aside')
    await page.shows('Front desk laptop')
    const chips = await page.run<string[]>(`[...document.querySelectorAll('td[data-label="Status"]')].map((cell) => cell.innerText.trim())`)
    assert.ok(chips.length && chips.every((chip) => ['In use', 'Not in use', 'Being repaired', 'No longer have it', 'Lost'].includes(chip)), chips.join())
    assert.ok(await page.run<boolean>(`[...document.querySelector('[aria-label="Filter by status"]').options].some((one) => one.value === 'active' && one.text === 'In use')`))
  }, { home: true }))

  test('with no email set up, nobody is sent to their junk folder', () => visit(async (page) => {
    await page.click('Account', 'aside')
    await page.shows('Look for the email marked')
    assert.ok(!/junk/.test(await page.text()))
  }, { prepare: (site) => { site.answers['/auth/email'] = { ...site.answers['/auth/email'], delivery: 'caught' } } }))

  test('with email set up, the junk folder is still named', () => visit(async (page) => {
    await page.click('Account', 'aside')
    await page.shows('look in your junk or spam folder')
  }))

  test('an invite says what a member doesn’t see', () => visit(async (page) => {
    await page.click('Account', 'aside')
    await page.click('Invite with a link')
    await page.shows('but not your network, other people’s accounts or backups')
    assert.ok(!/all records/.test(await page.text()))
  }))

  test('what would be deleted reads right for one of each', () => visit(async (page) => {
    await page.click('Account', 'aside')
    await page.click('See what would be deleted')
    await page.shows('Risks: 1')
    assert.ok(!/1 risks/i.test(await page.text()))
  }, { prepare: (site) => {
    site.answers['/workspace/deletion'] = { confirm_name: 'Example', you_are_admin: false, members: [{ name: 'Sam', email: 'sam@example.com', role: 'owner' }], counts: [{ key: 'risks', label: 'Risks', count: 1 }] }
  } }))

  test('the emergency page has a date people write', () => visit(async (page) => {
    await page.click('Guides', 'aside')
    await page.click('Make the page')
    await page.shows('Look once a year')
    assert.match(await page.text(), /Made on [A-Z][a-z]{2} \d{1,2}, \d{4}\./)
  }))

  test('a new Mac first wants Apple’s tools, and the steps say so', () => visit(async (page) => {
    await page.click('Devices', 'aside')
    await page.click('Add a device')
    await page.shows('That’s from Apple, and the checker needs it. Choose Install')
  }, { prepare: (site) => { site.answers['POST /devices/pairing-codes'] = { code: 'ABCD-EFGH', expires_at: new Date(Date.now() + 6e5).toISOString() } } }))

  test('answers for a client have a date people write', () => visit(async (page) => {
    await page.click('Guides', 'aside')
    await page.click('See the answers')
    await page.shows('Dec 30, 2026')
    assert.ok(!(await page.text()).includes('2026-12-30'))
  }, { prepare: (site) => { site.answers['/questionnaire'] = { made_on: '2026-12-30', answers: [] } } }))

  test('a check that could all be done doesn’t say “0 couldn’t check”', () => visit(async (page) => {
    await page.click('Devices', 'aside')
    await page.shows('MacBook Air')
    assert.ok(!/\b0 couldn['’]t check/.test(await page.text()))
  }, { prepare: (site) => { for (const device of site.answers['/devices']) if (device.latest_report) device.latest_report.unknown = 0 } }))
})
