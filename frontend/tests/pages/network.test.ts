// The Network page: nothing is scanned without a yes, every state says what to
// do, and each answer saves what it says. In a real browser, on the built app:
// npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Network = any

async function onNetwork(prepare: (page: Network, site: Site) => void, check: (page: Page, site: Site, network: Network) => Promise<void>) {
  const site = await startSite()
  const network = site.answers['/network']
  site.answers['/workspace'].profile = 'personal'
  prepare(network, site)
  // Every change answers with the whole page.
  for (const change of ['POST /network/agree', 'POST /network/scans', 'PATCH /network', 'POST /network/devices/answers', 'POST /network/devices/assets', 'POST /network/devices/people', 'POST /network/people', 'PATCH /network/people/7', 'DELETE /network/people/7',
    ...network.devices.flatMap((device: Network) => [`PATCH /network/devices/${device.id}`, `POST /network/devices/${device.id}/join`])]) {
    site.answers[change] ??= network
  }
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    // The page only asks for news while its tab is in sight, and at once when someone comes back to it.
    // Each test opens a tab in front of the others, so: this one is always in sight.
    await page.until('the app', () => page.run(`Boolean(document.querySelector('aside'))`))
    await page.run(`{ Object.defineProperty(document, 'visibilityState', { get: () => window.hiddenNow ? 'hidden' : 'visible' })
      window.addEventListener('visibilitychange', (event) => window.comeBack || event.stopImmediatePropagation(), true) }`)
    await page.click('Network', 'aside')
    await check(page, site, network)
  } finally {
    await page.close()
    site.stop()
  }
}

const notAgreed = (network: Network) => Object.assign(network, { agreed_at: null, device_id: null, scan: null, last_done: null, devices: [] })
const device = (network: Network, name: string | null) => network.devices.find((item: Network) => item.name === name)
const row = (name: string) => `[...document.querySelectorAll('main li')].find((item) => item.querySelector('h3')?.innerText === ${JSON.stringify(name)})`
const inRow = (page: Page, name: string, button: string) =>
  page.run(`[...${row(name)}.querySelectorAll('button')].find((item) => item.innerText.trim() === ${JSON.stringify(button)}).click()`)
const sentTo = (site: Site, to: string) => site.sent.filter((item) => item.to === to).map((item) => item.body)
/** Everything on screen, except the menu's own "I think I got hacked", which is there on every page. */
const withoutMenuLink = async (page: Page) => (await page.text()).replace('I think I got hacked', '')
const focused = (page: Page) => page.run<string>('document.activeElement.id')

describe('Network, before anything works', { concurrency: 4 }, () => {
  test('without a Mac: says why, and gives a command that also turns scanning on', () => onNetwork((network) => {
    notAgreed(network).macs = []
  }, async (page, site) => {
    await page.shows('You need a Mac for this')
    assert.ok(!site.asked.includes('/devices/pairing-codes'), 'a code was made before anyone asked')
    await page.click('I have a Mac')
    await page.shows('Copy command')
    assert.equal(site.asked.filter((path) => path === '/devices/install-command').length, 1)
  }))

  test('with only Windows PCs: says it’s Macs for now, and offers adding by hand', () => onNetwork((network) => {
    Object.assign(notAgreed(network), { macs: [], windows_computers: 2 })
  }, async (page) => {
    await page.shows('Your Windows PCs can’t do this yet. It’s planned.')
    await page.click('Add devices by hand')
    await page.shows('Add something you own')
  }))

  test('with a Mac that can’t scan yet: its own command, and the page goes on by itself', () => onNetwork((network, site) => {
    notAgreed(network).macs[0].on = false
    site.answers['/devices/1/update-command'] = (asked: URLSearchParams) => ({ ...site.answers['/devices/install-command'], command: `made with network=${asked.get('network')}` })
  }, async (page, _site, network) => {
    await page.shows('made with network=true')
    await page.shows('Allow')
    network.macs[0].on = true
    await page.shows('Is this your network?')
    await page.until('focus on it', async () => (await focused(page)) === 'network-consent')
  }))

  test('nothing is asked for until the box is ticked', () => onNetwork(notAgreed, async (page, site) => {
    await page.shows('Only scan a network you own or are allowed to scan.')
    await page.click('This is my home network')
    await page.shows('Tick the box first')
    assert.deepEqual(site.sent.filter((item) => item.to.includes('/network')), [])
    await page.run(`document.querySelector('main input[type=checkbox]').click()`)
    await page.click('This is my home network')
    await page.until('the request', async () => sentTo(site, 'POST /network/agree').length === 1)
    assert.deepEqual(sentTo(site, 'POST /network/agree'), [{ this_is_mine: true, device_id: 1 }])
  }))

  test('at work it says office network', () => onNetwork((network, site) => {
    notAgreed(network)
    site.answers['/workspace'].profile = 'business'
  }, async (page) => {
    await page.shows('This is our office network')
    assert.doesNotMatch(await page.text(), /home (network|Wi-Fi)/)
  }))

  test('members don’t see the page', async () => {
    const site = await startSite()
    site.answers['/auth/status'].user = { ...site.answers['/auth/status'].user, role: 'member', is_admin: false }
    const page = await browser.newPage()
    try {
      await page.open(site.url)
      await page.shows('Getting started')
      assert.equal(await page.run(`[...document.querySelectorAll('aside button')].some((item) => item.innerText.trim() === 'Network')`), false)
      assert.ok(!site.asked.includes('/network'))
    } finally {
      await page.close()
      site.stop()
    }
  })

  test('when it can’t be loaded it says so, and never shows an empty network', () => onNetwork((_network, site) => {
    site.failing.set('/network', 'error')
  }, async (page, site) => {
    await page.shows('Try again')
    assert.doesNotMatch(await page.text(), /0 devices|You need a Mac/)
    site.failing.clear()
    await page.click('Try again')
    await page.shows('6 devices. 4 you haven’t looked at yet.')
  }))
})

describe('Network, how a scan goes', { concurrency: 4 }, () => {
  const problem = (name: string) => (network: Network) => {
    network.scan = { ...network.scan, id: 2, state: 'problem', problem: name }
  }
  for (const [name, says, does] of [
    ['not_home', 'Your Mac wasn’t on your home network, so it didn’t scan.', 'A new router or an extender'],
    ['vpn', 'A VPN is on, so your Mac didn’t scan.', 'Turn the VPN off'],
    ['no_permission', 'macOS didn’t let the checker look for devices.', 'Privacy & Security, then Local Network'],
    ['no_answer', 'Your Mac didn’t answer.', 'Wake it up'],
    ['offline', 'isn’t connected to a network it can scan', 'Connect it to your Wi-Fi'],
    ['moved', 'Your Mac changed networks during the scan.', 'thrown away'],
  ]) {
    test(`${name}: says what happened and what to do, and keeps the last list`, () => onNetwork(problem(name), async (page) => {
      await page.shows(says)
      await page.shows(does)
      await page.shows('What’s below is from the scan')
      await page.shows('Garage camera')
    }))
  }

  test('“My Mac is on your home network” adds this network; Scan now doesn’t', () => onNetwork(problem('not_home'), async (page, site) => {
    await page.click('My Mac is on your home network')
    await page.until('the request', async () => sentTo(site, 'POST /network/scans').length === 1)
    await page.click('Scan now')
    await page.until('the other request', async () => sentTo(site, 'POST /network/scans').length === 2)
    assert.deepEqual(sentTo(site, 'POST /network/scans'), [{ this_is_home: true }, { this_is_home: false }])
  }))

  test('while macOS asks: click Allow, and where to find it', () => onNetwork((network) => {
    network.scan = { ...network.scan, state: 'running', problem: 'asking' }
    network.last_done = null
    network.devices = []
  }, async (page) => {
    await page.shows('Click Allow on Study Mac')
    await page.shows('Python')
  }))

  test('a Mac that’s asleep: wake it up', () => onNetwork((network) => {
    network.scan = { ...network.scan, state: 'waiting' }
    network.macs[0].listening = false
  }, (page) => page.shows('Wake up Study Mac')))

  test('the first scan shows devices as they’re found, then the summary', () => onNetwork((network) => {
    network.later = network.last_done
    network.scan = { ...network.scan, state: 'running', found: 6 }
    network.last_done = null
  }, async (page, _site, network) => {
    await page.shows('6 devices so far')
    await page.shows('Asking what it is…')
    assert.doesNotMatch(await page.text(), /Do you recognize/)
    network.scan = network.last_done = network.later
    await page.shows('6 devices. 4 you haven’t looked at yet.')
  }))

  test('in a tab nobody’s looking at, it doesn’t keep asking', () => onNetwork(notAgreed, async (page, site) => {
    await page.shows('Is this your network?')
    await page.run('window.hiddenNow = true')
    await new Promise((done) => setTimeout(done, 200)) // one may be on its way
    const before = site.asked.length
    await new Promise((done) => setTimeout(done, 4000)) // it asks every 3 seconds here
    assert.equal(site.asked.length, before)
  }))

  test('back on this tab, it’s up to date at once', () => onNetwork(() => {}, async (page, _site, network) => {
    await page.shows('Garage camera')
    device(network, 'Garage camera').called = 'Shed camera'
    await page.run(`window.comeBack = true; document.dispatchEvent(new Event('visibilitychange', { bubbles: true }))`)
    await page.shows('Shed camera')
  }))

  test('no Scan now for a while after a scan', () => onNetwork((network) => {
    network.ask_again_in = 240
  }, async (page) => {
    await page.shows('Again in 4 minutes')
    assert.equal(await page.run(`[...document.querySelectorAll('main button')].find((item) => item.innerText === 'Scan now').disabled`), true)
  }))

  test('only the router and the Mac: the usual reasons', () => onNetwork((network) => {
    network.devices = network.devices.slice(0, 2)
  }, async (page) => {
    await page.shows('guest network')
    await page.shows('client isolation')
  }))
})

describe('Network, each device', { concurrency: 4 }, () => {
  test('a guess reads as a guess, and says why', () => onNetwork(() => {}, async (page) => {
    await page.shows('Probably a camera')
    assert.match(await page.run<string>(`${row('Kitchen speaker')}.innerText`), /\nSpeaker · Example/)
    await page.click('Details of Garage camera')
    await page.shows('Its name sounds like it.')
  }))

  test('Yes saves it, goes to the next one, and can be undone', () => onNetwork(() => {}, async (page, site, network) => {
    await page.shows('Garage camera')
    site.answers['POST /network/devices/answers'] = {
      ...network, devices: network.devices.map((item: Network) => (item.name === 'Garage camera' ? { ...item, answer: 'mine', ask: false } : item)),
    }
    await inRow(page, 'Garage camera', 'Yes, mine')
    await page.shows('Garage camera: yours.')
    await page.until('focus on the next question', async () => (await focused(page)) === 'device-3')
    // Not saved: never says it is.
    site.failing.set('/network/devices/answers', 'error')
    await page.click('Undo')
    await page.until('the reason', async () => page.run<boolean>(`Boolean(document.querySelector('main [role=alert]')?.innerText)`))
    assert.doesNotMatch(await page.text(), /Undone/)
    site.failing.clear()
    site.answers['POST /network/devices/answers'] = network
    await page.click('Undo')
    await page.shows('Undone.')
    assert.deepEqual(sentTo(site, 'POST /network/devices/answers'), [{ ids: [4], answer: 'mine' }, { ids: [4], answer: null }, { ids: [4], answer: null }])
  }))

  test('on a busy device the keyboard still gets to the steps', () => onNetwork((network) => {
    network.answers = { router: 'netgear', extenders: 'yes', asked: true }
  }, async (page, _site, network) => {
    await page.shows('Garage camera')
    network.devices = network.devices.map((item: Network) => (item.name === 'Garage camera' ? { ...item, answer: 'not_mine', ask: false } : item))
    // A busy device: what should happen "right after" happens before the page has changed.
    await page.run(`{ const later = window.setTimeout; window.setTimeout = (what, ms, ...more) => (ms === 0 ? (queueMicrotask(what), 0) : later(what, ms, ...more)) }`)
    await inRow(page, 'Garage camera', 'No')
    await page.until('focus on the steps', async () => (await focused(page)) === 'not-mine-4')
  }))

  test('No leads to the steps, in order, for this router', () => onNetwork((network) => {
    network.answers = { router: 'netgear', extenders: 'yes', asked: true }
  }, async (page, site, network) => {
    await page.shows('Garage camera')
    const unwanted = { ...device(network, 'Garage camera'), answer: 'not_mine', ask: false }
    const others = network.devices.filter((item: Network) => item.name !== 'Garage camera')
    network.devices = [...others, unwanted]
    await inRow(page, 'Garage camera', 'No')
    await page.shows('Get “Garage camera” off your network')
    await page.until('focus on the steps', async () => (await focused(page)) === 'not-mine-4')
    const text = await page.text()
    assert.ok(text.indexOf('Block it in your router') < text.indexOf('Change your Wi-Fi password'))
    assert.ok(text.indexOf('Change your Wi-Fi password') < text.indexOf('Reconnect your own devices'))
    assert.match(text, /Nighthawk/)
    assert.match(text, /routerlogin\.net/)
    assert.match(text, /00:00:5E:00:53:04/)
    unwanted.steps = ['block']
    await page.click('I’ve done this')
    await page.shows('blocking alone can be undone by someone who has it')
    await page.shows('Your extender needs the new password too')
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/4'), [{ steps: { block: true } }])
  }))

  test('several at once', () => onNetwork((network) => {
    device(network, 'Garage camera').kind = 'tv' // cameras have their own question
  }, async (page, site, network) => {
    await page.click('Choose several')
    await page.click('Choose all 4')
    await page.shows('4 chosen')
    site.answers['POST /network/devices/assets'] = {
      ...network, devices: network.devices.map((item: Network) => ({ ...item, answer: 'mine', ask: false, asset: item.name ? { id: item.id, name: item.name } : null })),
    }
    await page.click('Mine, and add to my devices')
    await page.shows('All 4 are marked as yours. 1 isn’t in Things you own yet')
    assert.deepEqual(sentTo(site, 'POST /network/devices/assets').map((body) => [...body.ids as number[]].sort()), [[3, 4, 5, 6]])
  }))

  test('Add to my devices opens the form filled in, and links the two', () => onNetwork((network) => {
    Object.assign(device(network, 'Garage camera'), { answer: 'mine', ask: false })
  }, async (page, site) => {
    site.answers['POST /assets'] = { ...site.answers['/assets'].items[0], id: 77 }
    await page.click('Add Garage camera to my devices')
    await page.shows('Add something you own')
    await page.click('Add')
    await page.shows('Garage camera is in Things you own, and linked.')
    const [asset] = sentTo(site, 'POST /assets')
    assert.equal(asset.name, 'Garage camera')
    assert.equal(asset.manufacturer, 'Sample Home')
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/4'), [{ asset_id: 77 }])
  }))

  test('something with the same name on another page is offered, never joined by itself', () => onNetwork((network) => {
    device(network, 'Den printer').maybe = { place: 'asset', id: 9, name: 'Den printer' }
  }, async (page, site) => {
    await page.shows('“Den printer” is in Things you own too.')
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/6'), [])
    await page.click('It’s the same one')
    await page.shows('Linked.')
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/6'), [{ asset_id: 9 }])
  }))

  test('one that can’t be read says so, and isn’t asked about', () => onNetwork((network) => {
    Object.assign(device(network, null), { unreadable: true })
  }, async (page) => {
    await page.shows('Its details can’t be read here')
    assert.doesNotMatch(await page.run<string>(`${row('Unknown device')}.innerText`), /Yes, mine/)
  }))

  test('when an answer can’t be saved it says so, and the question stays', () => onNetwork((_network, site) => {
    site.failing.set('/network/devices/answers', 'dropped')
  }, async (page) => {
    await page.shows('Garage camera')
    await inRow(page, 'Garage camera', 'Yes, mine')
    await page.until('a message', async () => /couldn’t (be saved|reach)|can't reach|couldn't reach/i.test(await page.text()))
    assert.match(await page.run<string>(`${row('Garage camera')}.innerText`), /Yes, mine/)
  }))
})

describe('Network, the router', { concurrency: 4 }, () => {
  test('asks once whether the guess is right, then shows that brand’s steps', () => onNetwork(() => {}, async (page, site, network) => {
    await page.shows('Looks like your router is a Netgear. Is that right?')
    network.answers = { router: 'netgear' }
    await page.click('Yes')
    await page.shows('Your router: Netgear')
    assert.deepEqual(sentTo(site, 'PATCH /network'), [{ answers: { router: 'netgear' } }])
    assert.doesNotMatch(await page.text(), /Is that right/)
    await page.shows('Change its admin password')
  }))

  test('without a guess it asks, and takes “I don’t know”', () => onNetwork((network) => {
    network.devices[0].maker = null
    network.answers = { asked: true }
  }, async (page, site, network) => {
    await page.click('I know the brand now')
    await page.shows('What brand is your router?')
    await page.run(`{ const list = document.querySelector('[aria-labelledby=network-router] select')
      Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(list, 'unknown')
      list.dispatchEvent(new Event('change', { bubbles: true })) }`)
    network.answers = { router: 'unknown' }
    await page.click('Save', '[aria-labelledby=network-router]')
    await page.until('the request', async () => sentTo(site, 'PATCH /network').length === 1)
    await page.shows('Change its admin password')
    assert.deepEqual(sentTo(site, 'PATCH /network'), [{ answers: { router: 'unknown' } }])
  }))

  for (const known of [true, false]) {
    test(`while the questions ask for the brand, the router’s card doesn’t (${known ? 'with' : 'without'} a guess)`, () => onNetwork((network) => {
      if (!known) network.devices[0].maker = null
      network.answers = {}
    }, async (page, site, network) => {
      const card = () => page.run<string>(`document.querySelector('[aria-labelledby=network-router]').innerText`)
      await page.until('the questions', async () => /question 1 of 5/i.test(await page.text()))
      await page.shows('Change its admin password')
      assert.equal((await page.text()).split('What brand is your router?').length - 1, 1)
      assert.doesNotMatch(await card(), /What brand|Is that right|I know the brand now|Another router/)
      // Once they're done, a guess is still worth asking about.
      network.answers = { asked: true }
      await page.click('Skip the rest')
      await page.until('the questions gone', async () => !/question 1 of/i.test(await page.text()))
      assert.match(await card(), known ? /Looks like your router is a Netgear/ : /I know the brand now/)
      assert.deepEqual(sentTo(site, 'PATCH /network'), [{ answers: { asked: true } }])
    }))
  }

  test('someone who said they don’t know the brand isn’t asked again, and gets general steps', () => onNetwork((network) => {
    network.devices[0].maker = null
  }, async (page) => {
    await page.shows('Change its admin password')
    assert.doesNotMatch(await page.text(), /What brand is your router/)
    await page.shows('I know the brand now')
  }))

  test('turning it off asks first', () => onNetwork(() => {}, async (page, site, network) => {
    await page.click('Turn off network scanning')
    await page.shows('This deletes everything the scans found')
    assert.ok(!site.asked.slice(-3).includes('DELETE'))
    site.answers['DELETE /network'] = {}
    notAgreed(network)
    await page.click('Turn off and delete')
    await page.shows('Scanning is off, and what it found is deleted.')
    await page.shows('Is this your network?')
  }))
})

describe('Network, the questions', { concurrency: 4 }, () => {
  const typeIn = (page: Page, value: string) => page.run(`{ const box = document.querySelector('main input[type=number]')
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, ${JSON.stringify(value)})
    box.dispatchEvent(new Event('input', { bubbles: true })) }`)
  const pick = (page: Page, label: string) =>
    page.run(`[...document.querySelectorAll('main label')].find((item) => item.innerText.trim() === ${JSON.stringify(label)}).control.click()`)

  test('one at a time, each optional, and saved together', () => onNetwork((network) => {
    network.answers = {}
  }, async (page, site, network) => {
    await page.shows('QUESTION 1 OF 5, ALL OPTIONAL')
    assert.notEqual(await focused(page), 'network-question')
    // A real click moves focus to the button first. One from a script doesn't.
    await page.run(`[...document.querySelectorAll('main button')].find((item) => item.innerText.trim() === 'I don’t know').focus()`)
    await page.click('I don’t know')
    await page.shows('Do you use a Wi-Fi extender')
    await page.until('focus on the question', async () => (await focused(page)) === 'network-question')
    await pick(page, 'Yes')
    await page.click('Next')
    await page.shows('Do you have a guest network?')
    await page.click('Skip')
    await page.shows('About how many devices')
    await typeIn(page, '25')
    await page.click('Next')
    await page.shows('Which of these do you have?')
    await pick(page, 'Cameras or a video doorbell')
    await pick(page, 'Game console')
    assert.deepEqual(sentTo(site, 'PATCH /network'), [])
    network.answers = { extenders: 'yes', count: 25, types: ['camera', 'console'], asked: true }
    await page.click('Done')
    await page.shows('Found 6 of about 25')
    assert.deepEqual(sentTo(site, 'PATCH /network'), [
      { answers: { router: null, extenders: 'yes', guest: null, count: 25, types: ['camera', 'console'], asked: true } },
    ])
    assert.doesNotMatch(await page.text(), /QUESTION \d OF 5/)
  }))

  test('“Skip the rest” is never asked again', () => onNetwork((network) => {
    network.answers = {}
  }, async (page, site, network) => {
    await page.shows('QUESTION 1 OF 5')
    network.answers = { asked: true }
    await page.click('Skip the rest')
    await page.until('the answer', async () => !(await page.text()).includes('QUESTION 1 OF 5'))
    assert.deepEqual(sentTo(site, 'PATCH /network'), [{ answers: { asked: true } }])
  }))

  test('says which kinds you have that didn’t show up, and what to try', () => onNetwork((network) => {
    network.answers = { types: ['camera', 'console', 'plug', 'other'], asked: true }
  }, async (page) => {
    await page.shows('You said you have a game console, but we didn’t see one.')
    await page.shows('You said you have a smart plug or bulb, but we didn’t see one.')
    await page.shows('Turn it on and scan again.')
    await page.shows('It could also be the device we don’t know the type of.')
    assert.equal((await page.text()).match(/You said you have/g)?.length, 2)
    assert.doesNotMatch(await page.text(), /You said you have a camera/)
  }))

  test('says nothing when nothing is missing, or when nobody said', () => onNetwork((network) => {
    network.answers = { count: 5, types: ['camera', 'printer'], asked: true }
  }, async (page) => {
    await page.shows('Garage camera')
    assert.doesNotMatch(await page.text(), /Found \d+ of about|didn’t show up/)
  }))

  test('the answers can be changed later, starting from what was said', () => onNetwork((network) => {
    network.answers = { count: 25, asked: true }
    network.looking_again = true
  }, async (page) => {
    await page.shows('looks again every 2 hours today')
    await page.click('Change what you told us')
    for (const next of ['Do you use a Wi-Fi extender', 'Do you have a guest network?', 'About how many devices']) {
      await page.click('Next')
      await page.shows(next)
    }
    assert.equal(await page.run(`document.querySelector('main input[type=number]').value`), '25')
  }))
})

describe('Network, people and cameras', { concurrency: 4 }, () => {
  const section = (page: Page, id: string) => page.run<string>(`document.querySelector('[aria-labelledby="${id}"]')?.innerText ?? ''`)
  const choose = (page: Page, name: string, value: string) => page.run(`{ const list = ${row(name)}.querySelector('select')
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(list, ${JSON.stringify(value)})
    list.dispatchEvent(new Event('change', { bubbles: true })) }`)
  const view = (page: Page, label: string) =>
    page.run(`[...document.querySelectorAll('main fieldset label')].find((item) => item.innerText.trim() === ${JSON.stringify(label)}).control.click()`)
  const parts = (page: Page) => page.run<string[]>(`[...document.querySelectorAll('[aria-labelledby="network-yours"] h3[id^=part-]')].map((item) => item.innerText)`)
  const allMine = (network: Network) => network.devices.forEach((item: Network) => Object.assign(item, { answer: 'mine', ask: false }))
  const KIDS = { kind: 'name', id: 7, name: 'Kids' }

  test('cameras have a question of their own, with the doorbell and nothing else', () => onNetwork((network) => {
    Object.assign(device(network, 'Den printer'), { kind: 'doorbell', called: 'Front door', name: 'Front door' })
  }, async (page, site, network) => {
    await page.shows('Do you recognize all of these 2 cameras?')
    await page.shows('Do you recognize these 2 other devices?')
    const cameras = await section(page, 'network-cameras')
    assert.match(cameras, /Garage camera/)
    assert.match(cameras, /Front door/)
    assert.doesNotMatch(cameras, /Kitchen speaker/)
    assert.match(cameras, /This list can miss some/)
    assert.doesNotMatch(await section(page, 'network-questions'), /Garage camera|Front door/)
    for (const number of [3, 5]) Object.assign(network.devices[number], { answer: 'mine', ask: false })
    await page.click('Yes, all 2 are mine')
    await page.until('the card is gone', async () => (await section(page, 'network-cameras')) === '')
    assert.deepEqual(sentTo(site, 'POST /network/devices/answers'), [{ ids: [4, 6], answer: 'mine' }])
    await page.until('focus on the next question', async () => (await focused(page)) === 'device-3')
  }))

  test('one camera: this one, and No leads to the steps', () => onNetwork(() => {}, async (page, _site, network) => {
    await page.shows('Do you recognize this camera?')
    assert.doesNotMatch(await page.text(), /are mine/)
    Object.assign(device(network, 'Garage camera'), { answer: 'not_mine', ask: false })
    await inRow(page, 'Garage camera', 'No')
    await page.shows('Get “Garage camera” off your network')
  }))

  test('on a phone the three answers are next to each other', () => onNetwork(() => {}, async (page) => {
    await page.phone(375)
    await page.shows('Do you recognize this camera?')
    const tops = await page.run<number[]>(`[...${row('Garage camera')}.querySelectorAll('[role=group] button')].map((e) => Math.round(e.getBoundingClientRect().top))`)
    assert.equal(tops.length, 3)
    assert.equal(new Set(tops).size, 1, tops.join())
  }))

  test('whose is it: a member, nobody, or a new name', () => onNetwork(allMine, async (page, site, network) => {
    await page.shows('Yours (6)')
    await view(page, 'By person')
    await page.shows('Nobody in particular (6)')
    device(network, 'Den printer').whose = { kind: 'member', id: 1 }
    await choose(page, 'Den printer', 'member:1')
    await page.until('the part', async () => (await parts(page))[0] === 'Pat Example (1)')
    await page.until('focus on it', async () => (await focused(page)) === 'device-6')
    device(network, 'Den printer').whose = null
    await choose(page, 'Den printer', '')
    await page.shows('Nobody in particular (6)')
    assert.deepEqual(sentTo(site, 'POST /network/devices/people'), [
      { ids: [6], whose: { kind: 'member', id: 1 } }, { ids: [6], whose: null },
    ])
    await choose(page, 'Kitchen speaker', 'new')
    await page.shows('A name, like “Kids” or “Guests”')
    await page.until('focus on it', async () => page.run<boolean>(`document.activeElement === ${row('Kitchen speaker')}.querySelector('input')`))
    await page.run(`{ const box = document.activeElement
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, ' Kids ')
      box.dispatchEvent(new Event('input', { bubbles: true })) }`)
    // The same number as a member's: they're two lists.
    network.people.push({ ...KIDS, id: 1 })
    device(network, 'Kitchen speaker').whose = { kind: 'name', id: 1 }
    await inRow(page, 'Kitchen speaker', 'Save')
    await page.until('the part', async () => (await parts(page)).join() === 'Kids (1),Nobody in particular (5)')
    assert.deepEqual(sentTo(site, 'POST /network/people'), [{ name: 'Kids', ids: [3] }])
    // In the plain list it says whose.
    await view(page, 'All')
    await page.until('the name', async () => /Kids/.test(await page.run(`${row('Kitchen speaker')}.innerText`)))
    assert.doesNotMatch(await page.run(`${row('Den printer')}.innerText`), /Kids|Pat/)
    assert.doesNotMatch(await page.run(`${row('Kitchen speaker')}.innerText`), /Pat/)
  }))

  test('a name can be changed, and removing it asks first', () => onNetwork((network) => {
    allMine(network)
    network.people.push(KIDS)
    device(network, 'Kitchen speaker').whose = { kind: 'name', id: 7 }
  }, async (page, site, network) => {
    await page.shows('Yours (6)')
    await view(page, 'By person')
    await page.shows('Kids (1)')
    // Someone who signs in here is changed on the Account page, not here.
    assert.equal(await page.run(`document.querySelectorAll('main button[aria-label^=Rename]').length`), 1)
    await page.click('Rename')
    network.people[1] = { ...KIDS, name: 'Children' }
    await page.run(`{ const box = document.querySelector('[aria-labelledby="network-yours"] input[maxlength]')
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, 'Children')
      box.dispatchEvent(new Event('input', { bubbles: true })) }`)
    await page.click('Save')
    await page.shows('Children (1)')
    assert.deepEqual(sentTo(site, 'PATCH /network/people/7'), [{ name: 'Children' }])
    await page.click('Remove')
    await page.shows('Remove Children? 1 device will belong to nobody in particular.')
    assert.ok(!site.asked.includes('DELETE /network/people/7') && !site.sent.some((item) => item.to.startsWith('DELETE')))
    network.people.pop()
    device(network, 'Kitchen speaker').whose = null
    await page.run(`[...document.querySelectorAll('main button')].filter((item) => item.innerText.trim() === 'Remove').at(-1).click()`)
    await page.shows('Nobody in particular (6)')
    await page.shows('Children is off the list. The devices are still here.')
  }))

  test('by type and by connection, with what isn’t here now', () => onNetwork((network) => {
    allMine(network)
    Object.assign(device(network, 'Kitchen speaker'), { kind: 'extender', called: 'HomeWiFi extender', name: 'HomeWiFi extender' })
    Object.assign(device(network, 'Den printer'), { through: '00:00:5e:00:53:03', here: false })
  }, async (page) => {
    await page.shows('Yours (5)')
    await page.shows('Yours, but not here now (1)')
    assert.doesNotMatch(await page.text(), /Den printer/)
    await view(page, 'By type')
    await page.until('the parts', async () => (await parts(page)).join() === 'Router (1),Wi-Fi extender (1),Computer (1),Camera (1),Printer (1),Unknown (1)')
    assert.match(await page.run(`${row('Den printer')}.innerText`), /Not here now/)
    assert.doesNotMatch(await page.run(`${row('Garage camera')}.innerText`), /Not here now/)
    await view(page, 'By connection')
    await page.until('the parts', async () => (await parts(page)).join() === 'Through HomeWiFi extender (1),Everything else (5)')
    await page.shows('Some extenders and mesh systems don’t show what’s behind them.')
  }))
})

describe('Network, what a real network showed', { concurrency: 4 }, () => {
  test('an extender doesn’t borrow the address of a device behind it', () => onNetwork((network) => {
    Object.assign(device(network, 'Kitchen speaker'), { answer: 'mine', ask: false, kind: 'extender', called: 'Wi-Fi extender', name: null, sure: true, addresses: [], stands_for: 3 })
  }, async (page) => {
    await page.until('its row', () => page.run(`Boolean(${row('Wi-Fi extender')})`))
    assert.doesNotMatch(await page.run<string>(`${row('Wi-Fi extender')}.innerText`), /\d+\.\d+|undefined/)
    await page.click('Details of Wi-Fi extender')
    await page.shows('Not known. It answers for the devices behind it')
  }))

  test('a guess about storage is a sentence', () => onNetwork((network) => {
    Object.assign(device(network, 'Kitchen speaker'), { kind: 'storage', sure: false })
  }, async (page) => {
    await page.shows('Probably a storage device')
    assert.doesNotMatch(await page.text(), /Probably a storage(?! device)/)
  }))
})

describe('Network, one next step for each device', { concurrency: 4 }, () => {
  const mine = (network: Network, name: string, more: object = {}) => Object.assign(device(network, name), { answer: 'mine', ask: false, ...more })
  const buttons = (page: Page, name: string) => page.run<string[]>(`[...${row(name)}.querySelectorAll('button')].map((item) => item.innerText.trim())`)

  test('a camera gets its own checklist, one step at a time', () => onNetwork((network) => {
    mine(network, 'Garage camera')
  }, async (page, site, network) => {
    await page.shows('Yours (3)')
    assert.ok(!(await buttons(page, 'Kitchen speaker')).includes('Protect it'), 'offered before it’s yours')
    await inRow(page, 'Garage camera', 'Protect it')
    await page.until('focus on it', async () => (await focused(page)) === 'protect-4')
    await page.shows('Install what’s there, and turn on automatic updates')
    for (const title of ['Give its account a password of its own', 'Turn on two-step sign-in for its account', 'Move it to your guest network']) await page.shows(title)
    assert.doesNotMatch(await page.text(), /Whoever can sign in to the account can watch/)
    device(network, 'Garage camera').steps = ['update']
    await page.click('I’ve done this')
    await page.shows('1 of 4 steps done')
    await page.shows('Whoever can sign in to the account can watch, from anywhere.')
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/4'), [{ steps: { update: true } }])
    device(network, 'Garage camera').steps = ['guest', 'password', 'two_step', 'update']
    await page.click('I’ve done this')
    await page.shows('All 4 steps done')
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/4')[1], { steps: { password: true } })
    assert.doesNotMatch(await page.text(), /protected|secure now/i)
  }))

  test('a phone: the check opens right here, and the two are linked', () => onNetwork((network) => {
    mine(network, 'Kitchen speaker', { kind: 'phone', checklist: [], called: 'Sam’s iPhone', name: 'Sam’s iPhone', whose: { kind: 'member', id: 1 } })
  }, async (page, site) => {
    const phone = { ...site.answers['/mobile-devices'][0], id: 88, name: 'Sam’s iPhone', kind: 'iphone' }
    site.answers['POST /mobile-devices'] = phone
    await page.shows('Yours (3)')
    await inRow(page, 'Sam’s iPhone', 'Run the phone check')
    await page.shows('with the phone in your hand')
    assert.deepEqual(sentTo(site, 'POST /mobile-devices'), [])
    await page.click('Start the check')
    await page.shows('Question 1 of')
    assert.deepEqual(sentTo(site, 'POST /mobile-devices'), [{ name: 'Sam’s iPhone', kind: 'iphone', owner_user_id: 1 }])
    await page.run(`document.querySelector('dialog button[aria-label="Close without saving"]').click()`)
    await page.shows('Linked to Sam’s iPhone on your Device checks page.')
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/3'), [{ phone_id: 88 }])
  }))

  test('a phone we can’t tell the kind of: it asks, and never makes a second one', () => onNetwork((network) => {
    mine(network, 'Kitchen speaker', { kind: 'phone', checklist: [] })
  }, async (page, site) => {
    site.answers['POST /mobile-devices'] = { ...site.answers['/mobile-devices'][0], id: 88, kind: 'android' }
    await page.shows('Yours (3)')
    await inRow(page, 'Kitchen speaker', 'Run the phone check')
    await page.click('Start the check')
    await page.shows('Choose what it is first.')
    assert.deepEqual(sentTo(site, 'POST /mobile-devices'), [])
    await page.run(`{ const list = ${row('Kitchen speaker')}.querySelector('select')
      Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(list, 'android')
      list.dispatchEvent(new Event('change', { bubbles: true })) }`)
    await page.click('Start the check')
    await page.shows('Question 1 of')
    // Linking fails: trying again uses the one that was added.
    delete site.answers['PATCH /network/devices/3']
    await page.run(`document.querySelector('dialog button[aria-label="Close without saving"]').click()`)
    await page.until('the reason', async () => page.run<boolean>(`Boolean(document.querySelector('main [role=alert]')?.innerText)`))
    await page.click('Start the check')
    await page.shows('Question 1 of')
    assert.deepEqual(sentTo(site, 'POST /mobile-devices'), [{ name: 'Kitchen speaker', kind: 'android', owner_user_id: null }])
  }))

  test('a computer: the command, and it’s linked only after a yes', () => onNetwork((network) => {
    mine(network, 'Kitchen speaker', { kind: 'computer', checklist: [], called: 'Den laptop', name: 'Den laptop' })
  }, async (page, site) => {
    await page.shows('Yours (3)')
    await inRow(page, 'Den laptop', 'Install the checker on it')
    await page.shows('It works on a Mac or a Windows PC.')
    assert.ok(!site.asked.includes('/devices/pairing-codes'), 'a code was made before anyone asked')
    await page.click('Show me the command')
    await page.shows('Paste this command')
    site.answers['/devices'] = [...site.answers['/devices'], { ...site.answers['/devices'][0], id: 77, name: 'New laptop' }]
    await page.shows('Is New laptop this device?')
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/3'), [])
    await page.click('Yes, link them')
    await page.shows('Linked to New laptop on your Device checks page.')
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/3'), [{ computer_id: 77 }])
  }))

  test('a computer that has the checker already can be chosen, but not one that’s taken', () => onNetwork((network, site) => {
    mine(network, 'Kitchen speaker', { kind: 'computer', checklist: [], called: 'Den laptop', name: 'Den laptop' })
    const [first] = site.answers['/devices']
    site.answers['/devices'] = [{ ...first, id: 1, name: 'Study Mac' }, { ...first, id: 5, name: 'Attic PC' }]
  }, async (page, site) => {
    await page.shows('Yours (3)')
    await inRow(page, 'Den laptop', 'Install the checker on it')
    await page.shows('Does it have the checker already?')
    const list = `${row('Den laptop')}.querySelector('select')`
    assert.deepEqual(await page.run(`[...${list}.options].map((item) => item.text)`), ['Choose which one', 'Attic PC'])
    await page.run(`{ Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(${list}, '5');
      ${list}.dispatchEvent(new Event('change', { bubbles: true })) }`)
    await page.shows('Linked to Attic PC on your Device checks page.')
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/3'), [{ computer_id: 5 }])
  }))
})

describe('Network, the score', { concurrency: 4 }, () => {
  /** As the server works it out for these answers (backend/app/network_score.py). */
  const SCORE = {
    score: 36, checked: 4, of: 8, needed: 0, weakness_list: null as string | null, trend: { change: 6, same_checks: true },
    parts: [
      { key: 'setup', most: 30, points: 8, of: 18, checks: [
        { key: 'admin_password', worth: 10, points: 0, done: null, of: null }, { key: 'updates', worth: 8, points: 8, done: null, of: null },
        { key: 'wifi_security', worth: 7, points: null, done: null, of: null }, { key: 'guest', worth: 5, points: null, done: null, of: null }] },
      { key: 'checks', most: 30, points: null, of: 0, checks: [{ key: 'ports', worth: 30, points: null, done: null, of: null }] },
      { key: 'actions', most: 20, points: 4, of: 15, checks: [
        { key: 'looked', worth: 8, points: 4, done: 3, of: 6 }, { key: 'checklists', worth: 7, points: 0, done: 0, of: 4 }] },
      { key: 'weaknesses', most: 20, points: null, of: 0, checks: [{ key: 'known', worth: 20, points: null, done: null, of: null }] },
    ],
    fixes: [
      { key: 'admin_password', gain: 31, device: null }, { key: 'checklists', gain: 22, device: { id: 4, name: 'Garage camera' } },
      { key: 'looked', gain: 12, device: null },
    ],
    after: 88 as number | null,
  }
  const scored = (network: Network) => {
    Object.assign(device(network, 'Garage camera'), { answer: 'mine', ask: false })
    network.answers = { asked: true, admin_password: 'no', updates: 'yes', wifi_security: 'unknown' }
    network.score = structuredClone(SCORE)
  }
  const text = (page: Page) => page.run<string>(`document.querySelector('[aria-labelledby="network-score"]')?.innerText ?? ''`)

  test('too little to say: no number, and the next question', () => onNetwork(() => {}, async (page) => {
    await page.shows('Answer 2 more questions about your router to see it.')
    assert.doesNotMatch(await text(page), /out of 100|\d+ points/)
    await page.click('Answer the next one')
    await page.shows('Have you changed it?')
    assert.equal(await page.run(`document.activeElement.closest('details').id`), 'router-admin_password')
  }))

  test('the number, what it’s based on, the trend and what helps most', () => onNetwork(scored, async (page) => {
    await page.shows('Based on 4 of 8 checks')
    const shown = await text(page)
    assert.match(shown, /36 out of 100 · Needs work/)
    assert.match(shown, /Up 6 since last week/)
    assert.ok(shown.indexOf('Change your router’s admin password') < shown.indexOf('Do the steps for Garage camera'))
    assert.match(shown, /\+31/)
    // One of them can bring steps of its own, so it isn’t exact.
    assert.match(shown, /Together these would bring it from 36 to about 88\./)
    assert.doesNotMatch(await page.text(), /protected|completely secure|100% safe/i)
  }))

  test('one thing left that’s exact: no “about”', () => onNetwork((network) => {
    scored(network)
    Object.assign(network.score, { fixes: [{ key: 'admin_password', gain: 31, device: null }], after: 67 })
  }, async (page) => page.shows('This would bring it from 36 to 67.')))

  test('four parts; what isn’t checked yet says so and shows no points', () => onNetwork(scored, async (page) => {
    await page.shows('Based on 4 of 8 checks')
    await page.run(`document.querySelector('[aria-labelledby="network-score"] details').open = true`)
    const part = (name: string) => page.run<string>(`document.querySelector('[aria-label="${name}"]').innerText`)
    assert.match(await part('Network setup'), /8 of 18 points\s+30 points when everything here is checked/)
    assert.match(await part('What you’ve done here'), /4 of 15 points[^]*Devices you’ve looked at: 3 of 6/)
    for (const name of ['Check results', 'Known weaknesses']) {
      assert.match(await part(name), /Not checked yet/)
      assert.doesNotMatch(await part(name), /\d/)
    }
    assert.match(await text(page), /counts neither for nor against you/)
  }))

  for (const [name, button, focus] of [
    ['the router’s steps', 'Change your router’s admin password', 'router-admin_password'],
    ['a device’s steps, also from the list by person', 'Do the steps for Garage camera', 'protect-4'],
    ['the devices to look at', 'Look at the devices you haven’t yet', 'network-questions'],
  ]) {
    test(`a fix goes to ${name}`, () => onNetwork(scored, async (page) => {
      await page.shows('What helps most')
      await page.run(`[...document.querySelectorAll('main fieldset label')].find((item) => item.innerText.trim() === 'By person').control.click()`)
      await page.run(`[...document.querySelectorAll('[aria-labelledby="network-score"] ol button')].find((item) => item.innerText.startsWith(${JSON.stringify(button)})).click()`)
      await page.until('focus there', async () => page.run<boolean>(`document.activeElement.id === '${focus}' || document.activeElement.closest('details')?.id === '${focus}'`))
    }))
  }

  test('each step in the router can be answered, and changed', () => onNetwork(scored, async (page, site, network) => {
    await page.shows('What helps most')
    const task = (key: string) => `document.getElementById('router-${key}')`
    const say = (key: string, label: string) => page.run(`{ ${task(key)}.open = true; [...${task(key)}.querySelectorAll('[role=group] button')].find((item) => item.innerText === ${JSON.stringify(label)}).click() }`)
    assert.match(await page.run(`${task('admin_password')}.querySelector('summary').innerText`), /Not yet/)
    network.answers = { ...network.answers, admin_password: 'yes' }
    network.score = { ...network.score, score: 67, fixes: [], after: 67 }
    await say('admin_password', 'Yes')
    await page.shows('67')
    await page.shows('That doesn’t mean nothing can happen.')
    assert.match(await page.run(`${task('admin_password')}.querySelector('summary').innerText`), /Done/)
    assert.deepEqual(await page.run(`[...${task('admin_password')}.querySelectorAll('[aria-pressed=true]')].map((item) => item.innerText)`), ['Yes'])
    await say('guest', 'I don’t know')
    await page.until('both', async () => sentTo(site, 'PATCH /network').length === 2)
    assert.deepEqual(sentTo(site, 'PATCH /network'), [{ answers: { admin_password: 'yes' } }, { answers: { guest: 'unknown' } }])
  }))
})

describe('Network, known weaknesses', { concurrency: 4 }, () => {
  const LISTED = [
    { id: 'CVE-2026-10002', name: 'Sample Home X100 Made-Up Vulnerability', added: '2026-12-01' },
    { id: 'CVE-2026-10001', name: 'Sample Home Older Made-Up Vulnerability', added: '2026-11-02' },
  ]
  const weak = (network: Network, more = {}) => Object.assign(device(network, 'Garage camera'), {
    answer: 'mine', ask: false, model: 'X100', weaknesses: { found: LISTED, count: 7, settled: false }, ...more,
  })
  const note = (page: Page) => page.run<string>(`document.getElementById('weakness-4')?.closest('section').innerText ?? ''`)

  test('says it may be affected, never that it is, and shows the way', () => onNetwork((network) => {
    weak(network)
  }, async (page) => {
    await page.shows('This model may be affected by a known weakness')
    assert.match(await note(page), /doesn’t say which versions, so yours may be fixed already/)
    await page.click('How, and what the list says')
    await page.shows('And 5 older.')
    // CISA's terms: no hint that it stands behind Security Hub.
    assert.match(await note(page), /It isn’t involved in Security Hub and doesn’t endorse it\./)
    const links = await page.run<{ to: string; rel: string }[]>(`[...document.getElementById('weakness-4').closest('section').querySelectorAll('a')].map((item) => ({ to: item.href, rel: item.rel }))`)
    // The number only: no maker or model, and not where the visitor came from.
    assert.deepEqual(links, LISTED.map(({ id }) => ({ to: `https://nvd.nist.gov/vuln/detail/${id}`, rel: 'noopener noreferrer' })))
    assert.match(await note(page), /Sample Home X100 Made-Up Vulnerability, listed .*2026/)
    assert.doesNotMatch(await withoutMenuLink(page), /is affected|is vulnerable|you’ve been|hacked|danger/i)
  }))

  test('“I’ve updated it” saves that, and the note goes', () => onNetwork((network, site) => {
    weak(network)
    const after = structuredClone(network)
    weak(after, { weaknesses: { found: LISTED, count: 7, settled: true }, steps: ['known'] })
    site.answers['PATCH /network/devices/4'] = after
  }, async (page, site) => {
    await page.shows('This model may be affected')
    await page.click('I’ve updated it')
    await page.shows('You’ll hear about it again if something newer is listed.')
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/4'), [{ steps: { known: true } }])
    assert.equal(await note(page), '')
    assert.equal(await focused(page), 'device-4')
    await page.click('Details of Garage camera')
    await page.shows('On the public list, and you updated it since')
  }))

  test('if it can’t be saved, the note stays', () => onNetwork((network, site) => {
    weak(network)
    site.failing.set('/network/devices/4', 'error')
  }, async (page) => {
    await page.shows('This model may be affected')
    await page.click('I’ve updated it')
    await page.shows('That couldn’t be saved. Try again.')
    assert.match(await note(page), /may be affected/)
    assert.doesNotMatch(await page.text(), /You’ll hear about it again/)
  }))

  test('nothing on the list, and not compared, aren’t the same', () => onNetwork((network) => {
    weak(network, { weaknesses: { found: [], count: 0, settled: false } })
    Object.assign(device(network, 'Den printer'), { answer: 'mine', ask: false })
  }, async (page) => {
    await page.shows('Yours (4)')
    await page.click('Details of Garage camera')
    await page.shows('The public list doesn’t name this model. Some of its entries don’t say which models they mean')
    await page.click('Details of Den printer')
    await page.until('its details', () => page.run(`${row('Den printer')}.innerText.includes('Why we think so')`))
    assert.doesNotMatch(await page.run<string>(`${row('Den printer')}.innerText`), /weakness/i)
    assert.equal(await note(page), '')
  }))

  for (const [when, list, says] of [
    ['there’s no list', null, 'This Security Hub doesn’t have the public list to compare your devices with.'],
    ['no device says its model', '2026-12-31', 'None of your devices tells us its exact model, so there’s nothing to compare.'],
  ] as const) {
    test(`the score says why it isn’t checked: ${when}`, () => onNetwork((network) => {
      const checks = (keys: [string, number][]) => keys.map(([key, worth]) => ({ key, worth, points: null, done: null, of: null }))
      network.score = {
        score: 50, checked: 3, of: 7, needed: 0, trend: null, fixes: [], after: 50, weakness_list: list,
        parts: [['setup', 30, 'guest'], ['checks', 30, 'ports'], ['actions', 20, 'looked'], ['weaknesses', 20, 'known']]
          .map(([key, most, check]) => ({ key, most, points: null, of: 0, checks: checks([[check as string, most as number]]) })),
      }
    }, async (page) => {
      await page.shows('Based on 3 of 7 checks')
      await page.run(`document.querySelector('[aria-labelledby="network-score"] details').open = true`)
      await page.shows(says)
    }))
  }

  test('the fix in the score goes to the note, also in the list by person', () => onNetwork((network) => {
    weak(network)
    Object.assign(network.score, { score: 60, checked: 4, needed: 0, fixes: [{ key: 'known', gain: 9, device: { id: 4, name: 'Garage camera' } }], after: 69 })
  }, async (page) => {
    await page.shows('What helps most')
    await page.run(`[...document.querySelectorAll('main fieldset label')].find((item) => item.innerText.trim() === 'By person').control.click()`)
    await page.run(`[...document.querySelectorAll('[aria-labelledby="network-score"] ol button')].find((item) => item.innerText.startsWith('Update Garage camera')).click()`)
    await page.until('focus on the note', async () => (await focused(page)) === 'weakness-4')
  }))
})

describe('Network, open doors', { concurrency: 4 }, () => {
  const NONE = { cannot: null, state: null, problem: null, again_in: 0, found: null }
  const open = (door: string, level: string, numbers: number[], allowed = false) => ({ door, level, numbers, allowed })
  const results = (...doors: ReturnType<typeof open>[]) => ({
    ...NONE, state: 'done', again_in: 3000,
    found: { at: '2026-12-31T12:00:00Z', answered: true, open: doors, to_close: doors.filter((item) => item.level === 'risky' && !item.allowed).map((item) => item.door) },
  })
  const camera = (network: Network, doors: object | null = NONE) => Object.assign(device(network, 'Garage camera'), { answer: 'mine', ask: false, doors })
  const section = (page: Page) => page.run<string>(`document.getElementById('doors-4')?.closest('section').innerText ?? ''`)
  const details = async (page: Page) => {
    await page.shows('Garage camera')
    await page.click('Details of Garage camera')
    await page.until('the section', async () => (await section(page)) !== '')
  }
  const CHECK = 'POST /network/devices/4/doors'

  test('asks first, says what can happen, and Not now sends nothing', () => onNetwork((network, site) => {
    camera(network)
    const after = structuredClone(network)
    camera(after, { ...NONE, state: 'waiting' })
    site.answers[CHECK] = after
  }, async (page, site) => {
    await details(page)
    await page.click('Check which doors are open')
    await page.shows('Some cheap devices can freeze or restart when checked. Check this device?')
    await page.until('focus on the question', async () => (await focused(page)) === 'doors-4-ask')
    assert.deepEqual(sentTo(site, CHECK), [])
    await page.click('Not now')
    await page.until('focus back', async () => (await focused(page)) === 'doors-4')
    assert.doesNotMatch(await section(page), /freeze/)
    assert.deepEqual(sentTo(site, CHECK), [])
    await page.click('Check which doors are open')
    await page.click('Yes, check Garage camera')
    await page.shows('Your Mac starts within two minutes')
    assert.deepEqual(sentTo(site, CHECK), [{ check_this_device: true }])
    assert.doesNotMatch(await section(page), /Yes, check/)
  }))

  test('the results show up by themselves', () => onNetwork((network) => {
    camera(network, { ...NONE, state: 'running' })
  }, async (page, _site, network) => {
    await details(page)
    assert.match(await section(page), /checking it now/)
    camera(network, results(open('telnet', 'risky', [23]), open('settings', 'look', [80, 443]), open('video', 'expected', [554])))
    await page.until('the results', async () => /Remote sign-in without encryption \(Telnet\)\s+Better closed/.test(await section(page)))
    assert.match(await section(page), /A settings page\s+Often normal[^]*Ports 80, 443/)
    assert.match(await section(page), /A video stream\s+Normal for this type of device/)
    assert.match(await section(page), /You can check it again in 50 minutes/)
    assert.doesNotMatch(await section(page), /Check again/)
  }))

  test('something to close: a note on the device leads to what to do', () => onNetwork((network) => {
    camera(network, results(open('telnet', 'risky', [23])))
  }, async (page) => {
    await page.shows('A door is open that’s better closed')
    await page.click('What it is, and how to close it')
    await page.until('focus there', async () => (await focused(page)) === 'doors-4')
    await page.run(`document.getElementById('doors-4').closest('section').querySelector('details').open = true`)
    assert.match(await section(page), /look for “Telnet”/)
    assert.doesNotMatch(await withoutMenuLink(page), /hacked|danger|attack in progress/i)
  }))

  test('open on purpose: sent with what was allowed before, and it can be taken back', () => onNetwork((network, site) => {
    camera(network, results(open('telnet', 'risky', [23]), open('screen', 'risky', [5900], true)))
    const after = structuredClone(network)
    camera(after, results(open('telnet', 'risky', [23], true), open('screen', 'risky', [5900], true)))
    site.answers['PATCH /network/devices/4/doors'] = after
  }, async (page, site) => {
    await details(page)
    await page.click('It’s open on purpose: Remote sign-in without encryption (Telnet)')
    await page.shows('open on purpose. It no longer counts.')
    await page.until('no note', () => page.run(`!document.getElementById('doors-note-4')`))
    await page.click('Not on purpose: Remote control of its screen')
    await page.until('both', async () => sentTo(site, 'PATCH /network/devices/4/doors').length === 2)
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/4/doors'), [{ on_purpose: ['telnet', 'screen'] }, { on_purpose: ['telnet'] }])
  }))

  test('nothing open, and no answer, aren’t the same', () => onNetwork((network) => {
    camera(network, results())
    Object.assign(device(network, 'Den printer'), { answer: 'mine', ask: false, doors: { ...results(), found: { ...results().found, answered: false } } })
  }, async (page) => {
    await details(page)
    assert.match(await section(page), /None of the doors on our list is open. Other doors aren’t checked/)
    await page.click('Details of Den printer')
    await page.until('its details', () => page.run(`${row('Den printer')}.innerText.includes('It didn’t answer at all')`))
    assert.doesNotMatch(await page.run<string>(`${row('Den printer')}.innerText`), /None of the doors/)
  }))

  test('an error of the Mac’s own is never “it didn’t answer”', () => onNetwork((network) => {
    camera(network, { ...NONE, state: 'problem', problem: 'failed', again_in: 3600 })
  }, async (page) => {
    await page.click('Details of Garage camera')
    await page.shows('Something went wrong with your Mac’s own connection, so this says nothing about the device.')
    assert.doesNotMatch(await section(page), /didn’t answer/)
  }))

  test('why it didn’t work, with the last results still there', () => onNetwork((network) => {
    camera(network, { ...results(open('ftp', 'risky', [21])), state: 'problem', problem: 'gone', again_in: 0 })
  }, async (page) => {
    await details(page)
    assert.match(await section(page), /couldn’t find it[^]*try again[^]*\(FTP\)[^]*Check again/)
  }))

  test('what can’t be checked says why, without a button', () => onNetwork((network) => {
    camera(network, { ...NONE, cannot: 'behind' })
  }, async (page) => {
    await details(page)
    assert.match(await section(page), /behind an extender that hides it/)
    assert.equal(await page.run(`document.getElementById('doors-4').closest('section').querySelectorAll('button').length`), 0)
  }))

  test('not yours: nothing about doors', () => onNetwork((network) => {
    camera(network, null)
  }, async (page) => {
    await page.shows('Garage camera')
    await page.click('Details of Garage camera')
    await page.shows('Why we think so')
    assert.equal(await section(page), '')
  }))

  test('if it can’t be started it says so', () => onNetwork((network, site) => {
    camera(network)
    site.failing.set('/network/devices/4/doors', 'error')
  }, async (page) => {
    await details(page)
    await page.click('Check which doors are open')
    await page.click('Yes, check Garage camera')
    await page.shows('The check couldn’t be started. Try again.')
    assert.doesNotMatch(await section(page), /starts within|checking it now/)
  }))

  test('from the protect steps, and from the score', () => onNetwork((network) => {
    camera(network)
    Object.assign(device(network, 'Den printer'), { answer: 'mine', ask: false, doors: results(open('ftp', 'risky', [21])) })
    Object.assign(network.score, { score: 60, checked: 4, needed: 0, fixes: [{ key: 'ports', gain: 9, device: { id: 6, name: 'Den printer' } }], after: 69 })
  }, async (page) => {
    await page.click('Protect it: Garage camera')
    await page.click('Also: check which doors are open on it')
    await page.until('focus there', async () => (await focused(page)) === 'doors-4')
    await page.run(`[...document.querySelectorAll('[aria-labelledby="network-score"] ol button')].find((item) => item.innerText.startsWith('Close the open door on Den printer')).click()`)
    await page.until('focus on the note', async () => (await focused(page)) === 'doors-note-6')
  }))
})

describe('Outside the Network page', { concurrency: 4 }, () => {
  const found = {
    key: 'network:device:9:new', kind: 'network_new', severity: 'warning', title: 'New device on your Wi-Fi: do you recognize it?',
    detail: 'Porch Cam, first seen Dec 30, 2026. Open Network to say whether it’s yours.', page: 'Network', on: '2026-12-30',
  }

  test('a new device in the bell leads to the Network page', () => onNetwork((_network, site) => {
    site.answers['/reminders'] = { items: [found], hidden: 0 }
  }, async (page) => {
    await page.click('Overview', 'aside')
    await page.shows('Security score')
    await page.run(`document.querySelector('header button[aria-label*="eminder"]').click()`)
    await page.shows('New device on your Wi-Fi: do you recognize it?')
    await page.shows('Porch Cam, first seen')
    await page.run(`[...document.querySelectorAll('button')].find((item) => item.innerText.trim() === 'Open Network').click()`)
    await page.until('the Network page', () => page.run(`document.querySelectorAll('h1').length === 1 && document.querySelector('h1').innerText === 'Network'`))
  }))

  const parts = `[...document.querySelector('[aria-labelledby="score-heading"]').querySelectorAll('li')].map((item) => item.innerText.replace(/\\s+/g, ' '))`

  test('the security score shows the network as a part only once it has a score', () => onNetwork(() => {}, async (page, site) => {
    await page.click('Overview', 'aside')
    await page.shows('Security score')
    assert.deepEqual((await page.run<string[]>(parts)).filter((part) => part.startsWith('Network')), [])
    Object.assign(site.answers['/overview'].score, { network_points: 6, network_max: 10, network_score: 62, controls_max: 35 })
    await page.click('Refresh data')
    await page.shows('A tenth of your network score (62 of 100)')
    assert.deepEqual((await page.run<string[]>(parts)).filter((part) => part.startsWith('Network')), ['Network 6 of 10 A tenth of your network score (62 of 100)'])
    await page.run(`document.querySelector('[aria-labelledby="score-heading"] summary').click()`)
    await page.shows('The checklist makes room for it')
  }))
})

describe('Many devices', { concurrency: 4 }, () => {
  /** This many more speakers, called "Speaker 1", "Speaker 2"... */
  const speakers = (network: Network, count: number, more = {}) => {
    const like = device(network, 'Kitchen speaker')
    for (let n = 1; n <= count; n++) {
      network.devices.push({ ...like, id: 100 + n, name: `Speaker ${n}`, called: `Speaker ${n}`, announced_names: [`Speaker ${n}`],
        hardware: `00:00:5e:00:54:${n.toString(16).padStart(2, '0')}`, addresses: [`192.168.7.${100 + n}`], ...more })
    }
  }
  const type = (page: Page, text: string) => page.run(`(() => { const box = document.querySelector('main input[type=search]')
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, ${JSON.stringify(text)})
    box.dispatchEvent(new Event('input', { bubbles: true })) })()`)
  const names = (page: Page) => page.run<string[]>(`[...document.querySelectorAll('main li h3')].map((item) => item.innerText)`)

  test('a few are quicker to look through: no box', () => onNetwork((network) => speakers(network, 8), async (page) => {
    await page.shows('Speaker 8')
    assert.equal(await page.run(`document.querySelectorAll('main input[type=search]').length`), 0)
  }))

  test('found by name, type, maker, person and address', () => onNetwork((network) => {
    speakers(network, 12)
    device(network, 'Den printer').whose = { kind: 'member', id: 1 }
  }, async (page) => {
    await page.shows('Find a device')
    for (const [typed, expected] of [
      ['garage', ['Garage camera']], ['CAMERA sample', ['Garage camera']], ['pat’s', []], ['pat', ['Den printer']], ['Printer', ['Den printer']],
      ['192.168.7.101', ['Speaker 1']], ['7.101', ['Speaker 1']], ['00-00-5E-00-53-06', ['Den printer']], ['00005e005306', ['Den printer']],
      ['192.168.7.1', ['HomeWiFi']], ['zebra', []],
    ] as [string, string[]][]) {
      await type(page, typed)
      await page.shows(expected.length ? `${expected.length} of 18 devices` : 'No device matches')
      assert.deepEqual(await names(page), expected, typed)
    }
    await page.click('Show all')
    await page.shows('Speaker 12')
    assert.equal((await names(page)).length, 18)
    assert.equal(await page.run('document.activeElement.type'), 'search')
  }))

  test('“all of these” means the found ones, and nothing else', () => onNetwork((network) => speakers(network, 12, { kind: 'camera' }), async (page, site) => {
    await page.shows('Find a device')
    await type(page, 'speaker 1')
    await page.shows('4 of 18 devices')
    await page.click('Yes, all 4 are mine')
    await page.shows('4 devices marked as yours.')
    assert.deepEqual(sentTo(site, 'POST /network/devices/answers'), [{ ids: [101, 110, 111, 112], answer: 'mine' }])
  }))

  test('ones chosen before searching aren’t sent along unseen', () => onNetwork((network) => speakers(network, 12), async (page, site) => {
    await page.click('Choose several')
    await page.click('Choose all 15')
    await type(page, 'speaker 12')
    await page.shows('1 chosen')
    await page.click('These are all mine')
    await page.shows('Speaker 12: yours.')
    assert.deepEqual(sentTo(site, 'POST /network/devices/answers'), [{ ids: [112], answer: 'mine' }])
  }))

  test('one that isn’t here now is found too, and 2 comes before 10', () => onNetwork((network) => {
    speakers(network, 12, { answer: 'mine', ask: false })
    device(network, 'Speaker 7').here = false
  }, async (page) => {
    await page.shows('Yours, but not here now (1)')
    assert.deepEqual((await names(page)).filter((name) => name.startsWith('Speaker')), [1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12].map((n) => `Speaker ${n}`))
    await type(page, 'speaker 7')
    await page.shows('1 of 18 devices')
    assert.deepEqual(await names(page), ['Speaker 7'])
  }))

  test('a fix from the score isn’t hidden by an old search', () => onNetwork((network) => {
    speakers(network, 12)
    Object.assign(network.score, { score: 60, needed: 0, fixes: [{ key: 'looked', gain: 5, device: null }], after: 65 })
  }, async (page) => {
    await page.shows('Find a device')
    await type(page, 'homewifi')
    await page.shows('1 of 18 devices')
    await page.run(`[...document.querySelectorAll('main button')].find((item) => item.closest('section')?.innerText.includes('What helps most') && !item.closest('form')).click()`)
    await page.shows('Speaker 12')
    assert.equal(await page.run(`document.querySelector('main input[type=search]').value`), '')
  }))
})

describe('Network, with only a keyboard', { concurrency: 4 }, () => {
  // Everything in the page that can be used now, by a number of its own.
  const usable = `[...document.querySelectorAll('main button, main a[href], main summary, main input, main select')]
    .filter((item) => !item.disabled && item.checkVisibility({ visibilityProperty: true }) && !(item.type === 'radio' && !item.checked
      && document.querySelector('input[name="' + item.name + '"]:checked')))`
  const call = `(item) => (item.getAttribute('aria-label') || item.labels?.[0]?.innerText || item.innerText || item.title || '').trim()`

  /** Tab to the thing with this name, and say what was passed. */
  async function tabTo(page: Page, name: string, most = 200) {
    for (let presses = 0; presses < most; presses++) {
      await page.press('Tab')
      if (await page.run<string>(`(${call})(document.activeElement)`) === name) return
    }
    assert.fail(`${most} times Tab never got to “${name}”`)
  }

  test('Tab reaches everything, in the order it’s shown, and it can be seen where you are', () => onNetwork((network) => {
    network.answers = { router: 'netgear', asked: true }
  }, async (page) => {
    await page.shows('Garage camera')
    const all = await page.run<number>(`(window.usable = ${usable}).length`)
    assert.ok(all > 20, `only ${all} things to use`)
    const reached: number[] = []
    for (let presses = 0; presses < all + 100 && new Set(reached).size < all; presses++) {
      await page.press('Tab')
      const at = await page.run<{ number: number; name: string; seen: boolean; marked: boolean }>(`(() => {
        const item = document.activeElement, box = item.getBoundingClientRect(), style = getComputedStyle(item)
        const ring = (it) => { const s = getComputedStyle(it); return (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== 'none' }
        return { number: window.usable.indexOf(item), name: (${call})(item), marked: ring(item) || Boolean(item.closest('label') && ring(item.closest('label'))),
          seen: style.opacity !== '0' && box.width > 0 && box.bottom > 0 && box.top < innerHeight }
      })()`)
      if (at.number < 0) continue // the menu, and the bar on top
      assert.ok(at.name, `no name: ${await page.run<string>('document.activeElement.outerHTML.slice(0, 300)')}`)
      assert.ok(at.seen, `“${at.name}” isn’t in sight when it’s reached`)
      assert.ok(at.marked, `nothing shows that “${at.name}” is reached`)
      reached.push(at.number)
    }
    assert.deepEqual(reached, [...reached].sort((a, b) => a - b))
    const missed = await page.run<string[]>(`window.usable.filter((_item, number) => !${JSON.stringify(reached)}.includes(number)).map(${call})`)
    assert.deepEqual(missed, [])
  }))

  test('from the box to the first scan', () => onNetwork(notAgreed, async (page, site) => {
    await page.shows('Only scan a network you own or are allowed to scan.')
    await page.run(`document.getElementById('network-consent')?.focus()`)
    for (let presses = 0; presses < 20 && await page.run<string>('document.activeElement.type') !== 'checkbox'; presses++) await page.press('Tab')
    await page.press('Space')
    await tabTo(page, 'This is my home network', 20)
    await page.press('Enter')
    await page.until('the request', async () => sentTo(site, 'POST /network/agree').length === 1)
  }))

  test('an answer, and on to the next one', () => onNetwork(() => {}, async (page, site, network) => {
    await page.shows('Garage camera')
    site.answers['POST /network/devices/answers'] = {
      ...network, devices: network.devices.map((item: Network) => (item.name === 'Garage camera' ? { ...item, answer: 'mine', ask: false } : item)),
    }
    for (let presses = 0; presses < 200 && !(await page.run<boolean>(`${row('Garage camera')}.contains(document.activeElement)`)); presses++) await page.press('Tab')
    await page.run('window.at = document.activeElement.innerText')
    assert.match(await page.run<string>('window.at'), /Yes, mine/)
    await page.press('Enter')
    await page.until('focus on the next question', async () => (await focused(page)) === 'device-3')
    assert.deepEqual(sentTo(site, 'POST /network/devices/answers'), [{ ids: [4], answer: 'mine' }])
    await page.press('Tab')
    assert.equal(await page.run(`document.getElementById('device-3').closest('li').contains(document.activeElement)`), true)
  }))
})

describe('Network, which device is this, step by step', { concurrency: 4 }, () => {
  const START = 'Find out which is which, step by step'
  const OFF = 'Unplug or turn off one device, then scan again'
  const scan = (id: number, state = 'done', more = {}) => ({
    id, state, problem: null, asked_at: new Date().toISOString(), started_at: null, finished_at: state === 'done' ? new Date().toISOString() : null,
    found: null, new: null, this_is_home: false, by_itself: false, ...more,
  })
  /** Asking for a scan answers that it's waiting; `done` is what the page hears next. */
  const asks = (site: Site, network: Network, id: number) => {
    site.answers['POST /network/scans'] = { ...network, scan: scan(id, 'waiting'), ask_again_in: 300 }
  }
  const ends = (site: Site, network: Network, id: number, away: string[], more = {}) => {
    site.answers['/network'] = {
      ...network, scan: scan(id), last_done: scan(id), ask_again_in: 0,
      devices: network.devices.map((item: Network) => ({ ...item, here: !away.includes(item.called) })), ...more,
    }
  }
  const card = (page: Page) => page.run<string>(`document.getElementById('which-heading')?.closest('section').innerText ?? ''`)
  const type = (page: Page, name: string) => page.run(`{
    const field = document.getElementById('which-heading').closest('section').querySelector('input')
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(field, ${JSON.stringify(name)})
    field.dispatchEvent(new Event('input', { bubbles: true })) }`)

  test('one went away: says which, and the name I give it is saved as mine', () => onNetwork(() => {}, async (page, site, network) => {
    await page.click(START)
    await page.shows(OFF)
    await page.until('focus on the step', async () => (await focused(page)) === 'which-heading')
    assert.match(await card(page), /Not an alarm, a medical device, your router, a Wi-Fi extender or Study Mac/)
    asks(site, network, 2)
    await page.click('It’s off. Scan again')
    await page.shows('Looking for what went away…')
    assert.deepEqual(sentTo(site, 'POST /network/scans'), [{ this_is_home: false }])
    ends(site, network, 2, ['Unknown device'])
    await page.shows('This one went away')
    await page.until('focus on the answer', async () => (await focused(page)) === 'which-heading')
    assert.match(await card(page), /Unknown device/)
    assert.match(await card(page), /probably the one you turned off/)
    await type(page, '  Hall lamp ')
    await page.click('It’s mine, save the name')
    await page.shows('Saved as Hall lamp. You can turn it on again.')
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/5'), [{ name: 'Hall lamp' }])
    assert.deepEqual(sentTo(site, 'POST /network/devices/answers'), [{ ids: [5], answer: 'mine' }])
    assert.equal(await card(page), '')
  }))

  test('several went away: turn it on again, and the one that comes back is it', () => onNetwork(() => {}, async (page, site, network) => {
    await page.click(START)
    asks(site, network, 2)
    await page.click('It’s off. Scan again')
    await page.shows('Looking for what went away…')
    ends(site, network, 2, ['Unknown device', 'Den printer'])
    await page.shows('2 devices went away')
    assert.match(await card(page), /Den printer/)
    await page.click('Next: turn it on again')
    await page.shows('Now turn it on again')
    asks(site, network, 3)
    await page.click('It’s on. Scan again')
    await page.shows('Looking for what came back…')
    ends(site, network, 3, ['Unknown device'])
    await page.shows('This one came back')
    assert.match(await card(page), /Den printer/)
    assert.doesNotMatch(await card(page), /Unknown device/)
  }))

  test('nothing went away, and a phone did: says so, never which phone', () => onNetwork((network) => {
    Object.assign(device(network, 'Den printer'), { kind: 'phone', name: 'Their phone', called: 'Their phone' })
  }, async (page, site, network) => {
    await page.click(START)
    asks(site, network, 2)
    await page.click('It’s off. Scan again')
    await page.shows('Looking for what went away…')
    ends(site, network, 2, ['Their phone'])
    await page.shows('Nothing we can point to went away')
    assert.match(await card(page), /A phone, tablet, watch or computer went quiet too\. We don’t say which/)
    assert.doesNotMatch(await card(page), /Their phone/)
  }))

  test('a scan that fails says so, and can be asked for again', () => onNetwork(() => {}, async (page, site, network) => {
    await page.click(START)
    asks(site, network, 2)
    await page.click('It’s off. Scan again')
    await page.shows('Looking for what went away…')
    ends(site, network, 2, ['Unknown device'], { scan: scan(2, 'problem', { problem: 'no_answer' }), last_done: network.last_done })
    await page.shows('That scan didn’t work')
    assert.doesNotMatch(await card(page), /went away/)
  }))

  test('waits for the five minutes between scans, and says how long', () => onNetwork((network) => {
    network.ask_again_in = 170
  }, async (page, site) => {
    await page.click(START)
    await page.shows('You can scan again in 3 minutes. Leave it off until then.')
    assert.equal(await page.run(`[...document.querySelectorAll('button')].find((item) => item.innerText === 'It’s off. Scan again').disabled`), true)
    assert.deepEqual(sentTo(site, 'POST /network/scans'), [])
  }))

  test('a reload goes on where it was, stopping ends it, and no name is kept in the browser', () => onNetwork(() => {}, async (page) => {
    await page.click(START)
    await page.shows(OFF)
    const kept = await page.run<string>(`sessionStorage.getItem('securityHub.network.which')`)
    assert.deepEqual(Object.keys(JSON.parse(kept)).sort(), ['among', 'network', 'scan', 'stage', 'startedAt'])
    await page.run('location.reload()')
    await page.until('the app again', () => page.run(`Boolean(document.querySelector('aside')) && !document.getElementById('which-heading')`))
    await page.click('Network', 'aside')
    await page.shows(OFF)
    await page.click('Stop looking')
    await page.until('it closed', async () => (await card(page)) === '')
    assert.equal(await page.run(`sessionStorage.getItem('securityHub.network.which')`), null)
    await page.shows(START)
  }))

  test('only “not sure” ones left: it can start there', () => onNetwork((network) => {
    for (const item of network.devices) if (!item.is_router && !item.computer) Object.assign(item, { answer: 'not_sure', ask: false })
  }, async (page) => {
    await page.shows('Not sure yet')
    await page.click(START)
    await page.shows(OFF)
  }))
})

describe('Network, what an unknown device is', { concurrency: 4 }, () => {
  const how = 'How do I find out what an unknown device is?'
  const open = (page: Page) => page.run(`[...document.querySelectorAll('main summary')].find((item) => item.innerText === ${JSON.stringify(how)}).click()`)

  test('three ways to find out, and nothing is sent', () => onNetwork(() => {}, async (page, site) => {
    await page.shows(how)
    assert.doesNotMatch(await page.text(), /Compare the address/)
    await open(page)
    await page.shows('Compare the address.')
    const text = await page.text()
    assert.match(text, /not an alarm or a medical device/)
    assert.match(text, /is probably it/)
    assert.doesNotMatch(text, /behind a Wi-Fi extender/)
    assert.deepEqual(site.sent.filter((item) => item.to.includes('/network')), [])
  }))

  test('behind an extender: look in its app too', () => onNetwork((network) => {
    Object.assign(network.devices.find((item: Network) => item.kind === 'unknown'), { through: '00:00:5e:00:53:03', hardware: null })
  }, async (page) => {
    await page.shows(how)
    await open(page)
    await page.shows('look in its own app too')
  }))

  test('not when every device says what it is', () => onNetwork((network) => {
    network.devices = network.devices.filter((item: Network) => item.kind !== 'unknown')
  }, async (page) => {
    await page.shows('Do you recognize')
    assert.ok(!(await page.text()).includes(how))
  }))

  for (const [name, answer] of [['Unknown device', null], ['Garage camera', null], ['Unknown device', 'not_sure']] as const) {
    test(`${name}, ${answer ?? 'not answered'}: says when it isn’t here now`, () => onNetwork((network) => {
      Object.assign(network.devices.find((item: Network) => item.called === name), { here: false, answer, ask: answer === null })
    }, async (page) => {
      await page.until('the device', () => page.run<boolean>(`Boolean(${row(name)})`))
      assert.match(await page.run<string>(`${row(name)}.innerText`), /Not here now/)
      assert.doesNotMatch(await page.run<string>(`${row('Kitchen speaker')}.innerText`), /Not here now/)
    }))
  }
})

describe('Network, what changed since the last scan', { concurrency: 4 }, () => {
  const before = new Date(Date.now() - 6 * 3600_000).toISOString()
  const id = (network: Network, name: string) => device(network, name).id

  test('after only one scan there’s no card', () => onNetwork(() => {}, async (page) => {
    await page.shows('Garage camera')
    assert.doesNotMatch(await page.text(), /What changed/)
  }))

  test('new, gone quiet and newly recognized, and each one leads to its row', () => onNetwork((network) => {
    const quiet = device(network, 'Kitchen speaker')
    Object.assign(quiet, { here: false, answer: 'mine', ask: false })
    network.changes = { before, new: [id(network, 'Garage camera')], quiet: [quiet.id], quiet_carried: 2, recognized: [] }
  }, async (page, _site, network) => {
    await page.shows('The last scan, compared with the one before it, 6 hours ago.')
    await page.shows('New (1)')
    await page.shows('Gone quiet (1)')
    await page.shows('2 other devices didn’t answer either')
    assert.doesNotMatch(await page.text(), /Newly recognized/)
    await page.run(`document.querySelector('[aria-label="Show Garage camera"]').click()`)
    await page.until('the camera’s row', async () => (await focused(page)) === `device-${id(network, 'Garage camera')}`)
    // This one is in the closed list of what isn't here now.
    await page.run(`document.querySelector('[aria-label="Show Kitchen speaker"]').click()`)
    await page.until('the speaker’s row', async () => (await focused(page)) === `device-${id(network, 'Kitchen speaker')}`)
  }))

  test('nothing changed: says so, and doesn’t call a missing phone nothing', () => onNetwork((network) => {
    network.changes = { before, new: [], quiet: [], quiet_carried: 0, recognized: [] }
  }, async (page, _site, network) => {
    await page.shows('Nothing. The same devices answered.')
    network.changes.quiet_carried = 1
    await page.run(`window.comeBack = true; document.dispatchEvent(new Event('visibilitychange', { bubbles: true }))`)
    await page.shows('1 other device didn’t answer either')
    assert.doesNotMatch(await page.text(), /The same devices answered/)
  }))
})

describe('Network, the map', { concurrency: 4 }, () => {
  const inMap = (page: Page) => page.run<string>(`document.querySelector('[aria-labelledby="network-map"]').innerText`)

  const pressMap = async (page: Page) => {
    await page.shows('Map of your network')
    await page.run(`document.querySelector('#network-map button').click()`)
  }

  test('closed until asked for; then router, extender and devices as nested lists', () => onNetwork((network) => {
    const extender = network.devices.find((item: Network) => !item.is_router && !item.computer && item.hardware && item.name !== 'Garage camera')
    Object.assign(extender, { kind: 'extender', here: true })
    Object.assign(device(network, 'Garage camera'), { through: extender.hardware, here: true })
  }, async (page) => {
    await page.shows('Map of your network')
    assert.doesNotMatch(await inMap(page), /The internet/)
    assert.match(await inMap(page), /Show/)  // the title alone doesn't look like something to press
    await pressMap(page)
    await page.until('a way to close it', async () => /Hide/.test(await inMap(page)))
    await page.shows('The internet')
    assert.match(await inMap(page), /Behind it:[\s\S]*Garage camera[\s\S]*Everything else/)
    assert.equal(await page.run(`[...document.querySelectorAll('[aria-labelledby="network-map"] li li li li li button')].some((item) => item.innerText.startsWith('Garage camera'))`), true)
    // Not only the dashed border: it's said too.
    assert.match(await page.run<string>(`[...document.querySelectorAll('[aria-labelledby="network-map"] button')].find((item) => item.innerText.startsWith('Garage camera')).textContent`), /not recognized yet/)
  }))

  test('a device leads to its row, and it can be by person', () => onNetwork(() => {}, async (page, _site, network) => {
    await pressMap(page)
    await page.run(`[...document.querySelectorAll('[aria-labelledby="network-map"] input')][1].click()`)
    await page.shows('Nobody in particular (')
    await page.run(`[...document.querySelectorAll('[aria-labelledby="network-map"] button')].find((item) => item.innerText.startsWith('Garage camera')).click()`)
    await page.until('the row', async () => (await focused(page)) === `device-${device(network, 'Garage camera').id}`)
  }))
})

describe('Network, the device passport', { concurrency: 4 }, () => {
  const openIt = async (page: Page, name: string) => {
    await page.shows(name)
    await page.run(`document.querySelector(${JSON.stringify(`[aria-label="Details of ${name}"]`)}).click()`)
    await page.run(`document.querySelector(${JSON.stringify(`[aria-label="Device passport of ${name}"]`)}).click()`)
    await page.until('the passport', async () => (await focused(page)) === 'passport-heading')
  }

  test('everything known, what isn’t checked says so, and back to the same row', () => onNetwork(() => {}, async (page, _site, network) => {
    await openIt(page, 'Garage camera')
    const text = await page.text()
    for (const part of ['Next step', 'Find out whether it’s yours', 'What it is', 'Whose it is', 'On your network', 'Checks', 'Not checked.', 'Not compared.', 'It doesn’t promise that this device is safe.']) assert.ok(text.includes(part), part)
    await page.click('Back to Network')
    await page.until('the same row', async () => (await focused(page)) === `device-${device(network, 'Garage camera').id}`)
  }))

  test('its addresses are on the screen, and printed only if you say so', () => onNetwork(() => {}, async (page, _site, network) => {
    await openIt(page, 'Garage camera')
    const address = device(network, 'Garage camera').hardware.toUpperCase()
    const printed = () => page.run<boolean>(`!document.evaluate('//dd[text()="${address}"]', document, null, 9).singleNodeValue.closest('dl').className.includes('print:hidden')`)
    await page.shows(address)
    assert.equal(await printed(), false)
    await page.run(`document.querySelector('main input[type=checkbox]').click()`)
    await page.until('the addresses on paper', printed)
  }))
})

describe('Network, the router’s checklist', { concurrency: 4 }, () => {
  const all = ['admin_password', 'updates', 'wifi_security', 'guest', 'upnp', 'wps', 'file_sharing']

  test('seven things, with progress, and each answer is saved under its own name', () => onNetwork((network) => {
    network.answers = { asked: true, router: 'netgear', admin_password: 'yes', upnp: 'no' }
  }, async (page, site, network) => {
    await page.shows('1 of 7 done')
    assert.deepEqual(await page.run(`[...document.querySelectorAll('[aria-labelledby="network-router"] details[id]')].map((item) => item.id.replace('router-', ''))`), [...all, 'list'])
    network.answers = { ...network.answers, upnp: 'yes' }
    await page.run(`[...document.querySelectorAll('#router-upnp button')].find((item) => item.textContent === 'Yes').click()`)
    await page.shows('2 of 7 done')
    assert.deepEqual(sentTo(site, 'PATCH /network'), [{ answers: { upnp: 'yes' } }])
  }))

  test('Netgear’s own menu names, and general ones for another brand', () => onNetwork((network) => {
    network.answers = { asked: true, router: 'netgear' }
  }, async (page, site, network) => {
    await page.shows('Your router: Netgear')
    const steps = () => page.run<string>(`[...document.querySelectorAll('[aria-labelledby="network-router"] ol')].map((item) => item.textContent).join(' ')`)
    assert.match(await steps(), /Turn UPnP On[\s\S]*Disable Router’s PIN[\s\S]*ReadySHARE/)
    network.answers = { asked: true, router: 'other' }
    await page.run(`window.comeBack = true; document.dispatchEvent(new Event('visibilitychange', { bubbles: true }))`)
    await page.until('general steps', async () => !(await steps()).includes('ReadySHARE'))
    assert.match(await steps(), /Wi-Fi Protected Setup/)
    assert.ok(site.asked.length)
  }))
})

describe('“Set it up safely”', { concurrency: 4 }, () => {
  test('a new device of yours: its guide, and steps it shares with “Protect it” are saved there', () => onNetwork((network) => {
    Object.assign(device(network, 'Garage camera'), { answer: 'mine', ask: false, starting: false, first_seen_at: new Date().toISOString(), steps: ['password'], checklist: ['update', 'password', 'two_step', 'guest'] })
  }, async (page, site) => {
    await page.click('Set up Garage camera safely')
    await page.shows('1 of 5 done. About 5 minutes.')
    const tick = (title: string) => page.run(`[...document.querySelectorAll('dialog label')].find((item) => item.innerText.includes(${JSON.stringify(title)})).querySelector('input').click()`)
    await tick('Update it before you use it')
    await tick('Choose what it sees')
    await page.shows('3 of 5 done')
    // A tick shows at once; what's sent comes a moment later.
    await page.until('the request', async () => sentTo(site, 'PATCH /network/devices/4').length > 0)
    assert.deepEqual(sentTo(site, 'PATCH /network/devices/4'), [{ steps: { update: true } }])
    await page.click('Close', 'dialog')
    await page.until('back at its row', async () => (await focused(page)) === 'device-4')
  }))

  test('not for what was there from the start', () => onNetwork((network) => {
    Object.assign(device(network, 'Garage camera'), { answer: 'mine', ask: false, starting: true, first_seen_at: new Date().toISOString() })
  }, async (page) => {
    await page.shows('Garage camera')
    assert.doesNotMatch(await page.text(), /Did you just buy it/)
  }))

  test('opening it right after closing it keeps it open, and Escape closes it', () => onNetwork(() => {}, async (page) => {
    const open = () => page.run<boolean>(`Boolean(document.querySelector('dialog[open]'))`)
    await page.click('Things you own', 'aside')
    await page.click('Just bought something?')
    await page.shows('What is it?')
    await page.run(`document.querySelector('dialog button[aria-label=Close]').click()
      new Promise((done) => queueMicrotask(done)).then(() => [...document.querySelectorAll('main button')].find((one) => one.innerText.trim() === 'Just bought something?').click())`)
    await new Promise((resolve) => setTimeout(resolve, 400))
    assert.equal(await open(), true)
    // What the browser sends for Escape.
    await page.run(`document.querySelector('dialog').dispatchEvent(new Event('cancel', { cancelable: true }))`)
    await page.until('it closed', async () => !(await open()))
  }))

  test('from Asset Inventory: for what was just added, or anything', () => onNetwork(() => {}, async (page, site) => {
    site.answers['POST /assets'] = { ...site.answers['/assets'].items[0], id: 78 }
    await page.click('Things you own', 'aside')
    await page.click('Just bought something?')
    await page.shows('What is it?')
    assert.doesNotMatch(await page.text(), /of 5 done/)
    await page.click('Close', 'dialog')
    await page.click('Add something')
    await page.run(`{ const box = document.querySelector('form input[placeholder^="e.g."]'); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, 'Lounge TV'); box.dispatchEvent(new Event('input', { bubbles: true })) }`)
    await page.click('Add')
    await page.click('Is it new? Set it up safely')
    await page.shows('Set up Lounge TV safely')
    await page.shows('0 of 5 done')
  }))
})
