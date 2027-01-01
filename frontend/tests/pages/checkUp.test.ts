// The 10-minute check-up: only answers that go out of date by themselves and
// are over 90 days old, one per screen, each saved as it's given.
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { CATALOGS } from '../../src/data/controls.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

const daysAgo = (days: number) => new Date(Date.now() - days * 86_400_000 - 60_000).toISOString()
const answer = (id: number, key: string, days: number, status = 'in_place') => ({
  id, control_key: key, title: CATALOGS.business.controls.find((one) => one.key === key)!.title,
  status, evidence_status: 'reviewed', notes: 'kept', assessed_at: daysAgo(days),
})

async function onChecklist(answers: object[], check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  const page = await browser.newPage()
  site.answers['/assessments'] = answers
  for (const one of answers as { id: number }[]) site.answers[`PATCH /assessments/${one.id}`] = { ...one, assessed_at: daysAgo(0) }
  try {
    await page.open(site.url)
    await page.click('Security Assessments', 'aside')
    await page.shows('Show me how')
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}
const heading = (page: Page, wanted: string) => page.until(`“${wanted}” to be next`, async () => await page.run('document.activeElement.innerText') === wanted)
const title = (key: string) => CATALOGS.business.controls.find((one) => one.key === key)!.title
const saved = (site: Site) => site.sent.filter((one) => one.to.startsWith('PATCH /assessments'))

describe('The check-up', { concurrency: 4 }, () => {
  test('it asks only about old answers that can go out of date', () => onChecklist([
    answer(1, 'DP-01', 91), answer(2, 'DV-01', 90), answer(3, 'AC-01', 300), answer(4, 'NW-01', 300, 'not_applicable'), answer(5, 'VC-01', 100, 'needs_improvement'),
  ], async (_, page) => {
    await page.shows('2 answers are over 3 months old')
    await page.click('Start the check-up')
    await page.shows('Check-up · 1 of 2')
    await heading(page, title('DP-01'))
  }))

  test('still true, changed and skipped are each saved as what they are', () => onChecklist([
    answer(1, 'DP-01', 100), answer(2, 'DP-02', 100), answer(3, 'VC-01', 100),
  ], async (site, page) => {
    await page.click('Start the check-up')
    await heading(page, title('DP-01'))
    await page.click('Yes, still true')
    await heading(page, title('DP-02'))
    // The review was of the old answer, so it doesn't carry over to a new one.
    await page.click('No, it changed')
    await heading(page, 'What’s true now?')
    await page.click('Not in place', 'section[aria-label="Check-up"]')
    await heading(page, title('VC-01'))
    await page.click('Skip')
    await heading(page, 'That’s all of it')
    await page.shows('Still true: 1. Changed: 1. Skipped: 1.')
    assert.deepEqual(saved(site), [
      { to: 'PATCH /assessments/1', body: { status: 'in_place' } },
      { to: 'PATCH /assessments/2', body: { status: 'not_in_place', evidence_status: 'customer_reported' } },
    ])
    await page.click('Close')
    await page.shows('One answer is over 3 months old')
  }))

  test('if one can’t be saved, it says so and stays there', () => onChecklist([answer(1, 'DP-01', 100)], async (site, page) => {
    await page.click('Start the check-up')
    await heading(page, title('DP-01'))
    site.failing.set('/assessments/1', 'error')
    await page.click('Yes, still true')
    await page.until('the problem', () => page.run('Boolean(document.querySelector("section[aria-label=Check-up] [role=alert]"))'))
    await page.shows('Check-up · 1 of 1')
  }))

  test('with nothing due, it isn’t there', () => onChecklist([answer(1, 'DP-01', 10)], async (_, page) => {
    assert.ok(!/check-up/i.test(await page.text()))
  }))
})
