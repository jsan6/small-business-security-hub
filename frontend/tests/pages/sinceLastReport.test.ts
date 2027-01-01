// "What changed since" in the report: only what happened on or after that day,
// in the person's own time zone, and the same in the Markdown file.
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

const OLD = '2026-11-02T12:00:00Z'
const NEW = '2026-12-10T12:00:00Z'

async function onReports(check: (site: Site, page: Page) => Promise<void>, prepare?: (site: Site) => void, zone = 'UTC') {
  const site = await startSite()
  const page = await browser.newPage()
  const { answers } = site
  const [asset] = answers['/assets'].items, [risk] = answers['/risks'], [task] = answers['/remediation'], [answer] = answers['/assessments']
  answers['/assets'] = { ...answers['/assets'], total: 2, items: [{ ...asset, id: 1, name: 'Old laptop', created_at: OLD }, { ...asset, id: 2, name: 'New laptop', created_at: NEW }] }
  answers['/risks'] = [{ ...risk, id: 1, title: 'Old risk', created_at: OLD }, { ...risk, id: 2, title: 'New risk', created_at: NEW }]
  answers['/remediation'] = [
    { ...task, id: 1, title: 'Finished before', status: 'done', created_at: OLD, completed_at: OLD },
    { ...task, id: 2, title: 'Finished since', status: 'done', created_at: OLD, completed_at: NEW },
    { ...task, id: 3, title: 'Still to do', status: 'todo', created_at: NEW, completed_at: null },
  ]
  answers['/assessments'] = [{ ...answer, title: 'Answered since', status: 'in_place', assessed_at: NEW }]
  answers['/overview'].history = [{ recorded_at: OLD, score: 30 }, { recorded_at: NEW, score: 37 }]
  prepare?.(site)
  try {
    await page.zone(zone)
    await page.open(site.url)
    await page.click('Reports', 'aside')
    await page.shows('Security Findings Summary'.toUpperCase())
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}
const FIELD = `document.querySelector('#report-since')`
const choose = (page: Page, day: string) => page.run(`(() => { const e = ${FIELD}; Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, ${JSON.stringify(day)}); e.dispatchEvent(new Event('input', { bubbles: true })) })()`)
const section = (page: Page) => page.run<string>(`[...document.querySelectorAll('article section')].find((s) => /^What changed since/.test(s.innerText))?.innerText ?? ''`)

describe('What changed since', { concurrency: 4 }, () => {
  test('it lists what’s new, not what’s old, with the score then and now', () => onReports(async (_, page) => {
    assert.equal(await section(page), '')
    await choose(page, '2026-12-01')
    await page.until('the section', async () => Boolean(await section(page)))
    const text = await section(page)
    for (const there of ['Finished since', 'Answered since: In place', 'New risk', 'Still to do', 'New laptop', 'Security score: 30 then, 37 now (up 7).', 'Anything deleted since then isn’t listed.']) assert.ok(text.includes(there), there)
    for (const gone of ['Finished before', 'Old risk', 'Old laptop']) assert.ok(!text.includes(gone), gone)
  }))

  test('the day is counted where the person is', () => onReports(async (_, page) => {
    // Noon UTC on the 10th is already the 11th in Kiritimati (UTC+14).
    await choose(page, '2026-12-11')
    await page.until('the section', async () => (await section(page)).includes('New laptop'))
  }, undefined, 'Pacific/Kiritimati'))

  test('with nothing new, it says so, and doesn’t make up a score', () => onReports(async (_, page) => {
    await choose(page, '2026-12-20')
    await page.until('the section', async () => (await section(page)).includes('Nothing was added, answered or finished.'))
    assert.ok(!(await section(page)).includes('Security score'))
  }, (site) => { site.failing.set('/overview', 'error') }))

  test('making a report remembers the day, for the next one', () => onReports(async (site, page) => {
    await page.run(`window.print = () => {}; URL.createObjectURL = (blob) => { blob.text().then((text) => { window.file = text }); return 'blob:x' }`)
    await choose(page, '2026-12-01')
    await page.until('the section', async () => Boolean(await section(page)))
    await page.click('Text file')
    await page.until('the file', () => page.run('Boolean(window.file)'))
    const file = await page.run<string>('window.file')
    for (const there of ['## What changed since', 'Security score: 30 then, 37 now', '- Finished since', '- Answered since: In place']) assert.ok(file.includes(there), there)
    assert.ok(!file.includes('- Finished before'))
    assert.match(await page.run<string>(`localStorage.getItem('securityHub.report.made') ?? ''`), /^\["\d{4}-\d\d-\d\d"\]$/)

    // Today's own report isn't "last time"; one from an earlier day is.
    const open = async () => {
      await page.open(site.url)
      await page.click('Reports', 'aside')
      await page.until('the page', () => page.run(`Boolean(${FIELD})`))
      return page.run<string>(`${FIELD}.value`)
    }
    assert.equal(await open(), '')
    await page.run(`localStorage.setItem('securityHub.report.made', '["2026-12-05"]')`)
    assert.equal(await open(), '2026-12-05')
    await page.click('Print / Save PDF')
    assert.equal(await open(), '2026-12-05')
  }))
})
