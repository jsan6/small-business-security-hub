// A viewer looks and changes nothing. The server refuses them (backend/tests/test_who_may_call.py);
// here, that they aren't shown buttons that would only be refused.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { look } from './audit.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

const PAGES = ['Overview', 'Things you own', 'Checklist', 'Risks', 'To do', 'Device checks', 'Online accounts'] as const
/** What would change something, by its words or what a screen reader says. */
const CHANGES = /^(add|new task|edit|delete|remove|rename|change |answer$|update$|make a task$|just bought|check now|check again|start the check-up|done$|ask )/i

async function as(role: string, check: (page: Page, site: Site) => Promise<void>, { profile = 'personal', phone = 0, empty = false } = {}) {
  const site = await startSite()
  Object.assign(site.answers['/auth/status'].user, { role, is_admin: false })
  site.answers['/workspace'].profile = profile
  for (const device of site.answers['/mobile-devices']) device.can_manage = role !== 'viewer'
  // A gap with no plan yet, so the To do page suggests a task for it.
  const [risk] = site.answers['/risks']
  site.answers['/risks'].push({ ...risk, id: 2, title: 'Nobody has a spare key' })
  if (empty) site.answers['/overview'] = { ...site.answers['/overview'], score: null, up: null, history: [] }
  if (role !== 'owner') for (const closed of ['/users', '/invites', '/network', '/backups', '/audit', '/sign-ins']) site.failing.set(closed, { status: 403, detail: 'Only an owner can do this' })
  const page = await browser.newPage()
  try {
    await page.still()
    if (phone) await page.phone(phone)
    await page.open(site.url)
    await page.shows('Security score')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}

async function go(page: Page, name: string, phone = 0) {
  if (phone) await page.click('Open menu')
  await page.click(name, 'aside')
  await page.until(name, () => page.run<boolean>(`document.querySelector('main h1')?.innerText.trim().length > 0 && !document.querySelector('main').innerText.includes('Loading')`))
}

const controls = (page: Page) => page.run<string[]>(`[...document.querySelectorAll('main button, main select')].filter((e) => e.checkVisibility())
  .map((e) => (e.getAttribute('aria-label') || e.innerText || e.title).trim())`)
const changing = async (page: Page) => (await controls(page)).filter((name) => CHANGES.test(name) || /^Status for /.test(name))

describe('Someone who only looks', { concurrency: 4 }, () => {
  for (const profile of ['personal', 'business']) {
    test(`${profile}: no page shows a viewer a button that changes something`, () => as('viewer', async (page, site) => {
      for (const name of PAGES) {
        await go(page, name)
        assert.deepEqual(await changing(page), [], name)
      }
      assert.deepEqual(site.sent.map((one) => one.to).filter((to) => !to.startsWith('POST /usage')), [])
    }, { profile }))

    test(`${profile}: a member still has them`, () => as('member', async (page) => {
      await go(page, 'To do')
      assert.ok((await changing(page)).includes('Make a task'))
      for (const name of PAGES.filter((one) => one !== 'Device checks')) {
        await go(page, name)
        assert.notDeepEqual(await changing(page), [], name)
      }
    }, { profile }))
  }

  test('before there’s a score, they aren’t told to go and get one', () => as('viewer', async (page) => {
    await page.shows('It starts with the first answer on the checklist.')
    assert.doesNotMatch(await page.text(), /Answer one question|Start the checklist|Lay your first stone/)
  }, { empty: true }))

  test('they can read a task’s status, and the menu says who they are', () => as('viewer', async (page, site) => {
    await go(page, 'To do')
    await page.shows(site.answers['/remediation'][0].title)
    assert.match(await page.run<string>(`document.querySelector('main').innerText`), /To do|In progress|Done|Waiting/)
    assert.match(await page.run<string>(`document.querySelector('aside').innerText`), /Viewer/)
  }))

  test('an owner can invite one, and reads what it means', () => as('owner', async (page) => {
    await go(page, 'Account')
    await page.shows('Viewers can’t change it.')
    await page.click('Invite with a link')
    await page.shows('Sees what a member sees, and changes nothing but their own sign-in and settings.')
    assert.deepEqual(await page.run(`[...document.querySelectorAll('input[name=invite-role]')].map((e) => [e.value, e.checked])`), [['viewer', false], ['member', true], ['owner', false]])
    await page.run(`document.querySelector('input[name=invite-role][value=viewer]').click()`)
    assert.deepEqual(await look(page), [])
  }))

  test('on a phone: every page fits and reads well, in light and dark', () => as('viewer', async (page) => {
    for (const name of PAGES) {
      await go(page, name, 375)
      assert.deepEqual(await look(page), [], name)
      assert.ok(await page.run<boolean>('document.documentElement.scrollWidth <= innerWidth'), name)
    }
  }, { phone: 375 }))
})
