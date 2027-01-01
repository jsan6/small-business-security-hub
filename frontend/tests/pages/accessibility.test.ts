// The main pages with a keyboard, a screen reader or tired eyes: names, main
// headings, contrast, text size, and forms that hold the keyboard.
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { AUDIT } from './audit.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

async function open(menu: string, check: (page: Page, site: Site) => Promise<void>, width?: number, answers = {}) {
  const site = await startSite()
  Object.assign(site.answers, answers)
  const page = await browser.newPage()
  try {
    await page.still()
    if (width) await page.phone(width)
    await page.open(site.url)
    await page.click(menu, 'aside')
    await page.until('the page to load', async () => !/Loading|Opening…/.test(await page.text()))
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
const PAGES = ['Overview', 'Asset Inventory', 'Online accounts', 'Devices', 'Domain check', 'Security Assessments', 'Risk Register', 'Remediation', 'Guides', 'Reports', 'Audit Log', 'Account', 'Admin', 'Feedback']
const FORMS = [['Asset Inventory', 'Add New Asset'], ['Asset Inventory', 'Add from a spreadsheet'], ['Online accounts', 'Add an account'], ['Risk Register', 'Add Risk'], ['Remediation', 'New Action'], ['Security Assessments', 'Custom Control']]
const focused = (page: Page) => page.run<string>(`(document.activeElement.getAttribute('aria-label') || document.activeElement.innerText || document.activeElement.tagName).trim()`)

describe('Everyone can use it', { concurrency: 4 }, () => {
  for (const name of PAGES) {
    for (const width of [undefined, 390]) {
      test(`${name}${width ? ' on a phone' : ''}: names, headings, contrast and sizes`, () => open(name, async (page) => {
        assert.deepEqual(await page.run(AUDIT), [])
        assert.match(await page.run('document.title'), / · Security Hub$/)
      }, width))
    }
  }

  // Bad Day Mode is several screens on one page, so each is looked at on the way through.
  for (const path of ['', 'hacked']) {
    for (const width of [undefined, 390]) {
      test(`I think I got hacked${path && ' (the public page)'}${width ? ' on a phone' : ''}: every screen`, async () => {
        const site = await startSite()
        Object.assign(site.answers, {
          '/bad-day': null, '/bad-day/who-knows': { names: [], choice: 'nobody' },
          '/bad-day/noticed': { days: 30, new_devices: [], wrong_passwords: 3, wrong_codes: 0, changes: [], devices: [] },
        })
        const page = await browser.newPage()
        const fine = async (heading: string) => {
          await page.shows(heading)
          assert.deepEqual([heading, ...await page.run<string[]>(AUDIT)], [heading])
        }
        try {
          await page.still()
          if (width) await page.phone(width)
          await page.open(site.url + path)
          if (!path) await page.click('I think I got hacked', 'aside')
          await fine('You’re not in trouble')
          assert.match(await page.run('document.title'), /^I think I got hacked · Security Hub$/)
          await page.click('Start')
          await fine('What happened?')
          await page.click('Someone got into my email')
          await page.click('Continue')
          await fine('Which account?')
          await page.click('Google or Gmail')
          await page.click('Continue')
          await fine('Can you still sign in to it?')
          await page.click('No')
          await fine('Get back into your account')
          const more = () => page.run<boolean>(`[...document.querySelectorAll('main button')].some((b) => b.innerText.trim() === 'Skip for now')`)
          for (let i = 0; i < 12 && await more(); i++) {
            await page.click('Skip for now')
            assert.deepEqual(await page.run(AUDIT), [])
          }
          await fine('That’s the end of the list')
        } finally {
          await page.close()
          site.stop()
        }
      })
    }
  }

  test('“Is this a scam?” on a phone', () => open('I think I got hacked', async (page) => {
    await page.click('Not sure if a message is real? Check it')
    await page.shows('Nothing is saved or sent.')
    assert.deepEqual(await page.run(AUDIT), [])
    await page.run(`document.querySelectorAll('fieldset').forEach((set) => set.querySelector('label').click())`)
    await page.click('What should I do?')
    assert.deepEqual(await page.run(AUDIT), [])
  }, 390, { '/bad-day': null, '/bad-day/who-knows': { names: [], choice: 'nobody' } }))

  for (const [name, button] of FORMS) {
    test(`${button}: the keyboard goes into the form, stays there, and Escape goes back`, () => open(name, async (page) => {
      await page.run(`[...document.querySelectorAll('main button')].find((b) => b.innerText.trim() === ${JSON.stringify(button)}).focus()`)
      await page.key('Enter')
      const inside = () => page.run<boolean>(`Boolean(document.activeElement.closest('dialog[open]'))`)
      await page.until('the form', inside)
      assert.ok(await page.run(`(() => { const form = document.querySelector('dialog[open]'); return document.getElementById(form.getAttribute('aria-labelledby'))?.innerText.trim() })()`), 'the form is read out without a name')
      assert.deepEqual(await page.run(AUDIT), [])
      // Past the last field, Tab may visit the browser itself, but never the page behind.
      for (let i = 0; i < 30; i++) {
        await page.key('Tab')
        assert.equal(await page.run(`document.activeElement === document.body || Boolean(document.activeElement.closest('dialog[open]'))`), true, await focused(page))
      }
      await page.key('Escape')
      await page.until('the form to close', async () => !(await page.run('Boolean(document.querySelector("dialog[open]"))')))
      assert.equal(await focused(page), button)
    }))
  }

  test('a problem with saving is told inside the form', () => open('Asset Inventory', async (page) => {
    await page.click('Add New Asset', 'main')
    await page.run(`(() => { const e = document.querySelector('dialog input'); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, 'Laptop'); e.dispatchEvent(new Event('input', { bubbles: true })); e.form.requestSubmit() })()`)
    await page.until('the problem', () => page.run(`/Not recorded|Unable to save/.test(document.querySelector('dialog [role=alert]')?.innerText ?? '')`))
  }))

  test('the first Tab offers to skip the menu', () => open('Devices', async (page) => {
    await page.run('document.activeElement.blur(); window.getSelection().removeAllRanges(); document.body.prepend(Object.assign(document.createElement("i"), { tabIndex: -1, id: "top" })); document.getElementById("top").focus()')
    await page.key('Tab')
    assert.equal(await focused(page), 'Skip to the page')
    assert.ok(await page.run<number>('document.activeElement.getBoundingClientRect().height') > 24)
    await page.key('Enter')
    assert.equal(await page.run('document.activeElement.id'), 'main')
  }))

  test('on a phone the closed menu is out of reach, and the open one can be left with Escape', () => open('Overview', async (page) => {
    const away = () => page.run<boolean>(`Boolean(document.querySelector('aside').inert)`)
    assert.equal(await away(), true)
    await page.run(`document.querySelector('button[aria-label="Open menu"]').focus()`)
    await page.key('Enter')
    await page.until('the menu', async () => (await focused(page)) === 'Close menu')
    assert.equal(await away(), false)
    await page.key('Escape')
    await page.until('the menu to close', away)
    assert.equal(await focused(page), 'Open menu')
  }, 390))
})
