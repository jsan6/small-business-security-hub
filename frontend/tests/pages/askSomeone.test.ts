// An owner asks someone to look at one checklist item: it becomes a task for
// that person, due in a week, which is what puts it in their bell.
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

const person = (id: number, name: string, email: string, more = {}) => ({
  id, name, email, role: 'member', is_active: true, must_change_password: false, created_at: '2026-12-01T00:00:00Z', last_login_at: null, ...more,
})
const KIM = person(2, 'Kim Example', 'kim@example.com')

async function onChecklist(people: object[], check: (site: Site, page: Page, title: string) => Promise<void>, prepare?: (site: Site) => void) {
  const site = await startSite()
  const page = await browser.newPage()
  site.answers['/users'].push(...people)
  site.answers['POST /remediation'] = {}
  prepare?.(site)
  try {
    await page.open(site.url)
    await page.click('Security Assessments', 'aside')
    await page.shows('Show me how')
    const title = await page.run<string>(`document.querySelector('main li p.font-medium').innerText`)
    await check(site, page, title)
  } finally {
    await page.close()
    site.stop()
  }
}
const BUTTON = `[...document.querySelectorAll('main button')].find((b) => /^Ask someone/.test(b.innerText))`
const openIt = async (page: Page) => {
  await page.until('Ask someone', () => page.run(`Boolean(${BUTTON})`))
  await page.run(`${BUTTON}.click()`)
}
const tasks = (site: Site) => site.sent.filter((one) => one.to === 'POST /remediation').map((one) => one.body)

describe('Ask someone', { concurrency: 4 }, () => {
  test('the person gets a task with their name on it, due in 7 days', () => onChecklist([KIM], async (site, page, title) => {
    await openIt(page)
    await page.click('Ask')
    await page.shows('Asked Kim Example.')
    const due = await page.run(`(() => { const d = new Date(); d.setDate(d.getDate() + 7); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, '0')).join('-') })()`)
    const [{ description, ...task }] = tasks(site)
    assert.deepEqual(task, { title: `Check: ${title}`, owner: 'Kim Example', due_date: due, priority: 'medium', status: 'todo' })
    assert.match(String(description), /^Sam Example asked you/)
  }))

  test('two people with one name are told apart by email', () => onChecklist([KIM, person(3, 'kim example', 'other@example.com')], async (site, page) => {
    await openIt(page)
    await page.run(`(() => { const s = document.querySelector('main li select'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, 'other@example.com'); s.dispatchEvent(new Event('change', { bubbles: true })) })()`)
    await page.click('Ask')
    await page.shows('Asked kim example.')
    assert.equal(tasks(site)[0].owner, 'other@example.com')
  }))

  test('nobody is asked twice for the same thing', () => onChecklist([KIM], async (site, page, title) => {
    site.answers['/remediation'] = [{ ...site.answers['/remediation'][0], title: `Check: ${title}`, owner: 'KIM@example.com', status: 'in_progress' }]
    await openIt(page)
    await page.click('Ask')
    await page.shows('Kim Example has already been asked')
    assert.deepEqual(tasks(site), [])
  }))

  test('but they can be asked again once it’s done', () => onChecklist([KIM], async (site, page, title) => {
    site.answers['/remediation'] = [{ ...site.answers['/remediation'][0], title: `Check: ${title}`, owner: KIM.name, status: 'done' }]
    await openIt(page)
    await page.click('Ask')
    await page.shows('Asked Kim Example.')
    assert.equal(tasks(site).length, 1)
  }))

  test('if it fails, it says that nobody was asked', () => onChecklist([KIM], async (_site, page) => {
    await openIt(page)
    await page.click('Ask')
    await page.until('the problem', async () => /nobody was asked|Request failed|error/i.test(await page.run('document.querySelector("main li [role=alert]")?.innerText ?? ""')))
    assert.ok(!(await page.text()).includes('Asked Kim'))
  }, (site) => { site.failing.set('/remediation', 'error') }))

  test('it isn’t there with nobody to ask, or for members', async () => {
    const gone = async (_: Site, page: Page) => {
      await new Promise((resolve) => setTimeout(resolve, 300))
      assert.equal(await page.run(`Boolean(${BUTTON})`), false)
    }
    await onChecklist([person(4, 'Gone Example', 'gone@example.com', { is_active: false })], gone)
    await onChecklist([KIM], async (site, page) => {
      await gone(site, page)
      assert.ok(!site.asked.includes('/users'))
    }, (site) => {
      const me = site.answers['/auth/status']
      ;(me.user ?? me).role = 'member'
    })
  })
})
