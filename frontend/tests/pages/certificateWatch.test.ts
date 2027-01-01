// "Watch the certificate" on the Domain check page. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const inDays = (days: number) => new Date(Date.now() + days * 86_400_000 + 3_600_000).toISOString()
type Watch = { checked_at: string | null; expires_at: string | null; problem: string | null } | null

async function onPage(watch: Watch, check: (site: Site, page: Page) => Promise<void>, { role = 'owner', verified = true } = {}) {
  const site = await startSite()
  site.answers['/auth/status'].user.role = role
  const [domain] = site.answers['/domains']
  site.answers['/domains'] = [{ ...domain, verified_at: verified ? '2026-12-30T04:00:00Z' : null, certificate_watch: watch }]
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Domain check', 'aside')
    await page.shows('example.com')
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

describe('Watch the certificate', { concurrency: 4 }, () => {
  test('off at first; on says when it first looks', () => onPage(null, async (site, page) => {
    await page.shows('hangs up, without opening a page')
    const [domain] = site.answers['/domains']
    site.answers['PUT /domains/1/certificate-watch'] = domain
    site.answers['/domains'] = [{ ...domain, certificate_watch: { checked_at: null, expires_at: null, problem: null } }]
    await page.click('Watch it')
    await page.shows('within an hour, while Security Hub is running')
    await page.shows('Stop watching')
    assert.deepEqual(site.sent.find((one) => one.to.startsWith('PUT /domains'))?.body, { on: true })
  }))

  test('the date, and a warning when it’s near', () => onPage({ checked_at: inDays(0), expires_at: inDays(5), problem: null }, async (_site, page) => {
    await page.shows('The certificate is valid until')
    await page.shows('The HTTPS certificate expires in 5 days')
  }))

  test('no answer isn’t called expired', () => onPage({ checked_at: inDays(0), expires_at: inDays(60), problem: 'no_answer' }, async (_site, page) => {
    await page.shows('The website didn’t answer, so we couldn’t see its certificate')
    assert.doesNotMatch(await page.text(), /has expired|may have expired/)
  }))

  test('not valid: says what it may be', () => onPage({ checked_at: inDays(0), expires_at: null, problem: 'not_valid' }, async (_site, page) => {
    await page.shows('The certificate isn’t valid, so visitors see a warning.')
  }))

  for (const [who, options] of [['a member', { role: 'member' }], ['a domain that isn’t verified', { verified: false }]] as const) {
    test(`${who}: not offered`, () => onPage(null, async (_site, page) => {
      assert.ok(!(await page.text()).includes('Watch the certificate'))
    }, options))
  }
})
