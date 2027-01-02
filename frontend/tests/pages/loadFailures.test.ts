// When a page can't load its data it says so, with "Try again", and never shows
// zeros, empty lists or a guess instead. In a real browser, on the built app:
// npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

/** Each test gets a site and a tab of its own, so several can run at once. */
async function withApp(check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  const page = await browser.newPage()
  try {
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

/** Open the app, then a page from the menu. */
async function open(site: Site, page: Page, menu: string) {
  await page.open(site.url)
  // The Overview opens first. What it showed doesn't count towards another page.
  await page.click(menu, 'aside', menu === 'Overview' ? '' : 'window.seen.clear()')
}

const tries = (site: Site, path: string) => site.asked.filter((asked) => asked === path).length

interface Case {
  /** What's being loaded, for the test's name. */
  name: string
  menu: string
  /** The API paths it loads. Each is failed on its own. */
  paths: string[]
  error: string
  /** What must never show while it hasn't loaded: it would be untrue. */
  never: string[]
  /** What shows once it has. */
  then: string[]
  /** How often it has been asked for once it's on screen, if that's more than once. */
  loads?: number
  /** Clicks needed to get there from the page. */
  clicks?: string[]
}

const CASES: Case[] = [
  {
    name: 'Account, two-step sign-in', menu: 'Account', paths: ['/auth/two-step'],
    error: 'We couldn’t load two-step sign-in.',
    never: ['Off. You’ll need', 'Turn on', 'Turn off', 'recovery codes left', 'On since'],
    then: ['On since', '10 of 10 recovery codes left', 'Turn off'],
  },
  {
    name: 'Account, email address', menu: 'Account', paths: ['/auth/email'],
    error: 'We couldn’t load your email address.',
    never: ['Not confirmed.', 'Confirmed.', 'Email me a code', 'Code from the email'],
    then: ['Not confirmed.', 'Look for the email marked K7', 'Code from the email', 'Send a new code'],
  },
  {
    name: 'Account, recent sign-ins', menu: 'Account', paths: ['/auth/sign-ins'],
    error: 'We couldn’t load your sign-ins.', never: ['No sign-ins yet.'], then: ['Signed in'],
  },
  {
    name: 'Account, weekly email', menu: 'Account', paths: ['/email/settings'],
    error: 'We couldn’t load your email settings.', never: ['Email isn’t set up on this Security Hub yet.'],
    then: ['Email isn’t set up on this Security Hub yet.'],
  },
  {
    name: 'Account, people', menu: 'Account', paths: ['/users', '/invites'],
    error: 'We couldn’t load people.', never: ['(you)', 'Open invites', 'Invite with a link'],
    then: ['(you)', 'Open invites', 'New bookkeeper', 'Invite with a link'],
  },
  {
    name: 'Account, backups', menu: 'Account', paths: ['/backups'],
    error: 'We couldn’t load backups.', never: ['None yet', 'Automatic backups', 'Encryption'],
    then: ['Automatic backups', 'Last backup', 'Encryption\nOn', '7F3A-91C2-04DE-B815', 'This is not your key', 'Made before encryption'],
  },
  {
    name: 'Risks', menu: 'Risks', paths: ['/risks'],
    error: 'We couldn’t load risks.',
    never: ['Open risks', 'High or critical', 'Nothing written down yet', 'Add the first one', 'risks shown', 'Add a risk'],
    then: ['Open risks\n\n1', '1 of 1 risks shown', 'Old laptop has no updates', 'Add a risk'],
  },
  {
    name: 'To do', menu: 'To do', paths: ['/remediation', '/risks', '/assessments'],
    error: 'We couldn’t load your tasks.',
    never: ['Open tasks', 'Overdue', 'No tasks yet', 'Add the first task', 'tasks shown', 'Needs a plan'],
    then: ['Open tasks\n\n1', '1 of 1 tasks shown', 'Replace the old laptop'],
  },
  {
    name: 'Things you own', menu: 'Things you own', paths: ['/assets', '/dashboard'],
    error: 'Your data couldn’t be loaded. Try again.',
    never: ['Matter most', 'Nothing here yet', 'Nothing matches', ' shown'],
    then: ['All\n\n2', '2 of 2 shown', 'Front desk laptop'],
  },
  {
    name: 'Checklist', menu: 'Checklist', paths: ['/assessments'],
    error: 'We couldn’t load your checklist.',
    never: [' answered', 'Needs attention', 'Not answered', ' shown', 'Answer\n'],
    then: ['1 of 21 answered', '21 of 21 shown'],
  },
  {
    name: 'Domain check', menu: 'Domain check', paths: ['/domains'],
    error: 'Your domains couldn’t be loaded.',
    never: ['No domain here yet', 'Type yours above for a first check'], then: ['example.com'],
  },
  {
    name: 'Overview, assets and counts', menu: 'Overview', paths: ['/dashboard', '/assets'],
    error: 'Your data couldn’t be loaded. Try again.',
    never: ['Look after these first', 'Nothing here yet', 'Nothing matches', 'Not dealt with yet', '—'],
    then: ['Things you own\n\n2', 'Front desk laptop', 'Getting started'],
  },
  {
    name: 'Overview, score', menu: 'Overview', paths: ['/overview', '/risks', '/assessments', '/remediation'],
    error: 'We couldn’t load the security score.', never: ['Getting started', 'steps done', 'Your month in security'],
    then: ['Getting started', 'Your month in security'],
  },
  {
    name: 'Device checks', menu: 'Device checks', paths: ['/devices'],
    error: 'We couldn’t load devices.', never: ['No computers here yet', 'Add a device'],
    then: ['1 device', 'MacBook Air', 'Add a device'],
  },
  {
    name: 'Devices, phones and tablets', menu: 'Device checks', paths: ['/mobile-devices', '/mobile-devices/checks', '/users'],
    error: 'We couldn’t load phones and tablets.', never: ['No phones or tablets yet', 'Add a phone or tablet'],
    then: ['Sam’s iPhone', 'Add a phone or tablet'],
  },
  {
    name: 'Reports', menu: 'Reports', paths: ['/assets', '/risks', '/assessments', '/remediation'],
    error: 'We couldn’t load report data.', never: ['Security report', 'SECURITY REPORT'],
    then: ['SECURITY REPORT'],
  },
  {
    name: 'Audit log', menu: 'Audit log', paths: ['/audit'],
    error: 'We couldn’t load the audit log.', never: ['Nothing has been recorded yet.', 'No events match'], then: ['newest first'],
  },
  {
    name: 'Audit Log, sign-ins', menu: 'Audit log', clicks: ['Sign-ins'], paths: ['/sign-ins'],
    error: 'We couldn’t load sign-ins.', never: ['No sign-ins match.'], then: ['(sam@example.com)'],
  },
  {
    name: 'Admin, totals', menu: 'Admin', paths: ['/admin/overview'],
    error: 'We couldn’t load the admin totals.', never: ['Accounts and workspaces'], then: ['Accounts and workspaces'],
  },
  {
    name: 'Admin, usage', menu: 'Admin', paths: ['/admin/usage'],
    error: 'We couldn’t load usage counts.', never: ['Things you own added'], then: ['Things you own added', 'Computers paired'],
  },
  {
    name: 'Admin, sign-up links', menu: 'Admin', paths: ['/admin/signup-links'],
    error: 'We couldn’t load sign-up links.', never: ['No sign-up links yet.'], then: ['A friend'],
  },
  {
    name: 'Feedback', menu: 'Feedback', paths: ['/admin/feedback'],
    error: 'We couldn’t load feedback.', never: ['No feedback yet.'], then: ['The checklist is easy to follow.'],
  },
  {
    name: 'Reminders', menu: 'Overview', clicks: ['Reminders, couldn’t be loaded'], paths: ['/reminders'],
    loads: 2,  // with the page, and again when the bell opens
    error: 'We couldn’t load reminders.', never: ['No reminders right now.'], then: ['Dismiss'],
  },
  {
    name: 'Security Wrapped', menu: 'Overview', clicks: ['Your month in security'], paths: ['/wrapped'],
    error: 'We couldn’t load your month.', never: ['Save this card as an image'], then: ['Save this card as an image'],
  },
  {
    // It picks the checklist and the wording, so nothing shows until it's known.
    name: 'who Security Hub is for', menu: 'Account', paths: ['/workspace'],
    error: 'Your workspace couldn’t be loaded. Try again.',
    never: ['My business', 'Security for your business', 'Who Security Hub is for'],
    then: ['My business', 'Who Security Hub is for'],
  },
]

describe('pages that couldn’t load', { concurrency: 6 }, () => {
  for (const item of CASES) {
    for (const path of item.paths) {
      test(`${item.name}: when ${path} fails, only the error shows, and Try again loads it`, () => withApp(async (site, page) => {
        site.failing.set(path, 'error')
        await open(site, page, item.menu)
        for (const button of item.clicks ?? []) await page.click(button)
        await page.shows(item.error)
        for (const text of await page.seen()) {
          for (const wrong of item.never) assert.ok(!text.includes(wrong), `showed “${wrong}”:\n${text}`)
        }

        // Trying again while it still fails: it asks, and the error stays.
        // The ones before have to be in first, or one of them passes for the second try.
        await page.until('the first tries', async () => tries(site, path) >= (item.loads ?? 1))
        const before = tries(site, path)
        await page.click('Try again')
        await page.until('another try', async () => tries(site, path) > before)
        await page.shows(item.error)
        for (const wrong of item.never) assert.ok(!(await page.text()).includes(wrong), `showed “${wrong}” after a second try`)

        site.failing.clear()
        await page.click('Try again')
        for (const right of item.then) await page.shows(right)
        assert.ok(!(await page.text()).includes(item.error), 'the error is still there')
      }))
    }
  }

  test('when nothing answers, it says Security Hub couldn’t be reached', () => withApp(async (site, page) => {
    site.failing.set('/risks', 'dropped')
    await open(site, page, 'Risks')
    await page.shows('Couldn’t reach Security Hub. Check your connection and try again.')
    site.failing.clear()
    await page.click('Try again')
    await page.shows('Old laptop has no updates')
  }))

  test('“Loading…” ends even when the server never answers', () => withApp(async (site, page) => {
    site.failing.set('/devices', 'silent')
    await open(site, page, 'Device checks')
    await page.shows('Loading devices…')
    await page.shows('Couldn’t reach Security Hub.', 20)
    assert.ok(!(await page.text()).includes('Loading devices…'))
  }))

  test('a refresh that fails keeps what was loaded, and says it’s from before', () => withApp(async (site, page) => {
    await open(site, page, 'Risks')
    await page.shows('Old laptop has no updates')
    site.failing.set('/risks', 'error')
    await page.click('Refresh risks')
    await page.shows('What you see below is from the last time it loaded.')
    await page.shows('Old laptop has no updates')
    site.failing.clear()
    await page.click('Try again')
    await page.until('the error to go', async () => !(await page.text()).includes('We couldn’t load risks.'))
    await page.shows('1 of 1 risks shown')
  }))

  test('a filter that fails to load doesn’t show the last filter’s list', () => withApp(async (site, page) => {
    await open(site, page, 'Feedback')
    await page.shows('The checklist is easy to follow.')
    site.failing.set('/admin/feedback', 'error')
    await page.click('Resolved0')
    await page.shows('We couldn’t load feedback.')
    const text = await page.text()
    assert.ok(!text.includes('The checklist is easy to follow.') && !text.includes('No resolved feedback.'), text)
  }))

  test('Security Wrapped leaves out the quest when it couldn’t work one out', () => withApp(async (site, page) => {
    await open(site, page, 'Overview')
    await page.shows('Your month in security')
    site.failing.set('/risks', 'error')
    await page.click('Your month in security')
    await page.shows('Save this card as an image')
    assert.equal(await page.run('document.querySelectorAll(\'[aria-label$="Your quest"]\').length'), 0)
  }))
})
