// A small driver for an installed Chrome, over its DevTools protocol, plus the
// server it talks to: the built app (frontend/dist) and recorded API answers.
// Nothing to install: Node has the WebSocket client and the web server.

import { spawn } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { createServer } from 'node:http'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { extname, join, normalize } from 'node:path'

const DIST = join(import.meta.dirname, '../../dist')
const TYPES: Record<string, string> = {
  '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml',
}

// ----------------------------------------- the site

/** `detail`: refused, for this reason. */
export type Failure = 'error' | 'dropped' | 'silent' | { status: number; detail: string }

/** The built app, with made-up data recorded from a throwaway site (answers.json). */
export async function startSite() {
  const answers = JSON.parse(readFileSync(join(import.meta.dirname, 'answers.json'), 'utf8'))
  /** API paths that fail for now, and how. */
  const failing = new Map<string, Failure>()
  /** What the server says no to, by method and path, and its reason: "POST /auth/login". */
  const refusing = new Map<string, { status: number; detail: string }>()
  /** Every API path asked for, in order. */
  const asked: string[] = []
  const sent: { to: string; body: Record<string, unknown> }[] = []

  /** The site's own files, by the start of their name: 'missing', or to wait for before they're sent. */
  const files = new Map<string, 'missing' | Promise<unknown>>()
  /** Every file sent, and its size. */
  const served = new Map<string, number>()

  const server = createServer(async (request, response) => {
    const { pathname, searchParams } = new URL(request.url ?? '/', 'http://site')
    if (pathname.startsWith('/api/')) {
      const path = pathname.slice(4)
      asked.push(path)
      let body = ''
      request.on('data', (chunk) => { body += chunk })
      request.on('end', () => { if (body) sent.push({ to: `${request.method} ${path}`, body: JSON.parse(body) }) })
      const failure = failing.get(path)
      if (failure === 'silent') return
      if (typeof failure === 'object') return void response.writeHead(failure.status, { 'content-type': 'application/json' }).end(JSON.stringify(failure))
      if (failure === 'dropped') return void request.socket.destroy()
      if (failure === 'error') return void response.writeHead(500, { 'content-type': 'text/plain' }).end('Internal Server Error')
      // An answer to anything but a GET is recorded with its method: "POST /devices/pairing-codes".
      const key = request.method === 'GET' ? path : `${request.method} ${path}`
      const refusal = refusing.get(`${request.method} ${path}`)
      if (refusal) {
        response.writeHead(refusal.status, { 'content-type': 'application/json' })
        return void response.end(JSON.stringify({ detail: refusal.detail }))
      }
      const known = key in answers
      // A function can answer by what was asked for, such as a page of a list.
      const answer = typeof answers[key] === 'function' ? answers[key](searchParams) : answers[key]
      response.writeHead(known ? 200 : 404, { 'content-type': 'application/json' })
      return void response.end(JSON.stringify(known ? answer : { detail: 'Not recorded' }))
    }
    const name = pathname.split('/').pop() ?? ''
    const trouble = [...files].find(([start]) => name.startsWith(start))?.[1]
    if (trouble === 'missing') return void response.writeHead(404).end()
    await trouble
    const file = normalize(join(DIST, ['/', '/privacy', '/hacked', '/help', '/check', '/trust', '/demo'].includes(pathname) ? 'index.html' : pathname))
    if (!file.startsWith(DIST) || !existsSync(file)) return void response.writeHead(404).end()
    response.writeHead(200, { 'content-type': TYPES[extname(file)] ?? 'application/octet-stream' })
    const content = readFileSync(file)
    served.set(name, content.length)
    response.end(content)
  })
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))

  return {
    url: `http://127.0.0.1:${(server.address() as AddressInfo).port}/`,
    answers,
    failing,
    refusing,
    asked,
    files,
    served,
    /** What the page saved: to where, and what. */
    sent,
    stop() {
      server.closeAllConnections()
      server.close()
    },
  }
}

// ----------------------------------------- the browser

function chromePath() {
  const places = [
    process.env.CHROME_PATH,
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome',
    '/usr/bin/google-chrome-stable',
    '/usr/bin/chromium',
  ]
  const found = places.find((place) => place && existsSync(place))
  if (!found) throw new Error('These tests need Google Chrome. Install it, or set CHROME_PATH to where it is.')
  return found
}

type Reply = { id?: number; result?: Record<string, unknown>; error?: { message: string } }

// With many starting at once, Chrome on a Mac now and then never gets going, and would be waited for forever.
// Nothing has been tested by then, so another one is started. A test's own waiting isn't touched by this.
const START_WITHIN_MS = 30_000

/** Start Chrome, and wait until it can be talked to. */
async function launch() {
  const profile = mkdtempSync(join(tmpdir(), 'security-hub-pages-'))
  const chrome = spawn(chromePath(), [
    '--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--window-size=1400,1000',
    '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-background-networking',
    // GitHub's Linux machines don't allow Chrome's own sandbox. Only our own page is opened.
    ...(process.env.CI ? ['--no-sandbox'] : []),
    'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe'] })

  let output = ''
  const address = await new Promise<string | null>((resolve, reject) => {
    const tooLong = setTimeout(() => resolve(null), START_WITHIN_MS)
    chrome.stderr.on('data', (chunk) => {
      output += chunk
      const match = /DevTools listening on (ws:\S+)/.exec(output)
      if (match) {
        clearTimeout(tooLong)
        resolve(match[1])
      }
    })
    chrome.on('error', reject)
    chrome.on('exit', () => reject(new Error(`Chrome closed before it was ready:\n${output}`)))
  })
  if (address) return { chrome, profile, address }
  chrome.removeAllListeners('exit')
  const gone = new Promise((resolve) => chrome.once('exit', resolve))
  chrome.kill('SIGKILL')
  await gone
  rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 })
  return null
}

/** A Chrome of its own: hidden, with an empty profile, closed again by stop(). */
export async function startBrowser() {
  const started = await launch() ?? await launch()
  if (!started) throw new Error(`Chrome didn’t start within ${START_WITHIN_MS / 1000} seconds, twice.`)
  const { chrome, profile, address } = started

  const socket = new WebSocket(address)
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve)
    socket.addEventListener('error', reject)
  })
  const waiting = new Map<number, (reply: Reply) => void>()
  /** Every request of the pages that are watched, to anywhere: by session. */
  const watched = new Map<string, string[]>()
  socket.addEventListener('message', (event) => {
    const reply = JSON.parse(String(event.data)) as Reply
    if (reply.id !== undefined) waiting.get(reply.id)?.(reply)
    const { method, params, sessionId } = reply as { method?: string; params?: { request?: { method: string; url: string }; url?: string }; sessionId?: string }
    if (method === 'Network.requestWillBeSent') watched.get(sessionId!)?.push(`${params!.request!.method} ${params!.request!.url}`)
    if (method === 'Network.webSocketCreated' || method === 'Network.webTransportCreated') watched.get(sessionId!)?.push(`${method} ${params!.url}`)
  })
  let lastId = 0
  function send(method: string, params: object = {}, sessionId?: string) {
    const id = ++lastId
    return new Promise<Record<string, unknown>>((resolve, reject) => {
      waiting.set(id, (reply) => {
        waiting.delete(id)
        if (reply.error) reject(new Error(`${method}: ${reply.error.message}`))
        else resolve(reply.result ?? {})
      })
      socket.send(JSON.stringify({ id, method, params, sessionId }))
    })
  }

  async function newPage({ folded = false } = {}) {
    const { targetId } = await send('Target.createTarget', { url: 'about:blank' })
    const { sessionId } = await send('Target.attachToTarget', { targetId, flatten: true })
    const session = sessionId as string
    await send('Page.enable', {}, session)
    // Each page counts as the one in front, as for a person looking at it. Otherwise the next
    // page to open takes the focus away, and Chrome slows this one down as a hidden tab.
    await send('Emulation.setFocusEmulationEnabled', { enabled: true }, session)
    // The Overview starts folded, with one next step. Tests see all of it, as someone who chose "Show everything"
    // does, unless they're about that fold (nextStep.test.ts).
    if (!folded) {
      await send('Page.addScriptToEvaluateOnNewDocument', { source: `try { localStorage.setItem('securityHub.overview.open', 'yes') } catch {}` }, session)
    }
    // Remember every text the page ever showed, so a wrong value that only flashes by is caught.
    await send('Page.addScriptToEvaluateOnNewDocument', {
      source: `window.seen = new Set()
        new MutationObserver(() => window.seen.add(document.body?.innerText ?? ''))
          .observe(document, { childList: true, subtree: true, characterData: true })`,
    }, session)

    async function run<T>(expression: string): Promise<T> {
      const reply = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true }, session) as {
        result: { value: T }
        exceptionDetails?: { exception?: { description?: string }; text: string }
      }
      if (reply.exceptionDetails) throw new Error(reply.exceptionDetails.exception?.description ?? reply.exceptionDetails.text)
      return reply.result.value
    }

    const text = () => run<string>("document.body?.innerText ?? ''")

    async function until(what: string, check: () => Promise<boolean>, seconds = 10) {
      const end = Date.now() + seconds * 1000
      while (!(await check())) {
        if (Date.now() > end) throw new Error(`Waited ${seconds} s for ${what}. The page says:\n${await text()}`)
        await new Promise((resolve) => setTimeout(resolve, 25))
      }
    }

    return {
      text,
      run,
      until,
      open: (url: string) => send('Page.navigate', { url }, session),
      /** Write down every request this page makes from now on, to any address, as Chrome's own network panel does. */
      async watch() {
        const requests: string[] = []
        watched.set(session, requests)
        await send('Network.enable', {}, session)
        return requests
      },
      /** No animations, as for someone who asked their computer for less motion. */
      still: () => send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }] }, session),
      /** Set to dark or light, like a computer or phone is. Nothing moves, so nothing is half faded when it's looked at. */
      scheme: (value: 'dark' | 'light') => send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }, { name: 'prefers-color-scheme', value }] }, session),
      /** Print it, as the browser would on Letter paper, and count the sheets. */
      async sheets() {
        const { data } = await send('Page.printToPDF', { printBackground: true }, session) as { data: string }
        return Buffer.from(data, 'base64').toString('latin1').match(/\/Type\s*\/Page\b/g)?.length ?? 0
      },
      /** A computer's window. */
      window: (width: number, height: number) => send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false }, session),
      /** A phone's screen, this many pixels wide. */
      phone: (width: number) => send('Emulation.setDeviceMetricsOverride', { width, height: 844, deviceScaleFactor: 1, mobile: true }, session),
      /** Say that it's another browser, before opening a page. */
      agent: (userAgent: string) => send('Emulation.setUserAgentOverride', { userAgent }, session),
      /** Every text shown since the page opened. */
      seen: () => run<string[]>('[...window.seen]'),
      shows: (wanted: string, seconds?: number) => until(`“${wanted}”`, async () => (await text()).includes(wanted), seconds),
      /** Click the button with this text or label, once it's there. `first` runs in the same instant. */
      async click(name: string, within = 'body', first = '') {
        const button = `[...document.querySelectorAll(${JSON.stringify(within + ' button')})].find((b) =>
          !b.disabled && (b.innerText.trim() === ${JSON.stringify(name)} || b.getAttribute('aria-label') === ${JSON.stringify(name)}
            || b.title === ${JSON.stringify(name)}))`
        await until(`a “${name}” button`, () => run<boolean>(`Boolean(${button})`))
        await run(`${first}; ${button}.click()`)
      },
      /** Press a key as a person would: "Tab", "Escape", "Enter". */
      async key(key: string, shift = false) {
        const codes: Record<string, number> = { Tab: 9, Enter: 13, Escape: 27 }
        const one = { key, code: key, windowsVirtualKeyCode: codes[key], modifiers: shift ? 8 : 0, ...(key === 'Enter' && { text: '\r' }) }
        await send('Input.dispatchKeyEvent', { ...one, type: 'keyDown' }, session)
        await send('Input.dispatchKeyEvent', { ...one, type: 'keyUp' }, session)
      },
      /** Press a key as a person would: Tab, Enter or Space. */
      async press(key: 'Tab' | 'Enter' | 'Space') {
        const [name, code, text] = { Tab: ['Tab', 9, ''], Enter: ['Enter', 13, '\r'], Space: [' ', 32, ' '] }[key] as [string, number, string]
        await send('Emulation.setFocusEmulationEnabled', { enabled: true }, session)
        const event = { key: name, code: key, windowsVirtualKeyCode: code }
        await send('Input.dispatchKeyEvent', { type: text ? 'keyDown' : 'rawKeyDown', ...event, ...(text ? { text } : {}) }, session)
        await send('Input.dispatchKeyEvent', { type: 'keyUp', ...event }, session)
      },
      /** Put the browser in another time zone, such as Etc/GMT+12. */
      zone: (timezoneId: string) => send('Emulation.setTimezoneOverride', { timezoneId }, session),
      close: () => send('Target.closeTarget', { targetId }),
    }
  }

  return {
    newPage,
    async stop() {
      const gone = new Promise((resolve) => chrome.once('exit', resolve))
      chrome.kill()
      await gone
      rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 })
    },
  }
}

export type Page = Awaited<ReturnType<Awaited<ReturnType<typeof startBrowser>>['newPage']>>
export type Site = Awaited<ReturnType<typeof startSite>>
