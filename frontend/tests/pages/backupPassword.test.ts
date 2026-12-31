// Downloading and restoring a backup ask for the password again, and the
// two-step code when it's on. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

const NEWEST = 'security-hub-manual-20261230-090000.db'
const DOWNLOAD = `POST /backups/${NEWEST}/download`
const PERMISSION = 'POST /backups/restore/permission'
const RESTORE = 'POST /backups/restore'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function onAccount(twoStep: boolean, check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  site.answers['/auth/status'].user.two_step_enabled_at = twoStep ? '2026-12-30T03:44:24Z' : null
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Account', 'aside')
    await page.shows('Restore from a backup')
    // Remember what was sent with each request, and don't leave files in anyone's Downloads.
    await page.run(`{ window.headers = []; window.saved = []
      const set = XMLHttpRequest.prototype.setRequestHeader
      XMLHttpRequest.prototype.setRequestHeader = function (name, value) { window.headers.push(name + ': ' + value); return set.call(this, name, value) }
      HTMLAnchorElement.prototype.click = function () { window.saved.push(this.download) } }`)
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

const field = (form: string, name: string) => `[...document.querySelectorAll(${JSON.stringify(form + ' label')})]
  .find((label) => label.innerText.trim() === ${JSON.stringify(name)})?.control`
async function type(page: Page, form: string, name: string, value: string) {
  await page.until(`a “${name}” box`, () => page.run<boolean>(`Boolean(${field(form, name)})`))
  await page.run(`{ const box = ${field(form, name)}
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, ${JSON.stringify(value)})
    box.dispatchEvent(new Event('input', { bubbles: true })) }`)
}
const has = (page: Page, form: string, name: string) => page.run<boolean>(`Boolean(${field(form, name)})`)
const sentTo = (site: Site, to: string) => site.sent.filter((one) => one.to === to).map((one) => one.body)

const FORM = `form[aria-label="Download ${NEWEST}"]`
const RESTORE_FORM = 'form[aria-labelledby="restore-heading"]'
/** Choose a made-up backup file, and tick the box. */
async function choose(page: Page, name = 'my-backup.db') {
  await page.run(`{ const files = new DataTransfer(); files.items.add(new File(['{"made":"up"}'], ${JSON.stringify(name)}))
    const box = document.getElementById('restore-file'); box.files = files.files
    box.dispatchEvent(new Event('change', { bubbles: true })) }`)
  await page.shows(`all current data will be replaced with ${name}`)
  await page.run(`document.querySelector('${RESTORE_FORM} input[type=checkbox]').click()`)
}

describe('Backups ask for the password again', { concurrency: 4 }, () => {
  test('downloading: nothing is sent until the password and code are in', () => onAccount(true, async (site, page) => {
    site.answers[DOWNLOAD] = {}
    await page.run(`document.querySelector('button[aria-label^="Download backup from"]').click()`)
    await type(page, FORM, 'Your password', 'made up words')
    assert.equal(await page.run(`document.querySelector('${FORM} button[type=submit]').disabled`), true)
    await type(page, FORM, 'Two-step code', ' 123456 ')
    assert.deepEqual(sentTo(site, DOWNLOAD), [])
    await page.click('Download this backup')
    await page.shows(`Downloaded ${NEWEST}.`)
    assert.deepEqual(sentTo(site, DOWNLOAD), [{ password: 'made up words', code: '123456' }])
    assert.deepEqual(await page.run('window.saved'), [NEWEST])
    assert.equal(await page.run(`Boolean(document.querySelector('${FORM}'))`), false)
  }))

  test('downloading: the reason is shown when it’s refused, and nothing is saved', () => onAccount(false, async (site, page) => {
    site.failing.set(DOWNLOAD.slice(5), { status: 400, detail: 'That password isn’t right.' })
    await page.run(`document.querySelector('button[aria-label^="Download backup from"]').click()`)
    await type(page, FORM, 'Your password', 'wrong')
    assert.equal(await has(page, FORM, 'Two-step code'), false)
    await page.click('Download this backup')
    await page.shows('That password isn’t right.')
    assert.deepEqual(await page.run('window.saved'), [])
  }))

  test('“Back up now” makes the backup straight away, then asks before downloading it', () => onAccount(false, async (site, page) => {
    site.answers['POST /backups'] = site.answers['/backups'].backups[0]
    await page.click('Back up now and download')
    await page.shows(`Backup made: ${NEWEST}.`)
    await page.until('the password box', () => has(page, FORM, 'Your password'))
    assert.ok(!site.asked.includes(`/backups/${NEWEST}/download`))
    await page.click('Cancel', FORM)
    await page.until('it to close', async () => !(await has(page, FORM, 'Your password')))
  }))

  test('restoring: a refused password sends no file', () => onAccount(true, async (site, page) => {
    site.failing.set(PERMISSION.slice(5), { status: 400, detail: 'That password isn’t right.' })
    await choose(page)
    await page.click('Replace all data with this backup')
    await page.shows('Enter your password.')
    await type(page, RESTORE_FORM, 'Your password', 'wrong')
    await page.click('Replace all data with this backup')
    await page.shows('Enter your two-step code.')
    assert.ok(!site.asked.includes('/backups/restore/permission'))
    await type(page, RESTORE_FORM, 'Two-step code', '123456')
    await page.click('Replace all data with this backup')
    await page.shows('That password isn’t right.')
    assert.ok(!site.asked.includes('/backups/restore'))
  }))

  test('restoring: the permission goes with the file, and the wrong file doesn’t mean typing it all again', () => onAccount(true, async (site, page) => {
    site.answers[PERMISSION] = { permission: 'made-up-permission' }
    site.failing.set(RESTORE.slice(5), { status: 400, detail: 'This file isn’t a Security Hub backup.' })
    await choose(page, 'holiday.db')
    await type(page, RESTORE_FORM, 'Your password', 'made up words')
    await type(page, RESTORE_FORM, 'Two-step code', '123456')
    await page.click('Replace all data with this backup')
    await page.shows('This file isn’t a Security Hub backup.')
    assert.deepEqual(sentTo(site, PERMISSION), [{ password: 'made up words', code: '123456' }])

    await choose(page)
    assert.equal(await has(page, RESTORE_FORM, 'Your password'), false)
    site.failing.delete(RESTORE.slice(5))
    site.answers[RESTORE] = { restored: true, previous_data_backup: 'security-hub-pre-restore-20261231-000000.db' }
    await page.click('Replace all data with this backup')
    await page.shows('All data was restored from my-backup.db')
    assert.equal(sentTo(site, PERMISSION).length, 1)
    assert.equal((await page.run<string[]>('window.headers')).filter((one) => one === 'X-Restore-Permission: made-up-permission').length, 2)
  }))

  test('restoring: after 10 minutes the password is asked for again', () => onAccount(false, async (site, page) => {
    site.answers[PERMISSION] = { permission: 'made-up-permission' }
    site.failing.set(RESTORE.slice(5), { status: 409, detail: 'Enter your password again to restore a backup.' })
    await choose(page)
    await type(page, RESTORE_FORM, 'Your password', 'made up words')
    await page.click('Replace all data with this backup')
    await page.shows('Enter your password again to restore a backup.')
    await page.until('the password box', () => has(page, RESTORE_FORM, 'Your password'))
  }))
})
