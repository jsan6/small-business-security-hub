// Downloading your data or the audit log asks for the password again, and the
// two-step code when it's on. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const ONE = {
  audit: { menu: 'Audit Log', open: 'Export all events (CSV)', send: 'Export', to: 'POST /audit/export.csv', form: 'Download the audit log' },
  account: { menu: 'Account', open: 'Download my data (JSON)', send: 'Download', to: 'POST /account/export', form: 'Download your data' },
  workspace: { menu: 'Account', open: 'Download my data (JSON)', send: 'Download', to: 'POST /workspace/export', form: 'Download your data' },
}

async function onForm(what: keyof typeof ONE, twoStep: boolean, check: (site: Site, page: Page, form: string) => Promise<void>) {
  const { menu, open, form } = ONE[what]
  const site = await startSite()
  Object.assign(site.answers['/auth/status'].user, { two_step_enabled_at: twoStep ? '2026-12-30T03:44:24Z' : null, role: what === 'account' ? 'member' : 'owner' })
  site.answers['/workspace/deletion'] = { confirm_name: 'Personal', you_are_admin: false, members: [{ name: 'Pat', email: 'pat@example.com', role: 'owner' }], counts: [] }
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click(menu, 'aside')
    if (what === 'workspace') await page.click('See what would be deleted')
    // Files must not land in anyone's Downloads.
    await page.run(`window.saved = []; HTMLAnchorElement.prototype.click = function () { window.saved.push(this.download) }`)
    await page.click(open)
    await check(site, page, `form[aria-label="${form}"]`)
  } finally {
    await page.close()
    site.stop()
  }
}

async function type(page: Page, form: string, name: string, value: string) {
  const box = `[...document.querySelectorAll(${JSON.stringify(form + ' label')})].find((label) => label.innerText.trim() === ${JSON.stringify(name)})?.control`
  await page.until(`a “${name}” box`, () => page.run<boolean>(`Boolean(${box})`))
  await page.run(`{ const box = ${box}
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, ${JSON.stringify(value)})
    box.dispatchEvent(new Event('input', { bubbles: true })) }`)
}

describe('Downloads ask for the password again', { concurrency: 4 }, () => {
  for (const what of ['audit', 'account', 'workspace'] as const) {
    const { to, send } = ONE[what]
    test(`${what}: nothing is sent until the password and code are in`, () => onForm(what, true, async (site, page, form) => {
      site.answers[to] = 'made up'
      await type(page, form, 'Your password', 'made up words')
      assert.equal(await page.run(`document.querySelector('${form} button[type=submit]').disabled`), true)
      await type(page, form, 'Two-step code', ' 123456 ')
      assert.ok(!site.asked.includes(to.slice(5)))
      await page.click(send, form)
      await page.until('the file', () => page.run<boolean>('window.saved.length === 1'))
      assert.deepEqual(site.sent.filter((one) => one.to === to).map((one) => one.body), [{ password: 'made up words', code: '123456' }])
      await page.until('the form to close', async () => !(await page.run<boolean>(`Boolean(document.querySelector('${form}'))`)))
    }))

    test(`${what}: the reason is shown when it’s refused, and nothing is saved`, () => onForm(what, false, async (site, page, form) => {
      site.failing.set(to.slice(5), { status: 400, detail: 'That password isn’t right.' })
      await type(page, form, 'Your password', 'wrong')
      await page.click(send, form)
      await page.shows('That password isn’t right.')
      assert.deepEqual(await page.run('window.saved'), [])
    }))
  }

  test('the audit log’s filters go along', () => onForm('audit', false, async (site, page, form) => {
    site.answers[ONE.audit.to] = 'made up'
    await page.run(`{ const box = [...document.querySelectorAll('main select')][0], choice = box.options[1].value
      Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(box, choice); box.dispatchEvent(new Event('change', { bubbles: true })) }`)
    await page.shows('Export matching events (CSV)')
    await type(page, form, 'Your password', 'made up words')
    await page.click('Export', form)
    await page.until('the file', () => page.run<boolean>('window.saved.length === 1'))
    const url = await page.run<string>(`performance.getEntriesByType('resource').map((one) => one.name).find((name) => name.includes('export.csv'))`)
    assert.ok(new URL(url).searchParams.get('category'), url)
    assert.ok(!url.includes('made'), 'the password is in the address')
  }))
})
