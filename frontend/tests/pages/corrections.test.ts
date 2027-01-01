// Mistakes can be corrected: a risk, your own name, someone else's name. And
// turning off someone's two-step asks for the code in a proper field.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function on(menu: string, prepare: (site: Site) => void, check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  prepare(site)
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click(menu, 'aside')
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

/** Type into the box with this label, as React expects. */
const type = (page: Page, label: string, text: string) => page.run(`{
  const label = [...document.querySelectorAll('label')].find((l) => l.innerText.trim() === ${JSON.stringify(label)})
  const box = document.getElementById(label.htmlFor)
  const kind = box instanceof HTMLTextAreaElement ? HTMLTextAreaElement : box instanceof HTMLSelectElement ? HTMLSelectElement : HTMLInputElement
  Object.getOwnPropertyDescriptor(kind.prototype, 'value').set.call(box, ${JSON.stringify(text)})
  box.dispatchEvent(new Event(kind === HTMLSelectElement ? 'change' : 'input', { bubbles: true }))
}`)
const valueOf = (page: Page, label: string) => page.run(`document.getElementById(
  [...document.querySelectorAll('label')].find((l) => l.innerText.trim() === ${JSON.stringify(label)}).htmlFor).value`)
const saved = (site: Site, page: Page, to: string) => page.until(to, async () => site.sent.some((one) => one.to === to))
const what = (site: Site, to: string) => site.sent.filter((one) => one.to === to).map((one) => one.body)

const SAM = { role: 'member', is_active: true, must_change_password: false, created_at: '2026-12-01T00:00:00Z',
  last_login_at: null, two_step_enabled_at: '2026-12-02T00:00:00Z' }

describe('Correcting a mistake', { concurrency: 4 }, () => {
  test('a risk opens with what it says now, and is saved, not added again', () => on('Risk Register', (site) => {
    site.answers['PATCH /risks/1'] = { ...site.answers['/risks'][0], title: 'Old laptop, no updates', likelihood: 'low' }
  }, async (site, page) => {
    await page.click('Edit risk Old laptop has no updates')
    await page.shows('Edit this risk')
    assert.equal(await valueOf(page, 'Risk title'), 'Old laptop has no updates')
    assert.equal(await valueOf(page, 'Description'), 'It stopped getting them.')
    assert.equal(await valueOf(page, 'Likelihood'), 'high')
    await type(page, 'Risk title', 'Old laptop, no updates')
    await type(page, 'Likelihood', 'low')
    await page.click('Save changes')
    await page.until('the form to close', async () => !(await page.text()).includes('Edit this risk'))
    await page.shows('Old laptop, no updates')
    assert.deepEqual(what(site, 'PATCH /risks/1'), [{ title: 'Old laptop, no updates', description: 'It stopped getting them.',
      likelihood: 'low', impact: 'high', status: 'open', action: '' }])
    assert.deepEqual(what(site, 'POST /risks'), [])
  }))

  test('a new risk starts empty after looking at an old one', () => on('Risk Register', () => {}, async (_site, page) => {
    await page.click('Edit risk Old laptop has no updates')
    await page.shows('Edit this risk')
    await page.click('Cancel')
    await page.click('Add Risk')
    await page.shows('Document a Security Risk')
    assert.equal(await valueOf(page, 'Risk title'), '')
  }))

  test('a risk that can’t be saved says so in the form, and keeps what you typed', () => on('Risk Register', () => {}, async (_site, page) => {
    await page.click('Edit risk Old laptop has no updates')
    await page.shows('Edit this risk')
    await type(page, 'Risk title', 'Typed')
    await page.click('Save changes')
    await page.until('an error inside the form', () => page.run('Boolean(document.querySelector("form [role=alert]")?.innerText.trim())'))
    assert.equal(await valueOf(page, 'Risk title'), 'Typed')
  }))

  test('your own name changes everywhere on the page', () => on('Account', (site) => {
    site.answers['/invites'] = [] // each names who made it, as it was when the page loaded
    site.answers['PATCH /auth/me'] = { ...site.answers['/auth/status'].user, name: 'Sam Newname' }
  }, async (site, page) => {
    await page.shows('Last sign-in:') // the People list has loaded
    await page.click('Change your name')
    await type(page, 'Your name', '   ')
    await page.click('Save name')
    await page.shows('Enter a name.')
    await type(page, 'Your name', ' Sam Newname ')
    await page.click('Save name')
    await page.shows('Sam Newname')
    await page.until('the old name to go', async () => !(await page.text()).includes('Sam Example'))
    assert.deepEqual(what(site, 'PATCH /auth/me'), [{ name: 'Sam Newname' }])
  }))

  test('an owner can rename someone else', () => on('Account', (site) => {
    site.answers['/users'].push({ ...SAM, id: 2, name: 'Kim Typo', email: 'kim@example.com' })
    site.answers['PATCH /users/2'] = { ...SAM, id: 2, name: 'Kim Right', email: 'kim@example.com' }
  }, async (site, page) => {
    await page.click('Change the name of Kim Typo')
    await type(page, 'New name for Kim Typo', 'Kim Right')
    await page.click('Save name')
    await page.shows('Kim Right')
    assert.deepEqual(what(site, 'PATCH /users/2'), [{ name: 'Kim Right' }])
  }))

  test('turning off someone’s two-step: a proper code field, and a second try', () => on('Account', (site) => {
    site.answers['/users'].push({ ...SAM, id: 2, name: 'Kim', email: 'kim@example.com' })
  }, async (site, page) => {
    await page.click('Turn off two-step sign-in for Kim')
    await page.shows('Turn off two-step sign-in for Kim?')
    assert.equal(await page.run('document.activeElement.autocomplete'), 'one-time-code')
    await page.click('Cancel')
    assert.deepEqual(site.sent.filter((one) => one.to.includes('two-step')), [])

    await page.click('Turn off two-step sign-in for Kim')
    await type(page, 'Your own two-step code', '000000')
    await page.click('Turn off two-step', 'form')
    await page.until('the reason', () => page.run('Boolean(document.activeElement.closest("form").querySelector("[role=alert]").innerText.trim())'))
    site.answers['POST /users/2/two-step/disable'] = { ...SAM, id: 2, name: 'Kim', email: 'kim@example.com', two_step_enabled_at: null }
    await type(page, 'Your own two-step code', '123456')
    await page.click('Turn off two-step', 'form')
    await page.shows('Two-step off')
    await saved(site, page, 'POST /users/2/two-step/disable')
    assert.deepEqual(what(site, 'POST /users/2/two-step/disable').at(-1), { code: '123456' })
  }))
})
