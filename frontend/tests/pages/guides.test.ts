// The Guides page. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const progress = (done = {}, more = {}) => ({ guide: 'credit_freeze', done, unreadable: false, remind_on: null, ...more })
async function onPage(saved: object[], check: (site: Site, page: Page) => Promise<void>, prepare?: (site: Site) => void) {
  const site = await startSite()
  site.answers['/guides'] = saved
  prepare?.(site)
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Guides', 'aside')
    await page.shows('Things worth doing once')
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}
const open = (page: Page, title: string) => page.click(`Open the guide: ${title}`)
const FREEZE = 'Freeze your credit (US)'
const SITES = 'Make yourself harder to find (US)'
const sent = (site: Site, to: string) => site.sent.filter((one) => one.to === to).map((one) => one.body)

describe('Guides', { concurrency: 4 }, () => {
  test('a tick is saved at once', () => onPage([progress({ equifax: '2026-12-01' })], async (site, page) => {
    await page.shows('1 of 3 frozen')
    await open(page, FREEZE)
    await page.shows('ticked Dec 1')
    site.answers['PUT /guides/credit_freeze'] = progress({ equifax: '2026-12-01', experian: '2026-12-31', transunion: '2026-12-31' })
    await page.run(`document.querySelectorAll('main input[type=checkbox]')[1].click()`)
    await page.shows('All three frozen.')
    assert.deepEqual(sent(site, 'PUT /guides/credit_freeze'), [{ done: ['equifax', 'experian'], remind_on: null }])
  }))

  test('a tick that isn’t saved isn’t shown', () => onPage([], async (_site, page) => {
    await page.shows('0 of 3 frozen')
    await open(page, FREEZE)
    await page.run(`document.querySelectorAll('main input[type=checkbox]')[0].click()`)
    await page.until('the problem said', () => page.run<boolean>(`Boolean(document.querySelector('main [role=alert]'))`))
    await page.shows('0 of 3 frozen')
    assert.equal(await page.run(`document.querySelectorAll('main input:checked').length`), 0)
  }, (site) => { site.failing.set('PUT /guides/credit_freeze', 'error') }))

  test('a reminder is only there when asked for, and can be taken away', () => onPage([progress({}, { remind_on: '2099-02-03' })], async (site, page) => {
    await open(page, FREEZE)
    await page.shows('remind you in the bell on Feb 3, 2099')
    site.answers['PUT /guides/credit_freeze'] = progress()
    await page.click('Don’t remind me')
    await page.shows('Remind me to lift it on')
    assert.deepEqual(sent(site, 'PUT /guides/credit_freeze'), [{ done: [], remind_on: null }])
  }))

  test('people-search sites: ticks and a reminder of their own', () => onPage([progress({ equifax: '2026-12-01' }), { ...progress({ google: '2026-12-01' }), guide: 'footprint' }], async (site, page) => {
    await page.shows('0 of 9 sites done')
    await open(page, SITES)
    await page.shows('can list you again')
    site.answers['PUT /guides/footprint'] = { ...progress({ google: '2026-12-01', spokeo: '2026-12-31' }, { remind_on: '2027-07-02' }), guide: 'footprint' }
    await page.click('Remind me in six months')
    await page.shows('1 of 9 sites done')
    await page.shows('Jul 2, 2027')
    await page.shows('1 of 3 frozen')
    const [body] = sent(site, 'PUT /guides/footprint') as { done: string[]; remind_on: string }[]
    assert.deepEqual(body.done, ['google'])
    const days = (new Date(body.remind_on).getTime() - Date.now()) / 86_400_000
    assert.ok(days > 180 && days < 185)
  }))

  test('no place to type anything secret, and links say they open a new tab', () => onPage([], async (_site, page) => {
    await open(page, FREEZE)
    await open(page, SITES)
    await page.shows('never here')
    assert.deepEqual(await page.run(`[...document.querySelectorAll('main input, main textarea')].map((one) => one.type)`), ['checkbox', 'checkbox', 'checkbox', 'date', ...Array(12).fill('checkbox')])
    assert.equal(await page.run(`[...document.querySelectorAll('main a[target=_blank]')].every((one) => one.textContent.includes('opens a new tab') && one.rel.includes('noreferrer'))`), true)
  }))

  test('when progress can’t be loaded, no empty list is shown as if nothing was done', () => onPage([], async (_site, page) => {
    await page.shows('We couldn’t load how far you got.')
    assert.ok(!(await page.text()).includes('0 of 3 frozen'))
  }, (site) => { site.failing.set('/guides', 'error') }))

  test('new phone: open it, tick a step, and the count follows', () => onPage([], async (site, page) => {
    await page.shows('New phone')
    await page.shows('We moved')
    assert.ok(!(await page.text()).includes('Back up the old phone'), 'folded until it’s opened')
    await open(page, 'New phone')
    await page.shows('Back up the old phone')
    site.answers['PUT /guides/new_phone'] = { ...progress({ backup: '2027-01-02' }), guide: 'new_phone' }
    await page.run(`document.querySelectorAll('main input[type=checkbox]')[0].click()`)
    await page.shows('1 of 10 done')
    await page.shows('0 of 10 done') // the other guide keeps its own count
    assert.deepEqual(sent(site, 'PUT /guides/new_phone'), [{ done: ['backup'], remind_on: null }])
    await page.click('Close the guide: New phone')
    assert.ok(!(await page.text()).includes('Back up the old phone'))
  }))

  test('a guide whose reminder is due is already open', () => onPage([progress({}, { remind_on: '2026-12-31' })], async (_site, page) => {
    await page.shows('Equifax is frozen')
    assert.equal(await page.run(`document.querySelectorAll('main [aria-expanded=true]').length`), 1)
  }))
})
