// Every page and form fits a phone: nothing runs off the right edge, where a
// button could be missed. In a real browser, on the built app:
// npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function onAPhone(width: number, check: (page: Page) => Promise<void>, prepare: (site: Site) => void = () => {}) {
  const site = await startSite()
  prepare(site)
  const page = await browser.newPage()
  try {
    await page.phone(width)
    await page.still()
    await page.open(site.url)
    await check(page)
  } finally {
    await page.close()
    site.stop()
  }
}

/** What's visible past the right edge. A labelled box that scrolls by itself is fine. */
const PAST_THE_EDGE = `[...document.querySelectorAll('body *')].filter((part) => {
  if (!part.offsetParent || part.closest('.sr-only, aside, [role=region][tabindex="0"], details:not([open])')) return false
  const { width, height, left, right } = part.getBoundingClientRect()
  return width > 1 && height > 1 && (right > innerWidth + 1 || left < -1)
}).map((part) => part.tagName + ' ' + (part.getAttribute('aria-label') ?? part.innerText ?? '').slice(0, 40))`

async function fits(page: Page) {
  assert.deepEqual(await page.run<string[]>(PAST_THE_EDGE), [])
  assert.ok(await page.run<boolean>('document.documentElement.scrollWidth <= innerWidth'), 'the page scrolls sideways')
}

// Page, something it shows once loaded, and the buttons that open something, with what that shows.
const PAGES: [menu: string, shows: string, opens?: Record<string, string>][] = [
  ['Overview', 'Getting started', { 'Add Asset': 'Register New Asset', 'Your month in security': 'Save this card as an image' }],
  ['Asset Inventory', 'Front desk laptop', { 'Add New Asset': 'Register New Asset', 'Edit Front desk laptop': 'Edit Asset' }],
  ['Network', 'Do you recognize', { 'Details of Garage camera': 'Why we think so', 'Choose several': 'These are all mine', 'Turn off network scanning': 'Keep it on' }],
  ['Online accounts', 'Made-up Savings', { 'Add an account': 'Never type a password, PIN or code here.', 'Show me how: Made-up Savings': 'Check whether two-step sign-in is on' }],
  ['Devices', 'MacBook Air', { 'Add a device': 'makes sure the download is complete', 'Add a phone or tablet': 'Whose is it?' }],
  ['Domain check', 'example.com'],
  ['Security Assessments', 'controls assessed', { Assess: 'Is this control in place?', 'Custom Control': 'Add a Custom Control' }],
  ['Risk Register', 'Old laptop has no updates', { 'Add Risk': 'Document a Security Risk' }],
  ['Remediation', 'Replace the old laptop', { 'New Action': 'New Remediation Action' }],
  ['Guides', 'Freeze your credit (US)'],
  ['Reports', 'SECURITY FINDINGS SUMMARY'],
  ['Audit Log', 'newest first'],
  ['Account', 'Recent sign-ins'],
  ['Admin', 'Accounts'],
  ['Feedback', 'Feedback'],
]

describe('fits a phone', { concurrency: 4 }, () => {
  for (const width of [390, 320]) {
    for (const [menu, shows, opens = {}] of PAGES) {
      test(`${menu}, ${width} pixels wide`, () => onAPhone(width, async (page) => {
        await page.click(menu, 'aside')
        await page.shows(shows)
        await fits(page)
        for (const [button, opened] of Object.entries(opens)) {
          await page.click(menu, 'aside')
          await page.shows(shows)
          await page.click(button, 'main')
          await page.shows(opened)
          await fits(page)
          await page.run(`document.querySelector('[aria-label="Close form"], [aria-label="Close"]')?.click()`)
        }
      }))
    }
  }

  // 80 characters is the longest a device's name can be. Larger text is a phone setting, and other systems' letters are wider.
  for (const [how, name] of [['one long word', 'W'.repeat(80)], ['long words', 'Grandmother’s '.repeat(6).slice(0, 80).trim()]]) {
    test(`Network with names of ${how} and larger text, 320 pixels wide`, () => onAPhone(320, async (page) => {
      await page.until('the menu', () => page.run<boolean>(`Boolean(document.querySelector('aside button'))`))
      await page.run(`document.documentElement.style.fontSize = '125%'`)
      await page.click('Network', 'aside')
      await page.shows('Do you recognize')
      assert.equal(await page.run(`getComputedStyle(document.documentElement).fontSize`), '20px')
      await fits(page)
      await page.run(`[...document.querySelectorAll('main button')].filter((one) => one.getAttribute('aria-label')?.startsWith('Details of')).forEach((one) => one.click())`)
      await page.shows('Why we think so')
      await fits(page)
    }, (site) => {
      const network = site.answers['/network']
      for (const device of network.devices) Object.assign(device, { name, called: name, announced_names: [name], maker: name, model: name })
      for (const mac of network.macs) mac.name = name
    }))
  }

  test('The buttons on a risk and on a device can be reached', () => onAPhone(390, async (page) => {
    for (const [menu, name] of [['Risk Register', 'Delete risk Old laptop has no updates'], ['Asset Inventory', 'Edit Front desk laptop'], ['Asset Inventory', 'Delete Front desk laptop']]) {
      await page.click(menu, 'aside')
      const box = `document.querySelector('main [aria-label="${name}"]')?.getBoundingClientRect()`
      await page.until(`the “${name}” button`, () => page.run<boolean>(`Boolean(${box})`))
      assert.ok(await page.run<boolean>(`${box}.right <= innerWidth && ${box}.left >= 0`), name)
    }
    assert.match(await page.run<string>(`getComputedStyle(document.querySelector('td[data-label=Status]'), '::before').content`), /Status/)
  }))

  test('On a wide screen they are still tables', async () => {
    const site = await startSite()
    const page = await browser.newPage()
    try {
      await page.open(site.url)
      for (const menu of ['Risk Register', 'Asset Inventory']) {
        await page.click(menu, 'aside')
        await page.until('a table', () => page.run<boolean>(`Boolean(document.querySelector('main td'))`))
        assert.equal(await page.run(`getComputedStyle(document.querySelector('main td')).display`), 'table-cell', menu)
      }
    } finally {
      await page.close()
      site.stop()
    }
  })
})
