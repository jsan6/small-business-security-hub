// The printed report: everything that matters on the first sheet, the details after it or not at all.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

const DAY = '2026-12-10T12:00:00Z'
const long = (start: string) => `${start} ${'that has quite a long name, as people do write them '.repeat(3)}`.slice(0, 150)

/** A workspace with a lot in it, and long names: the worst case for one page. */
async function onFullReport(check: (page: Page) => Promise<void>) {
  const site = await startSite()
  const page = await browser.newPage()
  const { answers } = site
  const [risk] = answers['/risks'], [task] = answers['/remediation']
  answers['/risks'] = Array.from({ length: 30 }, (_, i) => ({ ...risk, id: i + 1, title: long(`Risk ${i}`), likelihood: 'high', impact: 'high', status: 'open', created_at: DAY }))
  answers['/remediation'] = Array.from({ length: 30 }, (_, i) => ({ ...task, id: i + 1, title: long(`Task ${i}`), owner: long('Somebody').slice(0, 80), status: 'todo', priority: 'critical', due_date: '2026-12-01', created_at: DAY, completed_at: null }))
  try {
    await page.open(site.url)
    await page.click('Reports', 'aside')
    await page.shows('The next three things to do')
    await page.run(`(() => { const e = document.querySelector('#report-since'); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, '2026-12-01'); e.dispatchEvent(new Event('input', { bubbles: true })) })()`)
    await page.shows('new risks: 30')
    await check(page)
  } finally {
    await page.close()
    site.stop()
  }
}

describe('Print less', () => {
  test('without the details it’s one sheet, however much there is', () => onFullReport(async (page) => {
    await page.run(`document.querySelector('main input[type=checkbox]').click()`)
    await page.until('no details', async () => !(await page.text()).includes('Gaps'))
    assert.equal(await page.sheets(), 1)
  }))

  test('with them, they start on a sheet of their own', () => onFullReport(async (page) => {
    assert.ok(await page.sheets() > 2)
    const parts = await page.run<[string, string]>(`(() => {
      const details = [...document.querySelectorAll('article p')].find((one) => one.textContent === 'The details').parentElement
      const all = document.querySelector('article').innerText, rest = details.innerText
      return [all.slice(0, all.indexOf(rest)), rest]
    })()`)
    assert.match(parts[0], /The next three things to do/)
    assert.doesNotMatch(parts[0], /Open risks\n\nRISK|Gaps/)
    for (const there of ['What changed since', 'Your checklist', 'Gaps', 'Open risks', 'To do', 'Things you own']) assert.ok(parts[1].includes(there), there)
  }))

  test('it only promises three things when there are three', async () => {
    const site = await startSite(), page = await browser.newPage()
    Object.assign(site.answers, { '/risks': [], '/assessments': [], '/remediation': [{ ...site.answers['/remediation'][0], title: 'Only this', control_key: 'PA-01', risk_id: null, status: 'todo', priority: 'low' }] })
    try {
      await page.open(site.url)
      await page.click('Reports', 'aside')
      await page.shows('Only this')
      const text = await page.text()
      assert.match(text, /What to do next\n/)
      assert.doesNotMatch(text, /next three things to do\n|PA-01/)
      assert.match(text, /From your checklist/)
    } finally {
      await page.close()
      site.stop()
    }
  })

  test('the text file follows the same choice', () => onFullReport(async (page) => {
    await page.run(`URL.createObjectURL = (blob) => { blob.text().then((text) => { window.file = text }); return 'blob:x' }`)
    await page.click('Text file')
    await page.until('the file', () => page.run<boolean>('Boolean(window.file)'))
    assert.match(await page.run<string>('window.file'), /\n---\n[^]*## Open risks/)
    await page.run(`window.file = ''; document.querySelector('main input[type=checkbox]').click()`)
    await page.click('Text file')
    await page.until('the file', () => page.run<boolean>('Boolean(window.file)'))
    const short = await page.run<string>('window.file')
    assert.match(short, /## The next three things to do/)
    assert.doesNotMatch(short, /## Open risks/)
  }))
})
