// The checklist never answers itself, and no page says "all is well" while
// questions are unanswered. In a real browser, on the built app:
// npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { CATALOGS } from '../../src/data/controls.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const GOOD_NEWS = ['Nothing urgent', 'No open actions or unaddressed gaps were found', 'No assessed control is marked']

/** A site with this many checklist items answered "In place", and nothing else to do. */
async function withAnswers(answered: number, check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  const profile = site.answers['/workspace'].profile as keyof typeof CATALOGS
  site.answers['/assessments'] = CATALOGS[profile].controls.slice(0, answered).map((control, index) => ({
    id: index + 1, control_key: control.key, title: control.title, status: 'in_place',
    evidence_status: 'customer_reported', notes: null, assessed_at: '2026-12-29T12:00:00Z',
  }))
  site.answers['/risks'] = []
  site.answers['/remediation'] = []
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

const chosen = 'document.querySelectorAll("input[name=status]:checked").length'
const requests = (site: Site) => site.asked.filter((path) => path.startsWith('/assessments')).length

describe('An answer is never chosen for you', { concurrency: 4 }, () => {
  for (const button of ['Assess', 'Custom Control']) {
    test(button, () => withAnswers(0, async (site, page) => {
      await page.click('Security Assessments', 'aside')
      await page.click(button)
      await page.shows('Is this control in place?')
      assert.equal(await page.run(chosen), 0)
      if (button === 'Custom Control') {
        await page.run(`for (const [id, text] of [['assessment-control-id', 'HR-01'], ['assessment-control-title', 'Leavers']]) {
          const box = document.getElementById(id)
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, text)
          box.dispatchEvent(new Event('input', { bubbles: true }))
        }`)
      }

      // Save without choosing: nothing is sent, and the form stays open.
      const before = requests(site)
      await page.click('Save Assessment')
      await new Promise((resolve) => setTimeout(resolve, 300))
      assert.equal(requests(site), before)
      assert.equal(await page.run('document.activeElement?.name'), 'status') // the browser points at the choices
      assert.equal(await page.run(chosen), 0)

      await page.run('document.querySelector("input[name=status][value=not_in_place]").click()')
      await page.click('Save Assessment')
      await page.until('the answer to be sent', async () => requests(site) > before)
    }))
  }

  test('An answer you gave before is still there', () => withAnswers(1, async (_site, page) => {
    await page.click('Security Assessments', 'aside')
    await page.click('Update')
    await page.shows('Is this control in place?')
    assert.equal(await page.run('document.querySelector("input[name=status]:checked")?.value'), 'in_place')
  }))
})

describe('No good news while questions are unanswered', { concurrency: 4 }, () => {
  test('None answered', () => withAnswers(0, async (_site, page) => {
    await page.shows('Start with the checklist: 21 of 21 items have no answer yet')
    await page.shows('No tasks yet.')
    await page.shows('No actions planned yet.')
    await page.click('Reports', 'aside')
    await page.shows('Start with the checklist: 21 of 21 items have no answer yet')
    await page.shows('No gaps are recorded, but 21 of 21 controls haven\'t been assessed.')
    const seen = (await page.seen()).join('\n')
    for (const words of GOOD_NEWS) assert.ok(!seen.includes(words), words)
  }))

  test('One left', () => withAnswers(20, async (_site, page) => {
    await page.shows('Finish the checklist: 1 of 21 items')
    await page.click('Reports', 'aside')
    await page.shows('1 of 21 items')
    const seen = (await page.seen()).join('\n')
    for (const words of GOOD_NEWS) assert.ok(!seen.includes(words), words)
  }))

  test('All answered: it may say so', () => withAnswers(21, async (_site, page) => {
    await page.shows('Nothing urgent. Keep your assessments up to date.')
    await page.click('Reports', 'aside')
    await page.shows('No open actions or unaddressed gaps were found in the recorded data.')
  }))
})
