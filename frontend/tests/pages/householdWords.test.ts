// Nobody meets an office's words: no "asset", "criticality", "remediation",
// "control", "assessment" or "risk register" on any page, form, tooltip or
// screen-reader label, at home or at work. In a real browser, on the built app:
// npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { CATALOGS } from '../../src/data/controls.ts'
import { startBrowser, startSite, type Page } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const OFFICE_WORDS = /\b(assets?|criticality|remediations?|controls?|assess\w*|risk register|governance|evidence|devices page|open devices)\b/i

/** Everyday uses of those words. */
const EVERYDAY = /parental controls|remote control of your computer/g

/** Everything a person can read or have read to them, line by line. */
const everything = (page: Page) => page.run<string[]>(`[
  ...document.body.innerText.split('\\n'),
  ...[...document.querySelectorAll('[aria-label], [title], [placeholder], [alt]')].flatMap((e) =>
    ['aria-label', 'title', 'placeholder', 'alt'].map((name) => e.getAttribute(name))),
  ...[...document.querySelectorAll('option, .sr-only, svg title, svg desc, details')].map((e) => e.textContent),
].filter(Boolean).map((line) => line.trim())`)

const PAGES: [menu: string, ...clicks: string[]][] = [
  ['Overview'],
  ['Things you own'], ['Things you own', 'Add something'], ['Things you own', 'Add from a spreadsheet'], ['Things you own', 'Edit Front desk laptop'],
  ['Device checks'], ['Domain check'],
  ['Checklist'], ['Checklist', 'Answer'], ['Checklist', 'Add your own item'],
  ['Risks'], ['Risks', 'Add a risk'],
  ['To do'], ['To do', 'New task'],
  ['Network'], ['Online accounts'], ['Online accounts', 'Add an account'], ['Guides'],
  ['Reports'], ['Audit log'], ['Account'],
]

describe('Plain words', { concurrency: 4 }, () => {
  for (const profile of ['personal', 'business'] as const) for (const [menu, ...clicks] of PAGES) {
    test(`${profile}: ${[menu, ...clicks].join(', then ')}`, async () => {
      const site = await startSite()
      site.answers['/workspace'].profile = profile
      const { controls } = CATALOGS[profile]
      site.answers['/assessments'] = controls.slice(0, 3).map((control, index) => ({
        id: index + 1, control_key: control.key, title: control.title, evidence_status: 'customer_reported',
        status: ['in_place', 'needs_improvement', 'not_in_place'][index], notes: null, assessed_at: '2026-12-29T12:00:00Z',
      }))
      site.answers['/audit'].items = [] // what was written down at the time stays as it was
      const page = await browser.newPage()
      try {
        await page.open(site.url)
        await page.click(menu, 'aside')
        await page.until('the page to load', async () => !/Loading|Opening…/.test(await page.text()))
        for (const name of clicks) await page.click(name, 'main')
        const office = [...new Set((await everything(page)).filter((line) => OFFICE_WORDS.test(line.replace(EVERYDAY, ''))))]
        assert.deepEqual(office, [])
      } finally {
        await page.close()
        site.stop()
      }
    })
  }
})

test('nor while a page is still loading', async () => {
  const site = await startSite()
  site.answers['/workspace'].profile = 'personal'
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Risks', 'aside')
    await page.shows('Add a risk')
    await page.click('Overview', 'aside')
    for (const path of ['/assets', '/dashboard', '/assessments', '/risks', '/remediation', '/overview', '/devices', '/mobile-devices', '/domains', '/audit', '/users']) site.failing.set(path, 'silent')
    for (const menu of new Set(PAGES.map(([name]) => name))) {
      await page.click(menu, 'aside')
      const words = await everything(page)
      assert.deepEqual(words.filter((line) => OFFICE_WORDS.test(line.replace(EVERYDAY, ''))), [], menu)
      if (menu === 'Risks') assert.ok(words.includes('Loading your risks…'), 'it was looked at too late')
    }
  } finally {
    await page.close()
    site.stop()
  }
})

test('the downloaded report uses the same words', async () => {
  const site = await startSite()
  site.answers['/workspace'].profile = 'personal'
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Reports', 'aside')
    await page.shows('Things you own')
    await page.run(`{ const make = URL.createObjectURL
      URL.createObjectURL = (file) => { file.text().then((text) => { window.report = text }); return make(file) } }`)
    await page.click('Text file', 'main')
    await page.until('the file', () => page.run('Boolean(window.report)'))
    const lines = (await page.run<string>('window.report')).split('\n')
    assert.ok(lines.includes('## Things you own'))
    assert.deepEqual(lines.filter((line) => OFFICE_WORDS.test(line)), [])
  } finally {
    await page.close()
    site.stop()
  }
})

test('a home and a business have the same menu', async () => {
  const menus: string[][] = []
  for (const profile of ['personal', 'business'] as const) {
    const site = await startSite()
    site.answers['/workspace'].profile = profile
    const page = await browser.newPage()
    try {
      await page.open(site.url)
      await page.shows('Look after these first')
      await page.until('the Domain check', () => page.run<boolean>(`document.querySelector('aside nav').innerText.includes('Domain check')`))
      menus.push(await page.run<string[]>("[...document.querySelectorAll('aside nav button')].map((b) => b.innerText.trim())"))
    } finally {
      await page.close()
      site.stop()
    }
  }
  assert.deepEqual(menus[0], menus[1])
  for (const name of ['Things you own', 'Device checks', 'Checklist', 'Risks', 'To do']) assert.ok(menus[0].includes(name), name)
})

test('Account says who sees what: not everyone sees everything', async () => {
  const site = await startSite()
  site.answers['/workspace'].profile = 'personal'
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Account', 'aside')
    await page.shows('things you own, the checklist, risks and to-dos')
    await page.shows('each person sees their own, and owners see all of them')
    assert.doesNotMatch(await page.text(), /see and edit all/)
  } finally {
    await page.close()
    site.stop()
  }
})

test('the bell', async () => {
  const site = await startSite()
  site.answers['/workspace'].profile = 'personal'
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.until('the bell', () => page.run('Boolean(document.querySelector(\'button[aria-label^="Reminders"]\'))'))
    await page.run('document.querySelector(\'button[aria-label^="Reminders"]\').click()')
    await page.shows('Go through its self-check on the Device checks page')
    assert.deepEqual((await everything(page)).filter((line) => OFFICE_WORDS.test(line.replace(EVERYDAY, ''))), [])
  } finally {
    await page.close()
    site.stop()
  }
})
