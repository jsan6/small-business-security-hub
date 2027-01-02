// The Account page in three parts, with the password form folded until it's wanted.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function onAccount(check: (page: Page, site: Site) => Promise<void>) {
  const site = await startSite()
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Account', 'aside')
    await page.shows('Your account')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
const focused = (page: Page) => page.run<string>('document.activeElement?.id ?? ""')

test('three parts, and each button goes to its part', () => onAccount(async (page) => {
  const jumps = await page.run<string[]>(`[...document.querySelectorAll('nav[aria-label="On this page"] button')].map((one) => one.innerText)`)
  assert.deepEqual(jumps, ['You', 'People and workspace', 'Your data'])
  for (const [name, id] of [['Your data', 'account-data'], ['You', 'account-you'], ['People and workspace', 'account-people']]) {
    await page.click(name, 'nav[aria-label="On this page"]')
    await page.until(`focus on ${name}`, async () => await focused(page) === id)
  }
  const inPart = (heading: string) => page.run<string>(`[...document.querySelectorAll('main h2')].find((one) => one.innerText === ${JSON.stringify(heading)})?.closest('[role=group]')?.getAttribute('aria-labelledby')`)
  assert.equal(await inPart('Password'), 'account-you')
}))

test('the password form opens when asked for', () => onAccount(async (page) => {
  const boxes = () => page.run<number>(`document.querySelectorAll('section[aria-labelledby=password-heading] input').length`)
  assert.equal(await boxes(), 0)
  await page.click('Change password')
  await page.until('the form', async () => await boxes() >= 3)
}))
