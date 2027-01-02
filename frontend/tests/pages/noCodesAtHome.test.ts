// A household never sees checklist codes such as PA-01, and isn't asked to make one up. A business does:
// it may have to refer to them.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { look } from './audit.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

const CODE = /\b[A-Z]{2,10}-\d{1,4}\b/
const TITLE = 'Your main email account uses two-step sign-in'

async function on(profile: 'personal' | 'business', check: (page: Page, site: Site) => Promise<void>, phone = 0) {
  const site = await startSite()
  const [control_key, title] = profile === 'personal' ? ['PA-01', TITLE] : ['AC-01', 'Admin accounts use two-step sign-in']
  site.answers['/workspace'].profile = profile
  site.answers['/assessments'] = [{ ...site.answers['/assessments'][0], control_key, title, status: 'not_in_place' }, { ...site.answers['/assessments'][0], id: 2, control_key: 'OWN-1', title: 'The spare key is somewhere safe' }]
  site.answers['/remediation'] = [{ ...site.answers['/remediation'][0], control_key, risk_id: null }]
  site.answers['POST /assessments'] = { ...site.answers['/assessments'][0], id: 3, control_key: 'OWN-2', title: 'The shed is locked' }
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
const open = async (page: Page, name: string, shown: string, phone = 0) => {
  if (phone) await page.click('Open menu')
  await page.click(name, 'aside')
  await page.shows(shown)
}
/** Everything on the page, also what's in lists to choose from and what's read on hover. */
const words = (page: Page) => page.run<string>(`[document.body.innerText, ...[...document.querySelectorAll('option')].map((e) => e.textContent), ...[...document.querySelectorAll('[title]')].map((e) => e.title)].join(' | ')`)

async function everywhere(page: Page, check: (text: string, where: string) => void) {
  await open(page, 'Checklist', 'Your checklist')
  check(await words(page), 'the checklist')
  await page.click('Update')
  await page.shows('Is this done?')
  check(await words(page), 'an answer')
  await page.click('Close form')
  await open(page, 'To do', 'Your tasks')
  check(await words(page), 'a task')
  await page.click('New task')
  await page.shows('Linked checklist item')
  check(await words(page), 'the task form')
  await page.key('Escape')
  await open(page, 'Reports', 'Gaps')
  check(await words(page), 'the report')
  await page.run(`window.__made = null; URL.createObjectURL = (blob) => { window.__made = blob.text(); return 'blob:x' }; HTMLAnchorElement.prototype.click = () => {}`)
  await page.click('Text file')
  check(await page.run<string>('window.__made'), 'the text file')
}

describe('Checklist codes', { concurrency: 3 }, () => {
  test('a household sees none, anywhere', () => on('personal', (page) => everywhere(page, (text, where) => assert.doesNotMatch(text, CODE, where))))

  test('a business still does', () => on('business', (page) => everywhere(page, (text, where) => assert.match(text, CODE, where))))

  test('a task at home says which item it’s from, in words', () => on('personal', async (page) => {
    await open(page, 'To do', 'Your tasks')
    assert.ok((await page.text()).includes(TITLE))
  }))

  for (const phone of [0, 375]) test(`adding your own item at home asks for no code${phone ? ' (phone)' : ''}`, () => on('personal', async (page, site) => {
    await open(page, 'Checklist', 'Your checklist', phone)
    await page.click('Add your own item')
    await page.shows('What should be true?')
    assert.ok(!(await page.text()).includes('A short code for it'))
    assert.deepEqual(await look(page), [])
    await page.run(`(() => {
      const box = document.getElementById('assessment-control-title')
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, 'The shed is locked')
      box.dispatchEvent(new Event('input', { bubbles: true }))
      document.querySelector('dialog input[type=radio]').click()
      document.querySelector('dialog form button[type=submit]').click()
    })()`)
    await page.until('it to be saved', async () => site.sent.some((one) => one.to === 'POST /assessments'))
    // OWN-1 is taken already.
    assert.equal(site.sent.find((one) => one.to === 'POST /assessments')!.body.control_key, 'OWN-2')
  }, phone))

  test('at work it does ask', () => on('business', async (page) => {
    await open(page, 'Checklist', 'Your checklist')
    await page.click('Add your own item')
    await page.shows('A short code for it')
  }))
})
