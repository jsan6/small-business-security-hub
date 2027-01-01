// The emergency kit, from the Guides page. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function onKit(check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  const mine = site.answers['/auth/status'].user.id
  const account = site.answers['/online-accounts'].accounts[0]
  site.answers['/online-accounts'] = { people: [], accounts: [
    { ...account, id: 1, user_id: mine, name: 'My bank', importance: 'high' }, { ...account, id: 2, user_id: mine, name: 'A forum', importance: 'low' },
    { ...account, id: 3, user_id: mine + 1, name: 'Someone else’s bank', importance: 'high' }] }
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Guides', 'aside')
    await page.click('Make the page')
    await page.shows('Nothing you type here is saved or sent')
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}
const type = (page: Page, id: string, value: string) => page.run(`(() => {
  const box = document.getElementById('kit-${id}')
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, ${JSON.stringify(value)})
  box.dispatchEvent(new Event('input', { bubbles: true }))
})()`)
const printed = (page: Page) => page.run<string>(`document.querySelector('main article').innerText`)

test('what’s typed is on the page to print, and nowhere else', () => onKit(async (site, page) => {
  assert.equal(await page.run('document.activeElement.innerText'), 'Emergency kit')
  const before = site.sent.length
  await type(page, 'codes', 'In the blue folder')
  await page.until('it on the page', async () => (await printed(page)).includes('In the blue folder'))
  await page.run('window.print = () => { window.printed = true }')
  await page.click('Print')
  assert.equal(await page.run('window.printed'), true)
  assert.ok(!JSON.stringify(site.sent.slice(before)).includes('blue folder'))
  assert.equal(await page.run('JSON.stringify([{ ...localStorage }, { ...sessionStorage }]).includes("blue folder")'), false)
  await page.click('Back to Guides')
  await page.click('Make the page')
  assert.equal(await page.run(`document.getElementById('kit-codes').value`), '')
}))

test('something that looks like a password isn’t printed', () => onKit(async (_site, page) => {
  await type(page, 'manager', 'Tr0ub4dor&3')
  await page.shows('This looks like a password, PIN or code')
  assert.ok(!(await printed(page)).includes('Tr0ub4dor'))
}))

test('account names only when asked for, and only your own important ones', () => onKit(async (_site, page) => {
  await page.shows('Whoever finds the page can read them too.')
  assert.ok(!(await printed(page)).includes('My bank\n') && !(await printed(page)).includes('Accounts that matter most'))
  await page.run(`document.querySelector('main form input[type=checkbox]').click()`)
  await page.until('them on the page', async () => (await printed(page)).includes('Accounts that matter most'))
  const text = await printed(page)
  assert.ok(text.includes('My bank') && !text.includes('A forum') && !text.includes('Someone else'))
}))
