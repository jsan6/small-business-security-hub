// Under the security score: what would bring it from X to Y. That the number is
// right is tested on the server (backend/tests/test_score_up.py).
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function overview({ folded = false, prepare = () => {} }: { folded?: boolean; prepare?: (site: Site) => void }, check: (page: Page, site: Site) => Promise<void>) {
  const site = await startSite()
  prepare(site)
  const page = await browser.newPage({ folded })
  try {
    await page.open(site.url)
    await page.shows('Security score')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
const list = (page: Page) => page.run<string>(`document.getElementById('score-up')?.closest('section').innerText ?? ''`)
const thing = (more: object) => ({ kind: 'late', page: 'Remediation', name: null, count: null, control: null, gain: 1, ...more })

describe('What would raise the score', { concurrency: 4 }, () => {
  test('from X to Y, and what, in words', () => overview({}, async (page) => {
    await page.shows('These things would bring it from 37 to 47')
    const text = await list(page)
    assert.match(text, /Deal with the risk: Old laptop without updates\s+\+5/)
    assert.match(text, /Get this done: [A-Z][^\n]{10,}\s+\+3/) // the checklist's own title, not its key
    assert.doesNotMatch(text, /AC-01/)
    assert.match(text, /Fix the failed check on MacBook Air\s+\+2/)
    assert.doesNotMatch(await page.text(), /better than most|you.re safe|fully protected/i)
  }))

  test('each one opens its page', () => overview({}, async (page) => {
    await page.shows('These things would bring it')
    await page.run(`[...document.querySelectorAll('[aria-labelledby="score-up"] button')].at(-1).click()`)
    await page.until('the page', () => page.run<boolean>(`document.querySelector('h1')?.innerText === 'Device checks'`))
  }))

  test('the other kinds', () => overview({ prepare: (site) => {
    site.answers['/workspace'].profile = 'personal'
    site.answers['/overview'].up = { score: 44, things: [
      thing({ kind: 'account', page: 'Online accounts', name: 'Made-up mail', gain: 4 }), thing({ kind: 'phone', page: 'Devices', name: 'Pat’s phone', count: 3, gain: 2 }),
      thing({ name: 'Call the insurer' }),
    ] }
  } }, async (page) => {
    await page.shows('from 37 to 44')
    const text = await list(page)
    for (const words of ['Turn on two-step sign-in for Made-up mail', 'Do the 3 settings left on Pat’s phone', 'Finish what’s overdue: Call the insurer']) assert.ok(text.includes(words), words)
  }))

  test('a question without an answer says it only counts if it’s done', () => overview({ prepare: (site) => {
    site.answers['/overview'].up = { score: 40, things: [thing({ kind: 'question', page: 'Security Assessments', control: 'AC-02', gain: 3 })] }
  } }, async (page) => {
    await page.shows('This would bring it from 37 to 40')
    assert.match(await list(page), /Answer on the assessment, if it’s done: /)
  }))

  test('nothing left: says what the score doesn’t know, and promises nothing', () => overview({ prepare: (site) => {
    site.answers['/overview'].up = { score: 37, things: [] }
  } }, async (page) => {
    await page.shows('Nothing here adds a point by itself')
    assert.match(await list(page), /only knows what you told us/)
  }))

  test('folded away, the line with the score says it too', () => overview({ folded: true }, async (page) => {
    await page.shows('3 things would bring it to 47.')
    assert.equal(await list(page), '')
  }))
})
