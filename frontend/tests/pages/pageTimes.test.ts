// "What gets used" on the Account page, and "Tell us" at the bottom of every page.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { look } from './audit.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

async function visit(check: (page: Page, site: Site, requests: string[]) => Promise<void>, { phone = 0, role = 'owner', profile = 'personal', counting = true } = {}) {
  const site = await startSite()
  site.answers['/auth/status'].user.role = role
  Object.assign(site.answers['/workspace'], { profile, count_pages: counting })
  site.answers['/usage/pages'] = { counting, pages: counting ? [{ name: 'reports', this_week: 2, last_4_weeks: 1204 }, { name: 'button:help', this_week: 0, last_4_weeks: 1 }] : [] }
  site.answers['PATCH /workspace'] = { ...site.answers['/workspace'], count_pages: !counting }
  site.answers['POST /feedback'] = { received: true }
  const page = await browser.newPage()
  try {
    await page.still()
    if (phone) await page.phone(phone)
    const requests = await page.watch()
    await page.open(site.url)
    await page.shows('Security Hub ·')
    await check(page, site, requests)
  } finally {
    await page.close()
    site.stop()
  }
}
const counted = (requests: string[]) => requests.filter((one) => one.startsWith('POST') && one.endsWith('/usage/pages')).length
const settled = () => new Promise((done) => setTimeout(done, 300))
const openCard = async (page: Page) => {
  await page.click('Account', 'aside')
  await page.shows('What gets used')
}

describe('What gets used', { concurrency: 3 }, () => {
  for (const phone of [0, 390]) for (const profile of ['personal', 'business']) {
    test(`an owner reads the numbers in the menu's own words (${profile}${phone ? ', on a phone' : ''})`, () => visit(async (page) => {
      await openCard(page)
      await page.run(`[...document.querySelectorAll('summary')].find((e) => e.textContent === 'See the numbers').click()`)
      await page.shows('1,204')
      const rows = await page.run<string[][]>(`[...document.querySelectorAll('section[aria-labelledby=page-times-heading] tbody tr')].map((row) => [...row.cells].map((cell) => cell.textContent))`)
      assert.deepEqual(rows, [['Reports', '2', '1,204'], ['“Help with this page”', '0', '1']])
      assert.deepEqual(await look(page), [])
    }, { phone, profile }))
  }

  test('a member reads that it’s counted, without numbers or the switch', () => visit(async (page) => {
    await openCard(page)
    const card = await page.run<string>(`document.querySelector('section[aria-labelledby=page-times-heading]').innerText`)
    assert.match(card, /Never who opened them/)
    assert.doesNotMatch(card, /See the numbers|Switching it off/)
  }, { role: 'member' }))

  test('each page counts once, and the private ones never', () => visit(async (page, _site, requests) => {
    await page.until('the Overview to count', async () => counted(requests) === 1)
    await page.click('Reports', 'aside')
    await page.until('Reports to count', async () => counted(requests) === 2)
    await page.click('Guides', 'aside')
    await page.click('I think I got hacked', 'aside')
    await page.until('that page', async () => (await page.run<string>('document.title')).startsWith('I think I got hacked'))
    await settled()
    assert.equal(counted(requests), 2)
  }))

  test('switched off, nothing is sent', () => visit(async (page, _site, requests) => {
    await openCard(page)
    await page.shows('isn’t counted')
    await settled()
    assert.equal(counted(requests), 0)
  }, { counting: false }))

  test('the switch stops it at once', () => visit(async (page, _site, requests) => {
    await openCard(page)
    await page.run(`document.querySelector('section[aria-labelledby=page-times-heading] input').click()`)
    await page.shows('isn’t counted')
    await settled()
    const before = counted(requests)
    await page.click('Reports', 'aside')
    await settled()
    assert.equal(counted(requests), before)
  }))
})

describe('Tell us', { concurrency: 3 }, () => {
  test('it’s at the bottom of every page, and hands the keyboard back', () => visit(async (page) => {
    for (const name of ['Overview', 'Network', 'Things you own', 'Checklist', 'Guides', 'Reports', 'Account', 'I think I got hacked']) {
      await page.click(name, 'aside')
      await page.shows('Something confusing or missing here?')
    }
    await page.run(`[...document.querySelectorAll('footer button')].at(-1).focus()`)
    await page.press('Enter')
    await page.shows('What is it about?')
    await page.key('Escape')
    await page.until('the form to close', async () => !(await page.text()).includes('What is it about?'))
    assert.equal(await page.run('document.activeElement.textContent'), 'Tell us')
  }))

  for (const phone of [0, 390]) test(`what it’s about goes in front of the message${phone ? ' (phone)' : ''}`, () => visit(async (page, site) => {
    await page.click('Tell us', 'footer')
    await page.shows('What is it about?')
    assert.deepEqual(await look(page), [])
    await page.run(`(() => {
      const box = document.querySelector('dialog textarea')
      document.querySelector('dialog input[type=radio]').click()
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(box, 'What is a risk?')
      box.dispatchEvent(new Event('input', { bubbles: true }))
    })()`)
    await page.click('Send feedback', 'dialog')
    await page.shows('Thanks, we got it')
    assert.deepEqual(site.sent.filter((one) => one.to === 'POST /feedback').map((one) => one.body), [{ message: 'Something’s confusing: What is a risk?', page: 'Overview' }])
  }, { phone }))
})
