// A link that couldn't be checked isn't called broken, and long lists are
// complete. In a real browser, on the built app:
// npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Failure, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function withApp(check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  const page = await browser.newPage()
  try {
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

const LINKS = [
  {
    name: 'invite', hash: '#invite=made-up', path: '/invites/check', works: 'Rivera household',
    answer: { workspace_name: 'Rivera household', role: 'member', expires_at: '2027-01-06T12:00:00Z' },
    broken: 'This invite link doesn\'t work', unsure: 'We couldn\'t check your invite yet',
  },
  {
    name: 'sign-up link', hash: '#signup=made-up', path: '/auth/signup-links/check', works: 'Create your account',
    answer: { expires_at: '2027-01-06T12:00:00Z' },
    broken: 'This sign-up link doesn\'t work', unsure: 'We couldn\'t check your sign-up link yet',
  },
]

describe('Opening a link', { concurrency: 4 }, () => {
  for (const { name, hash, path, answer, works, broken, unsure } of LINKS) {
    for (const how of ['dropped', 'error'] as Failure[]) {
      test(`${name}: when the check fails (${how}), it says so, and Try again finds that it works`, () => withApp(async (site, page) => {
        site.answers['/auth/status'].user = null
        site.answers[`POST ${path}`] = answer
        site.failing.set(path, how)
        await page.open(site.url + hash)
        await page.shows(unsure)
        site.failing.clear()
        await page.click('Try again')
        await page.shows(works)
        assert.ok(!(await page.seen()).join('\n').includes(broken))
      }))
    }

    test(`${name}: when Security Hub says no, it says the link doesn't work`, () => withApp(async (site, page) => {
      site.answers['/auth/status'].user = null
      await page.open(site.url + hash) // nothing recorded: a 404
      await page.shows(broken)
      await page.shows('Go to sign in')
      assert.ok(!(await page.text()).includes('Try again'))
    }))
  }
})

test('With 120 assets, all of them are counted, listed and found', () => withApp(async (site, page) => {
  const [first] = site.answers['/assets'].items
  const items = Array.from({ length: 120 }, (_, index) => ({ ...first, id: index + 1, name: `Laptop number ${index + 1}` }))
  site.answers['/assets'] = (asked: URLSearchParams) => {
    const skip = Number(asked.get('skip'))
    return { items: items.slice(skip, skip + Number(asked.get('limit'))), total: 120, skip, limit: Number(asked.get('limit')) }
  }
  await page.open(site.url)
  // The Overview only shows the newest few.
  await page.shows('Laptop number 120')
  assert.equal(await page.run('document.querySelectorAll("main [title=\'Edit asset\']").length'), 5)
  assert.ok(!(await page.text()).includes('Laptop number 115'))
  await page.click('Asset Inventory', 'aside')
  await page.shows('Total Assets\n\n120')
  await page.shows('120 of 120 assets displayed')
  assert.ok((await page.text()).includes('Laptop number 119'))
}))
