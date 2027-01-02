// The command that looks for broken links. Only ever against a pretend website on this computer.
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import type { AddressInfo } from 'node:net'
import { after, before, describe, test } from 'node:test'
import { allLinks, checkAll, judge, linksIn, report } from '../tools/check-links.ts'

const asked: string[] = []
let busy = 0
let most = 0
const server = createServer((request, response) => {
  asked.push(request.url!)
  most = Math.max(most, ++busy)
  setTimeout(() => {
    busy -= 1
    const to: Record<string, string> = { '/guide/moved': '/guide/new', '/guide/gone': '/' }
    if (to[request.url!]) return response.writeHead(301, { location: to[request.url!] }).end()
    response.writeHead(request.url === '/missing' ? 404 : request.url === '/closed' ? 403 : 200).end('a page')
  }, 20)
})
let base = ''
before(async () => {
  await new Promise<void>((ready) => server.listen(0, '127.0.0.1', ready))
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`
})
after(() => server.close())

/** Every link goes to the pretend website, whatever it says. Nothing leaves this computer. */
const pretend = async (url: string, options: RequestInit) => {
  const { origin, pathname } = new URL(url)
  const answer = await fetch(base + pathname, options)
  return { status: answer.status, body: answer.body, url: answer.url.replace(base, origin) }
}

describe('The link check', () => {
  test('it finds links, and leaves out examples and ones made while the app runs', () => {
    assert.deepEqual(linksIn(`'https://a.gov/x' [b](https://b.org/y). https://a.gov/x "https://hub.example.com/" \`https://c.com/\${name}\` https://shop.example/`),
      ['https://a.gov/x', 'https://b.org/y'])
  })

  test('the app’s own: it finds them, and knows where each one is', () => {
    const found = allLinks()
    assert.ok(found.size > 50, `only ${found.size}`)
    assert.ok([...found].some(([url, where]) => url.includes('annualcreditreport') || where.some((place) => place.endsWith('creditFreeze.ts'))))
    assert.ok([...found.keys()].every((url) => !url.includes('$')))
  })

  test('works, moved, gone, and a website that turns programs away', async () => {
    const links = ['good', 'missing', 'closed', 'guide/moved', 'guide/gone'].map((path) => `https://pretend.gov/${path}`)
    const outcomes = await checkAll(links, { ask: pretend, pause: 0 })
    assert.deepEqual(Object.fromEntries(outcomes.map(({ url, kind }) => [url.slice(20), kind])),
      { good: 'works', missing: 'broken', closed: 'by-hand', 'guide/moved': 'moved', 'guide/gone': 'broken' })
    assert.deepEqual(asked.filter((path) => path === '/good'), ['/good'], 'once each')
    const said = report(outcomes, new Map(links.map((link) => [link, ['docs/help/x.md']])))
    assert.match(said, /^1 of 5 links work\./)
    assert.match(said, /BROKEN[\s\S]*missing[\s\S]*in docs\/help\/x\.md/)
  })

  test('never two questions at once to one website', async () => {
    most = 0
    await checkAll(['a', 'b', 'c', 'd'].map((path) => `https://pretend.gov/${path}`), { ask: pretend, pause: 0 })
    assert.equal(most, 1)
    await checkAll(['a', 'b', 'c', 'd'].map((path) => `https://${path}.gov/`), { ask: pretend, pause: 0 })
    assert.ok(most > 1, 'different ones do go together')
  })

  test('no answer isn’t called broken, but a website that doesn’t exist is', async () => {
    const failing = (code: string) => () => Promise.reject(Object.assign(new TypeError('fetch failed'), { cause: { code } }))
    assert.equal((await checkAll(['https://pretend.gov/'], { ask: failing('ECONNRESET') }))[0].kind, 'by-hand')
    assert.equal((await checkAll(['https://pretend.gov/'], { ask: failing('ENOTFOUND') }))[0].kind, 'broken')
  })

  test('with or without www or a last slash is the same page', () => {
    assert.equal(judge('https://a.gov/x', 200, 'https://www.a.gov/x/').kind, 'works')
    assert.equal(judge('https://a.gov', 200, 'https://a.gov/').kind, 'works')
  })
})
