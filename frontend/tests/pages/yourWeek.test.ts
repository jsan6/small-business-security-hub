// "Your week", a check-in on one screen: what changed, what got better, one next step. In a real browser, on the built app.
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { look } from './audit.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

const ago = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString()
const why = (part: string, gain: number, more = {}) => ({ part, gain, did: null, name: null, control: null, status: null, ...more })
const BUSY = [
  { recorded_at: ago(30), score: 30, why: [] },
  { recorded_at: ago(4), score: 32, why: [why('controls', 2, { did: 'create', control: 'AC-01', name: 'x', status: 'in_place' })] },
  { recorded_at: ago(2), score: 27, why: [why('actions', -5, { did: 'late' })] },
  { recorded_at: ago(1), score: 37, why: [why('risks', 10, { did: 'update', name: 'Old laptop', status: 'mitigated' })] },
]

async function overview(check: (page: Page, site: Site) => Promise<void>, { history = BUSY as object[], empty = false, width = 0, profile = 'business' } = {}) {
  const site = await startSite()
  site.answers['/workspace'].profile = profile
  site.answers['/overview'].history = history
  if (empty) Object.assign(site.answers, { '/assets': { items: [], total: 0 }, '/risks': [], '/remediation': [] })
  const page = await browser.newPage({ folded: true })
  try {
    await page.still()
    if (width) await page.phone(width)
    await page.open(site.url)
    await page.shows('See your week')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
// The button also says how the week went, so it's found by its last words.
const openWeek = (page: Page) => page.run(`[...document.querySelectorAll('button')].find((one) => one.innerText.includes('See your week')).click()`)
const sheet = (page: Page) => page.run<string>(`document.querySelector('dialog')?.innerText ?? ''`)

describe('Your week', { concurrency: 4 }, () => {
  for (const profile of ['business', 'personal']) test(`what got better, what went down, and one next step (${profile})`, () => overview(async (page) => {
    await page.shows('Your score went from 30 to 37.')
    await openWeek(page)
    await page.until('the next step', async () => (await sheet(page)).includes('One next step'))
    const text = await sheet(page)
    assert.match(text, /What got better\s+The risk “Old laptop” is dealt with\.\s+“Admin accounts use two-step sign-in” is now: in place\./)
    assert.match(text, /What went down\s+A task’s date passed\./)
    assert.doesNotMatch(text, /streak|!|average|other (people|homes|businesses)|should have/i)
    await page.click('Go to it')
    await page.until('the step itself', () => page.run<boolean>(`!document.querySelector('dialog') && document.activeElement.id === 'next-step'`))
  }, { profile }))

  test('a quiet week is fine', () => overview(async (page) => {
    await page.shows('the same as a week ago')
    await openWeek(page)
    await page.until('the sheet', async () => (await sheet(page)).includes('A quiet week: nothing changed. That’s fine.'))
    assert.doesNotMatch(await sheet(page), /What got better|What went down/)
  }, { history: [{ recorded_at: ago(30), score: 37, why: [] }], empty: true }))

  test('without a next step the week still opens', () => overview(async (page, site) => {
    site.failing.set('/next-step', 'error')
    await openWeek(page)
    await page.until('the sheet', async () => (await sheet(page)).includes('What got better'))
    assert.doesNotMatch(await sheet(page), /One next step/)
  }))

  test('with the keyboard: it opens, closes with Escape, and goes back to its button', () => overview(async (page) => {
    await page.run(`[...document.querySelectorAll('button')].find((one) => one.innerText.includes('See your week')).focus()`)
    await page.press('Enter')
    await page.until('the sheet', async () => (await sheet(page)).includes('Your week'))
    await page.key('Escape')
    await page.until('its button', () => page.run<boolean>(`!document.querySelector('dialog') && document.activeElement.innerText.includes('See your week')`))
  }))

  for (const scheme of ['light', 'dark'] as const) test(`one screen on a phone, ${scheme}: names, contrast and sizes`, () => overview(async (page) => {
    await page.scheme(scheme)
    await openWeek(page)
    await page.until('the next step', async () => (await sheet(page)).includes('One next step'))
    assert.deepEqual(await look(page), [])
    assert.ok(await page.run<boolean>(`document.querySelector('dialog').scrollHeight <= innerHeight`), 'it fits without scrolling')
  }, { width: 375 }))
})
