// "Answers for a client" on the Guides page. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const answers = [
  { key: 'encryption', question: 'Are your computers’ disks encrypted?', answer: '4 of 5 computers checked have disk encryption on.', basis: 'checked', gap: true },
  { key: 'training', question: 'Do staff learn to recognize phishing?', answer: 'Yes: staff are trained. This is our own assessment.', basis: 'told', gap: false },
]

async function onPage(check: (site: Site, page: Page) => Promise<void>, { role = 'owner', profile = 'business' } = {}) {
  const site = await startSite()
  site.answers['/auth/status'].user.role = role
  site.answers['/workspace'] = { ...site.answers['/workspace'], profile }
  site.answers['/questionnaire'] = { made_on: '2026-12-30', answers }
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Guides', 'aside')
    await page.shows('Freeze your credit (US)')
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

describe('Answers for a client', { concurrency: 4 }, () => {
  test('the answers, what they’re based on, and which to look at', () => onPage(async (site, page) => {
    assert.ok(!site.asked.includes('/questionnaire'))
    await page.click('See the answers')
    await page.shows('1 of 2 answers show something missing')
    await page.shows('4 of 5 computers checked have disk encryption on.')
    await page.shows('Checked by software · Look at this before you send it')
    await page.shows('They aren’t a certificate or an outside audit.')
    for (const button of ['Copy all answers', 'Download for a spreadsheet', 'Print']) assert.ok((await page.text()).includes(button))
    await page.click('Back to Guides')
    await page.shows('Someone is leaving')
  }))

  test('it says so when the answers can’t be loaded', () => onPage(async (site, page) => {
    site.failing.set('/questionnaire', 'error')
    await page.click('See the answers')
    await page.shows('We couldn’t load the answers.')
    assert.ok(!(await page.text()).includes('Copy all answers'))
  }))

  for (const [who, options] of [['a member', { role: 'member' }], ['a household', { profile: 'personal' }]] as const) {
    test(`${who} isn’t offered it`, () => onPage(async (_site, page) => {
      assert.ok(!(await page.text()).includes('Answers for a client'))
    }, options))
  }
})
