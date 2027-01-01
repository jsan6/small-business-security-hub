// The Devices page: a device where everything passes is one line, at the bottom,
// still saying how old its report is. Anything else stays open, at the top.
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { AUDIT } from './audit.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const ago = (hours: number) => new Date(Date.now() - hours * 3_600_000).toISOString()
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Any = any

/** One computer that passes everything and one phone that's all done, changed by each test. */
async function onDevices(change: { computer?: (one: Any) => void; phone?: (one: Any, site: Site) => void }, check: (page: Page, site: Site) => Promise<void>, width?: number) {
  const site = await startSite()
  const [failing] = site.answers['/devices'], [unchecked] = site.answers['/mobile-devices']
  const good = structuredClone(failing)
  Object.assign(good, { id: 51, name: 'Good Mac', last_report_at: ago(3), checker_update: null, apps: null })
  Object.assign(good.latest_report, { passed: 2, failed: 0, unknown: 0, unreadable: false, collected_at: ago(3) })
  good.latest_report.checks = good.latest_report.checks.slice(0, 2).map((one: Any) => ({ ...one, status: 'pass' }))
  change.computer?.(good)
  const checks = site.answers['/mobile-devices/checks'].ipad
  const tablet = { ...structuredClone(unchecked), id: 61, name: 'Good tablet', kind: 'ipad', latest_check: {
    checked_at: ago(50), checked_by: 'Sam Example', done: checks.length, not_done: 0, unreadable: false,
    answers: Object.fromEntries(checks.map((one: Any) => [one.id, 'done'])) } }
  change.phone?.(tablet, site)
  site.answers['/devices'] = [good, { ...failing, last_report_at: ago(1) }]
  site.answers['/mobile-devices'] = [tablet, unchecked]
  const page = await browser.newPage()
  try {
    if (width) await page.phone(width)
    await page.open(site.url)
    if (width) await page.click('Open menu')
    await page.click('Devices', 'aside')
    await page.until('the devices', async () => (await names(page)).length === 4)
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}

const names = (page: Page) => page.run<string[]>(`[...document.querySelectorAll('main li h3')].map((name) => name.innerText.trim())`)
const card = (page: Page, name: string) => page.run<string>(`[...document.querySelectorAll('main li h3')].find((one) => one.innerText.trim() === ${JSON.stringify(name)}).closest('li').innerText`)
const folded = async (page: Page, name: string) => !(/Rename/.test(await card(page, name)))

describe('Devices where everything passes', { concurrency: 4 }, () => {
  test('one line each, below what needs attention, with how old the report is', () => onDevices({}, async (page, site) => {
    assert.deepEqual(await names(page), [site.answers['/devices'][1].name, 'Good Mac', site.answers['/mobile-devices'][1].name, 'Good tablet'])
    assert.ok(await folded(page, 'Good Mac'))
    assert.match(await card(page, 'Good Mac'), /All 2 checks passed\s+Last report 3 hours ago/)
    assert.ok(await folded(page, 'Good tablet'))
    assert.match(await card(page, 'Good tablet'), /All \d+ done\s+Self-checked /)
    assert.match(await card(page, site.answers['/devices'][1].name), /To fix/)
  }))

  test('opens to everything, and closes again, with the keyboard where it was', () => onDevices({}, async (page) => {
    for (const name of ['Good Mac', 'Good tablet']) {
      await page.click(name, 'main')
      await page.until('it open', async () => !(await folded(page, name)))
      assert.equal(await page.run('document.activeElement.ariaLabel'), `Show less about ${name}`)
      await page.click(`Show less about ${name}`)
      await page.until('one line again', () => folded(page, name))
      await page.until('the keyboard on it', () => page.run<boolean>(`document.activeElement.innerText === ${JSON.stringify(name)}`))
    }
  }))

  test('opened on a phone, everything is big enough for a finger', () => onDevices({}, async (page) => {
    for (const name of ['Good Mac', 'Good tablet']) {
      await page.click(name, 'main')
      await page.until('it open', async () => !(await folded(page, name)))
    }
    assert.deepEqual(await page.run(AUDIT), [])
  }, 375))

  const COMPUTERS: [string, (one: Any) => void][] = [
    ['something to fix', (one) => { one.latest_report.failed = 1 }],
    ['something it couldn’t check', (one) => { one.latest_report.unknown = 1 }],
    ['no report for four days', (one) => { one.last_report_at = ago(97) }],
    ['a report that can’t be read', (one) => { one.latest_report.unreadable = true }],
    ['no report yet', (one) => Object.assign(one, { latest_report: null, last_report_at: null })],
    ['a newer checker', (one) => { one.checker_update = '9.9.9' }],
    ['an app that may need an update', (one) => {
      one.apps = { list_date: '2026-12-01', apps: [{ key: 'chrome', name: 'Chrome', version: '1', since: '2026-11-01', may: { id: 'CVE-2026-0001', name: 'Made up', added: '2026-12-01' } }] }
    }],
  ]
  for (const [why, computer] of COMPUTERS) {
    test(`a computer with ${why} stays open`, () => onDevices({ computer }, async (page) => {
      assert.equal(await folded(page, 'Good Mac'), false)
    }))
  }

  const PHONES: [string, (one: Any, site: Site) => void][] = [
    ['one answer that isn’t “Done”', (one) => { one.latest_check.answers[Object.keys(one.latest_check.answers)[0]] = 'not_sure' }],
    ['a check over 90 days old', (one) => { one.recheck_due = true }],
    ['a check that no longer counts', (one) => { one.stale = true }],
    ['answers that can’t be read', (one) => { one.latest_check.unreadable = true }],
    ['no check yet', (one) => { one.latest_check = null }],
  ]
  for (const [why, phone] of PHONES) {
    test(`a tablet with ${why} stays open`, () => onDevices({ phone }, async (page) => {
      assert.equal(await folded(page, 'Good tablet'), false)
    }))
  }

  test('on a phone’s screen: the line wraps, nothing sticks out', () => onDevices({
    computer: (one) => { one.name = 'The very long name that somebody gave to this MacBook' },
    phone: (one) => { one.name = 'Good tablet' },
  }, async (page) => {
    assert.ok(await page.run<boolean>('document.documentElement.scrollWidth <= innerWidth'))
  }, 320))
})
