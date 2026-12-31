// Doors on a server: nothing is checked without a yes, and what's open is
// compared with what should be. In a real browser, on the built app.
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const DOORS = [{ number: 22, door: 'ssh' }, { number: 80, door: 'website' }, { number: 443, door: 'website' }, { number: 5432, door: 'database' }]
const EMPTY = { file: '/.well-known/security-hub.txt', again_in: 0, doors: DOORS, should_be_open: [80, 443], found: null }
const found = (open: number[], should: number[], more = {}) => ({
  ...EMPTY, again_in: 3600, should_be_open: should,
  found: { at: '2026-12-31T12:00:00Z', address: '203.0.113.7', answered: true, open, unexpected: open.filter((door) => !should.includes(door)), ...more },
})

async function onDomain(answer: object, check: (page: Page, site: Site) => Promise<void>, prepare: (site: Site) => void = () => {}) {
  const site = await startSite()
  site.answers['/domains'][0].verified_at = '2026-12-30T04:00:00Z'
  site.answers['/domains/1/doors'] = answer
  prepare(site)
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Domain check', 'aside')
    await page.shows('example.com')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
const sent = (site: Site, to: string) => site.sent.filter((item) => item.to === to).map((item) => item.body)
const section = (page: Page) => page.run<string>(`document.getElementById('server-doors').closest('section').innerText`)
const POST = 'POST /domains/1/doors', PATCH = 'PATCH /domains/1/doors'

describe('Open doors on a server', { concurrency: 4 }, () => {
  test('says where the file goes, and checks nothing without a yes', () => onDomain(EMPTY, async (page, site) => {
    await page.shows('First show that the server is yours too')
    assert.match(await section(page), /example\.com\/\.well-known\/security-hub\.txt/)
    await page.click('Check which doors are open')
    await page.shows('Tick the box first.')
    assert.deepEqual(sent(site, POST), [])
    await page.run(`document.querySelector('#server-doors').closest('section').querySelector('input[type=checkbox]').click()`)
    await page.click('Check which doors are open')
    await page.shows('One door is open that you didn’t say should be')
    assert.deepEqual(sent(site, POST), [{ this_server_is_mine: true }])
    assert.match(await section(page), /A database \(port 5432\)[^]*Open now\s+80, 443, 5432[^]*again in 60 minutes/)
  }, (site) => {
    site.answers[POST] = found([80, 443, 5432], [80, 443])
  }))

  test('not verified, or not an owner: nothing about doors', async () => {
    await onDomain(EMPTY, async (page, site) => {
      await page.shows('Verify that you control example.com')
      assert.equal(await page.run(`Boolean(document.getElementById('server-doors'))`), false)
      assert.ok(!site.asked.includes('/domains/1/doors'))
    }, (site) => {
      site.answers['/domains'][0].verified_at = null
    })
    await onDomain(EMPTY, async (page, site) => {
      await page.shows('Only owners can run checks')
      assert.ok(!site.asked.includes('/domains/1/doors'))
    }, (site) => {
      site.answers['/auth/status'].user = { ...site.answers['/auth/status'].user, role: 'member', is_admin: false }
    })
  })

  test('“It should be open” and the list both save what should be', () => onDomain(found([22, 443], [80, 443]), async (page, site) => {
    await page.shows('Remote sign-in (SSH)')
    site.answers[PATCH] = found([22, 443], [22, 80, 443])
    await page.click('It should be open: port 22')
    await page.shows('Nothing is open that shouldn’t be, of the doors on this list.')
    await page.shows('What should be open: 22, 80, 443')
    await page.run(`[...document.querySelectorAll('#server-doors ~ div details')].at(-1).open = true`)
    await page.run(`[...document.querySelectorAll('fieldset label')].find((item) => item.innerText.startsWith('80,')).control.click()`)
    await page.until('both', async () => sent(site, PATCH).length === 2)
    assert.deepEqual(sent(site, PATCH), [{ should_be_open: [22, 80, 443] }, { should_be_open: [22, 443] }])
  }))

  test('silence isn’t “closed”', () => onDomain(found([], [80, 443], { answered: false }), async (page) => {
    await page.shows('this doesn’t say they’re closed')
    assert.doesNotMatch(await section(page), /Nothing is open/)
  }))

  test('why it was refused, and the file’s place stays in sight', () => onDomain(EMPTY, async (page, site) => {
    await page.shows('First show that the server is yours too')
    site.failing.set('/domains/1/doors', 'error')
    await page.run(`document.querySelector('#server-doors').closest('section').querySelector('input[type=checkbox]').click()`)
    await page.click('Check which doors are open')
    await page.shows('The check couldn’t be done. Try again in a minute.')
    assert.match(await section(page), /security-hub\.txt/)
    assert.doesNotMatch(await section(page), /Nothing is open/)
  }))
})
