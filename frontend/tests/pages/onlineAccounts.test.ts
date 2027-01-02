// The Online accounts page: adding, the steps, and who is told what. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function onPage(prepare: (site: Site) => void, check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  prepare(site)
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Online accounts', 'aside')
    await page.shows('A break-in often starts with an account')
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}
const list = (site: Site) => site.answers['/online-accounts'].accounts
const focused = (page: Page) => page.run<string>('document.activeElement.innerText')

async function fill(page: Page, label: string, value: string) {
  const box = `[...document.querySelectorAll('dialog label')].find((one) => one.innerText.trim() === ${JSON.stringify(label)})?.control`
  await page.until(`a “${label}” box`, () => page.run<boolean>(`Boolean(${box})`))
  await page.run(`{ const box = ${box}
    Object.getOwnPropertyDescriptor(box.constructor.prototype, 'value').set.call(box, ${JSON.stringify(value)})
    box.dispatchEvent(new Event(box.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true })) }`)
}

describe('Online accounts', { concurrency: 4 }, () => {
  test('an account is added without any secret, and read out', () => onPage(() => {}, async (site, page) => {
    site.answers['POST /online-accounts'] = { ...list(site)[0], id: 9, kind: 'carrier', name: 'Our phone plan' }
    await page.click('Add Phone company')
    await page.shows('Never type a password, PIN or code here.')
    assert.equal(await page.run(`document.querySelectorAll('dialog input[type=password]').length`), 0)
    await fill(page, 'Your name for it', '  Our phone plan ')
    await page.click('Save', 'dialog')
    await page.shows('Our phone plan is on your list.')
    await page.until('the focus on it', async () => (await focused(page)) === 'Our phone plan')
    const [{ body }] = site.sent.filter((one) => one.to === 'POST /online-accounts')
    assert.deepEqual(body, { kind: 'carrier', name: 'Our phone plan', sign_in: null, importance: 'high', two_step: 'unknown', recovery: 'unknown', codes_saved: 'unknown', number_lock: 'unknown', user_id: 1 })
  }))

  test('a step that’s done is saved, and the next one shows', () => onPage(() => {}, async (site, page) => {
    site.answers['PATCH /online-accounts/1'] = { ...list(site)[0], two_step: 'app' }
    await page.shows('Next: Check whether two-step sign-in is on')
    await page.click('Show me how: Made-up Savings')
    await page.click('On, with an app')
    await page.shows('Next: Save its recovery codes somewhere safe')
    assert.deepEqual(site.sent.filter((one) => one.to === 'PATCH /online-accounts/1').map((one) => one.body), [{ two_step: 'app' }])
    await page.shows('All with two-step sign-in.')
  }))

  test('when saving fails it says so, and nothing looks done', () => onPage((site) => {
    site.refusing.set('PATCH /online-accounts/1', { status: 404, detail: 'That account isn’t on the list any more.' })
  }, async (_site, page) => {
    await page.click('Show me how: Made-up Savings')
    await page.click('On, with an app')
    await page.shows('That account isn’t on the list any more.')
    await page.shows('Two-step: not checked yet')
  }))

  test('taking one off asks first, and says the account itself stays', () => onPage(() => {}, async (site, page) => {
    site.answers['DELETE /online-accounts/1'] = null
    await page.click('Remove Made-up Savings')
    await page.shows('Take it off this list? The account itself isn’t touched.')
    assert.ok(!site.asked.includes('/online-accounts/1'))
    await page.click('Yes, take it off')
    await page.shows('Made-up Savings is off the list.')
    assert.ok(!(await page.run<string>(`document.querySelector('section[aria-labelledby=accounts-list]').innerText`)).includes('Made-up Savings'))
  }))

  test('an owner and a member are each told who sees the list', async () => {
    await onPage((site) => { list(site)[0].user_id = 2; site.answers['/online-accounts'].people.push({ id: 2, name: 'Robin Lake' }) }, async (_site, page) => {
      await page.shows('You see everyone’s, because you’re an owner.')
      await page.shows('Robin Lake')
      await page.click('Add an account')
      await page.shows('Whose is it?')
    })
    await onPage((site) => { site.answers['/auth/status'].user.role = 'member' }, async (_site, page) => {
      await page.shows('You see only your own. Owners here see them too.')
      await page.click('Add an account')
      await page.shows('Your name for it')
      assert.ok(!(await page.text()).includes('Whose is it?'))
    })
  })

  test('one that can’t be read is never counted as protected', () => onPage((site) => {
    site.answers['/online-accounts'].accounts = [list(site)[1], { ...list(site)[0], unreadable: true, kind: null, name: null, sign_in: null, importance: null, two_step: null, recovery: null, codes_saved: null, number_lock: null }]
  }, async (_site, page) => {
    await page.shows('Its details can’t be read here')
    assert.ok(!(await page.text()).includes('All with two-step sign-in'))
  }))

  test('a phone company shows its own steps, and every phone says so until the number is locked', () => onPage((site) => {
    Object.assign(list(site)[0], { kind: 'carrier', name: 'Our Verizon plan', two_step: 'app', codes_saved: 'yes' })
    site.answers['PATCH /online-accounts/1'] = { ...list(site)[0], number_lock: 'yes' }
  }, async (site, page) => {
    const todo = 'To do: lock its number at the phone company'
    await page.shows('Next: Lock your number, so nobody can move it')
    await page.click('Show me how: Our Verizon plan')
    await page.shows('turn it on for every number')
    assert.equal(await page.run(`document.querySelector('main select').value`), 'verizon')
    await page.run(`{ const box = document.querySelector('main select'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(box, 'att'); box.dispatchEvent(new Event('change', { bubbles: true })) }`)
    await page.shows('swipe to lock')
    const phones = () => page.run<number>(`[...document.querySelectorAll('main summary')].filter((item) => item.innerText === ${JSON.stringify(todo)}).length`)
    await page.click('Device checks', 'aside')
    await page.shows(todo)
    assert.equal(await phones(), site.answers['/mobile-devices'].filter((phone: { kind: string; can_manage: boolean }) => phone.kind !== 'ipad' && phone.can_manage).length)
    await page.click('Online accounts', 'aside')
    await page.click('Show me how: Our Verizon plan')
    await page.click('Every number is locked')
    await page.shows('Our Verizon plan: saved.')
    assert.deepEqual(site.sent.filter((one) => one.to === 'PATCH /online-accounts/1').map((one) => one.body), [{ number_lock: 'yes' }])
    list(site)[0].number_lock = 'yes'
    await page.click('Device checks', 'aside')
    await page.shows('Phones and tablets can’t run the checker')
    await page.until('the phones', () => page.run<boolean>(`[...document.querySelectorAll('main button')].some((item) => /^Check (now|again)$/.test(item.innerText.trim()))`))
    await page.until('the accounts asked for', async () => site.asked.filter((path) => path === '/online-accounts').length >= 4)
    await page.until('no to-do', async () => (await phones()) === 0)
  }))

  test('the security score shows accounts as a part only once they count', () => onPage(() => {}, async (site, page) => {
    await page.shows('Everyone here sees those points, but not which accounts they come from.')
    await page.click('Overview', 'aside')
    await page.shows('Security score')
    const parts = () => page.run<string[]>(`[...document.querySelectorAll('[aria-labelledby="score-heading"] li')].map((item) => item.innerText.replace(/\\s+/g, ' ')).filter((part) => part.startsWith('Online accounts'))`)
    assert.deepEqual(await parts(), [])
    Object.assign(site.answers['/overview'].score, { accounts_points: 8, accounts_max: 10, controls_max: 35 })
    await page.click('Refresh data')
    await page.shows('How well the accounts on your list are protected')
    assert.deepEqual(await parts(), ['Online accounts 8 of 10 How well the accounts on your list are protected'])
    await page.run(`document.querySelector('[aria-labelledby="score-heading"] summary').click()`)
    await page.shows('what you haven’t checked yet doesn’t count either way')
  }))
})
