// Progress over time: the reason for every change, next to the chart. In a real browser, on the built app.
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { look } from './audit.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

const ago = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString()
const risk = (gain: number, name: string, status: string) => ({ part: 'risks', gain, did: 'update', name, control: null, status })
const HISTORY = [
  { recorded_at: ago(20), score: 40, why: [] },
  { recorded_at: ago(9), score: 42, why: [{ part: 'controls', gain: 2, did: 'create', name: 'x', control: 'AC-01', status: 'in_place' }] },
  { recorded_at: ago(8), score: 37, why: [{ part: 'actions', gain: -5, did: 'late', name: null, control: null, status: null }] },
  { recorded_at: ago(5), score: 47, why: [risk(10, 'Old laptop', 'mitigated')] },
  { recorded_at: ago(3), score: 37, why: [risk(-10, 'Old laptop', 'open')] },
  { recorded_at: ago(1), score: 47, why: [risk(10, `One very long name that goes on ${'and on '.repeat(12)}`, 'accepted')] },
]

async function chart(history: object[], check: (page: Page, site: Site) => Promise<void>, phone = false) {
  const site = await startSite()
  site.answers['/overview'].history = history
  const page = await browser.newPage()
  try {
    await page.still()
    if (phone) await page.phone(375)
    await page.open(site.url)
    await page.shows('Security score')
    await page.click('Chart')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
const list = (page: Page) => page.run<string[]>(`[...document.querySelectorAll('[aria-labelledby="score-changes"] > li')].map((one) => one.innerText.replace(/\\s+/g, ' ').trim())`)

describe('What changed the score', { concurrency: 4 }, () => {
  test('newest first, with the change and the reason', () => chart(HISTORY, async (page) => {
    await page.shows('What changed it')
    const four = await list(page)
    assert.equal(four.length, 4)
    assert.match(four[1], /^37 \(−10\) The risk “Old laptop” is open again\./)
    assert.match(four[2], /^47 \(\+10\) The risk “Old laptop” is dealt with\./)
    assert.match(four[3], /^37 \(−5\) A task’s date passed\./)
    await page.click('Show all 6 changes')
    const all = await list(page)
    assert.equal(all.length, 6)
    assert.match(all[4], /“Admin accounts use two-step sign-in” is now: in place\./)
    assert.match(all[5], /^40 Your first score\./)
    await page.click('Show fewer')
    assert.equal((await list(page)).length, 4)
  }))

  test('a change from before this was written down says that it isn’t known', () => chart([HISTORY[0], { ...HISTORY[1], why: [] }], async (page) => {
    await page.shows('We don’t know what changed it.')
  }))

  for (const scheme of ['light', 'dark'] as const) {
    test(`on a phone, ${scheme}: nothing past the edge, names and contrast`, () => chart(HISTORY, async (page) => {
      await page.scheme(scheme)
      await page.shows('What changed it')
      await page.click('Show all 6 changes')
      assert.deepEqual(await look(page), [])
      assert.ok(await page.run<boolean>('document.documentElement.scrollWidth <= innerWidth'))
    }, true))
  }

  test('the little bars show what’s filled and what isn’t', async () => {
    const site = await startSite()
    const page = await browser.newPage()
    try {
      await page.still()
      for (const scheme of ['light', 'dark'] as const) {
        await page.scheme(scheme)
        await page.open(site.url)
        await page.shows('Security score')
        const colors = await page.run<[string, string][]>(`[...document.querySelectorAll('[data-meter]')].map((one) => [getComputedStyle(one).backgroundColor, getComputedStyle(one.firstElementChild).backgroundColor])`)
        assert.ok(colors.length >= 2)
        for (const [empty, filled] of colors) assert.notEqual(empty, filled, scheme)
      }
    } finally {
      await page.close()
      site.stop()
    }
  })
})
