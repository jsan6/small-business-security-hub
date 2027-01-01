// The Overview: one next step, and the rest folded away. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function onOverview(prepare: (site: Site) => void, check: (site: Site, page: Page) => Promise<void>, personal = false) {
  const site = await startSite()
  site.answers['/workspace'] = { ...site.answers['/workspace'], profile: personal ? 'personal' : 'business' }
  for (const what of ['snooze', 'dismiss', 'restore']) site.answers[`POST /reminders/${what}`] = {}
  prepare(site)
  const page = await browser.newPage({ folded: true })
  try {
    await page.open(site.url)
    await page.until('the next step', async () => /your next step/i.test(await page.text()))
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}
const card = (page: Page) => page.run<string>(`document.querySelector('[aria-labelledby="next-step"]').innerText`)
const step = (more = {}) => ({ key: 'k', kind: 'gap', level: 'gaps', title: 'Made-up step', detail: 'Made-up reason.', page: 'Security Assessments', control: null, ...more })
const only = (more = {}) => (site: Site) => { site.answers['/next-step'] = { step: step(more), more: [], left: 0 } }

describe('The next step', { concurrency: 4 }, () => {
  test('one thing to do, why it comes first, and everything else folded', () => onOverview(() => {}, async (_site, page) => {
    await page.shows('Turn on two-step sign-in')
    assert.match(await card(page), /This comes first because one stolen password would be enough to get in/)
    await page.until('the score in one line', async () => /Security score\s+\d+ of 100/.test(await page.text()))
    const text = await page.text()
    for (const folded of ['Getting started', 'What to do next', 'My tasks', 'Assets Tracked', 'Overdue actions', 'MacBook Air: 1 thing to fix']) {
      assert.ok(!text.includes(folded), folded)
    }
    // One thing to press in the card that looks like the main one.
    assert.equal(await page.run(`document.querySelectorAll('main .bg-cyan-500').length`), 2)  // and "Add Asset"
  }))

  test('“Show everything” opens the rest, and it stays open on this browser', () => onOverview(() => {}, async (site, page) => {
    const button = `[...document.querySelectorAll('main button[aria-expanded]')].find((one) => /Show (everything|less)/.test(one.innerText))`
    await page.until('the button', () => page.run<boolean>(`Boolean(${button})`))
    assert.equal(await page.run(`${button}.getAttribute('aria-expanded')`), 'false')
    await page.run(`${button}.click()`)
    for (const there of ['Getting started', 'What to do next', 'My tasks', 'Assets Tracked']) await page.shows(there)
    await page.open(site.url)
    await page.shows('My tasks')
    await page.run(`${button}.click()`)
    await page.until('it folded', async () => !(await page.text()).includes('My tasks'))
  }))

  test('its button opens the page it’s about, or the right part of Account', () => onOverview(() => {}, async (_site, page) => {
    await page.click('Open Two-step sign-in')
    await page.until('two-step, in view', () => page.run<boolean>(`document.activeElement.id === 'two-step-heading'`))
  }))

  test('a household reads the names in its own menu', () => onOverview(only({ page: 'Devices', detail: 'Open Devices to see how.' }), async (_site, page) => {
    await page.shows('Open Device checks to see how.')
    await page.click('Open Device checks')
    await page.until('the page', () => page.run<boolean>(`document.title.startsWith('Device checks')`))
  }, true))

  test('what comes after is one press away, and the rest is counted', () => onOverview(() => {}, async (_site, page) => {
    await page.shows('After that (5)')
    assert.ok(!(await card(page)).includes('Go on with the checklist'))
    await page.run(`document.querySelector('[aria-labelledby="next-step"] summary').click()`)
    await page.shows('Go on with the checklist')
    await page.shows('And 3 more after those.')
    await page.click('Open Devices: MacBook Air: 1 thing to fix (Firewall)')
    await page.until('the page', () => page.run<boolean>(`document.title.startsWith('Devices')`))
  }))

  test('“Not now” puts it away for a week, shows the next, and can be undone', () => onOverview(only({ key: 'step:control:AC-01' }), async (site, page) => {
    await page.shows('Made-up step')
    only({ key: 'other', title: 'The one after it' })(site)
    await page.click('Not now')
    await page.shows('The one after it')
    await page.shows('Put away for a week: Made-up step')
    const [sent] = site.sent.filter((one) => one.to === 'POST /reminders/snooze').map((one) => one.body as { key: string; until: string; today: string })
    assert.equal(sent.key, 'step:control:AC-01')
    assert.equal(Math.round((Date.parse(sent.until) - Date.parse(sent.today)) / 86_400_000), 7)
    assert.equal(await page.run('document.activeElement.id'), 'next-step')
    only({ key: 'step:control:AC-01' })(site)
    await page.click('Undo')
    await page.until('it to be back', async () => !(await page.text()).includes('Put away for a week') && (await card(page)).includes('Made-up step'))
    assert.deepEqual(site.sent.filter((one) => one.to === 'POST /reminders/restore').map((one) => one.body), [{ key: 'step:control:AC-01' }])
  }))

  for (const [level, kind] of [['now', 'breach'], ['open', 'device_failing']]) {
    test(`what ${level === 'now' ? 'may be happening' : 'stands open'} has no “Not now”`, () => onOverview(only({ level, kind }), async (_site, page) => {
      await page.shows('Made-up step')
      assert.doesNotMatch(await card(page), /Not now/)
    }))
  }

  test('a sign-in from somewhere new: “Was this you?”, with both answers', () => onOverview(only({ key: 'sign_in:9', level: 'now', kind: 'new_sign_in', page: 'Change password' }), async (site, page) => {
    await page.shows('Yes, it was me')
    await page.click('Yes, it was me')
    await page.shows('We won’t ask about that one again.')
    assert.deepEqual(site.sent.filter((one) => one.to === 'POST /reminders/dismiss').map((one) => one.body), [{ key: 'sign_in:9' }])
    await page.click('No, it wasn’t me')
    await page.until('what to do', () => page.run<boolean>(`document.title.startsWith('I think I got hacked')`))
  }))

  test('someone else’s bad day has nothing to open', () => onOverview(only({ level: 'now', kind: 'bad_day', page: 'Overview' }), async (_site, page) => {
    await page.shows('Made-up step')
    assert.equal(await page.run(`document.querySelectorAll('[aria-labelledby="next-step"] button').length`), 0)
  }))

  test('with nothing waiting it doesn’t say that all is well', () => onOverview((site) => { site.answers['/next-step'] = { step: null, more: [], left: 0 } }, async (_site, page) => {
    await page.shows('Nothing is waiting right now')
    assert.match(await card(page), /isn’t a promise that all is well/)
    assert.doesNotMatch(await card(page), /\bsafe\b|fully|protected/i)
  }))

  for (const personal of [true, false]) {
    test(`without a score yet, it says what gives ${personal ? 'a household' : 'a business'} one`, () => onOverview((site) => {
      const overview = site.answers['/overview'] as { score: unknown }
      site.answers['/overview'] = { ...overview, score: null }
    }, (_site, page) => page.shows(`No security score yet. ${personal ? 'Answer one question on the checklist' : 'Assess one control'} to get one.`), personal))
  }

  test('if it can’t be loaded it says so, and the score still shows', () => onOverview((site) => site.failing.set('/next-step', 'error'), async (site, page) => {
    await page.shows('Your next step couldn’t be loaded.')
    await page.until('the score', async () => /Security score\s+\d+ of 100/.test(await page.text()))
    assert.doesNotMatch(await card(page), /Nothing is waiting/)
    site.failing.clear()
    await page.click('Try again')
    await page.shows('Turn on two-step sign-in')
  }))

  test('if putting it away fails, it stays and says so', () => onOverview((site) => {
    only()(site)
    site.failing.set('/reminders/snooze', 'error')
  }, async (_site, page) => {
    await page.click('Not now')
    await page.shows('That didn’t work. Try again.')
    assert.match(await card(page), /Made-up step/)
  }))

  test('on a small phone nothing sticks out, and everything is big enough to press', async () => {
    const site = await startSite()
    only({ title: 'Averyverylongnamewithoutanyspaces'.repeat(4) })(site)
    const page = await browser.newPage({ folded: true })
    try {
      await page.phone(320)
      await page.open(site.url)
      await page.shows('Not now')
      assert.equal(await page.run('document.documentElement.scrollWidth'), 320)
      const small = await page.run(`[...document.querySelectorAll('[aria-labelledby="next-step"] button, main button[aria-expanded]')].filter((one) => one.offsetParent && one.getBoundingClientRect().height < 44).map((one) => one.innerText)`)
      assert.deepEqual(small, [])
    } finally {
      await page.close()
      site.stop()
    }
  })
})
