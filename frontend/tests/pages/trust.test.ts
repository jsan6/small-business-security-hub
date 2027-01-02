// "What Security Hub can and can't see": public, honest, and the same table as on the Account page.
// That the table is true is checked on the real server, in backend/tests/test_who_sees_what.py.
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { look } from './audit.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

async function visit(address: string, check: (page: Page, site: Site) => Promise<void>, { phone = 0, signedIn = false, prepare = (() => {}) as (site: Site) => void } = {}) {
  const site = await startSite()
  if (!signedIn) site.answers['/auth/status'] = { setup_required: false, signup_open: true, reset_by_email: 'unavailable', user: null }
  prepare(site)
  const page = await browser.newPage()
  try {
    await page.still()
    if (phone) await page.phone(phone)
    await page.open(site.url + address)
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
const table = (page: Page) => page.run<string[][]>(`[...document.querySelectorAll('table tr')].filter((row) => row.closest('table').caption.textContent === 'Who can see and change what').map((row) => [...row.cells].map((cell) => cell.textContent))`)

describe('What we can see', { concurrency: 4 }, () => {
  for (const profile of ['personal', 'business']) test(`who sees what is the Account page’s own table (${profile})`, async () => {
    let onAccount: string[][] = []
    await visit('', async (page) => {
      await page.click('Account', 'aside')
      await page.shows('Who can see what')
      await page.until('the kind of workspace', async () => (await page.text()).includes(profile === 'personal' ? 'Nobody outside your home' : 'Nobody outside this workspace'))
      onAccount = await table(page)
    }, { signedIn: true, prepare: (site) => { site.answers['/workspace'].profile = profile } })
    await visit('trust', async (page) => {
      await page.shows('What it never sees')
      await page.click(profile === 'personal' ? 'At home' : 'In a business')
      const here = await table(page)
      assert.ok(here.length > 10)
      assert.deepEqual(here, onAccount)
    })
  })

  test('without the server it says only what’s true everywhere', () => visit('trust', async (page) => {
    await page.shows('on the computer or server this Security Hub runs on')
  }, { prepare: (site) => { site.failing.set('/privacy', 'error') } }))

  test('it’s linked from signing up, the check, and the bottom of every page', async () => {
    const links = (page: Page) => page.run<number>(`document.querySelectorAll('a[href="/trust"]').length`)
    for (const [address, words] of [['', 'Forgot your password?'], ['check', 'How well are you protected?'], ['hacked', 'step by step'], ['help', 'All help pages'], ['privacy', 'how to delete it']]) {
      await visit(address, async (page) => {
        await page.shows(words)
        assert.equal(await links(page), 1, address || 'sign in')
        if (address) return
        await page.click('Create an account')
        await page.shows('Create your account')
        assert.equal(await links(page), 2, 'sign up')
      })
    }
    await visit('', async (page) => {
      await page.shows('Security Hub ·')
      assert.equal(await links(page), 1, 'the app')
    }, { signedIn: true })
  })

  test('on a phone, in both colors', () => visit('trust', async (page) => {
    await page.shows('You don’t have to believe us')
    assert.deepEqual(await look(page), [])
  }, { phone: 360 }))
})
