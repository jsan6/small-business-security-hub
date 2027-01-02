// Opens every outside link in the app and the help pages once, and says which ones no longer work.
// Run by hand, now and then:  cd frontend && npm run check-links
//
// It asks each address the way a browser would and reads none of the page. One at a time for each
// website, and a pause in between, so it's no more traffic than a person clicking through the guides.
// Some websites turn programs away: those are listed to open by hand, not as broken.
import { readdirSync, readFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = fileURLToPath(new URL('../../', import.meta.url))
const PLACES = ['frontend/src/data', 'frontend/src/components', 'docs/help']
/** The demo's people and examples in a text aren't places to go. */
const MADE_UP = /(^|\.)(example(\.(com|net|org))?|test|invalid|localhost)$/

export type Found = Map<string, string[]>
export type Outcome = { url: string; kind: 'works' | 'moved' | 'broken' | 'by-hand'; why: string }

/** The links in a piece of code or text. Ones put together while the app runs (with ${}) can't be checked. */
export function linksIn(text: string): string[] {
  const found = (text.match(/https:\/\/[^\s'"`<>()[\]{}\\]+(?:\$\{)?/g) ?? [])
    .filter((link) => !/\$(\{)?$/.test(link))
    .map((link) => link.replace(/[.,;:!?*]+$/, ''))
  return [...new Set(found)].filter((link) => URL.canParse(link) && new URL(link).hostname.includes('.') && !MADE_UP.test(new URL(link).hostname))
}

export function allLinks(root = ROOT, places = PLACES): Found {
  const found: Found = new Map()
  for (const place of places) {
    for (const entry of readdirSync(join(root, place), { recursive: true, withFileTypes: true })) {
      if (!entry.isFile() || !/\.(tsx?|json|md)$/.test(entry.name)) continue
      const path = join(entry.parentPath, entry.name)
      for (const link of linksIn(readFileSync(path, 'utf8'))) found.set(link, [...(found.get(link) ?? []), relative(root, path)])
    }
  }
  return found
}

const withoutSlash = (url: URL) => url.pathname.replace(/\/$/, '')

/** What an answer means. A page that sends you to the front page is usually gone. */
export function judge(asked: string, status: number, landed: string): Outcome {
  const say = (kind: Outcome['kind'], why: string): Outcome => ({ url: asked, kind, why })
  if (status === 404 || status === 410) return say('broken', `not there any more (${status})`)
  if ([401, 403, 405, 406, 429].includes(status) || status >= 500) return say('by-hand', `didn’t want to answer a program (${status})`)
  if (status < 200 || status >= 300) return say('by-hand', `answered ${status}`)
  const [from, to] = [new URL(asked), new URL(landed)]
  if (withoutSlash(from) && !withoutSlash(to)) return say('broken', `sends you to the front page: ${landed}`)
  if (from.hostname.replace(/^www\./, '') !== to.hostname.replace(/^www\./, '') || withoutSlash(from) !== withoutSlash(to)) return say('moved', `now at ${landed}`)
  return say('works', '')
}

type Ask = (url: string, options: RequestInit) => Promise<Pick<Response, 'status' | 'url' | 'body'>>

async function one(url: string, ask: Ask): Promise<Outcome> {
  try {
    const answer = await ask(url, { redirect: 'follow', signal: AbortSignal.timeout(20_000), headers: { 'user-agent': 'Mozilla/5.0 (compatible; link check)', accept: 'text/html,*/*' } })
    await answer.body?.cancel()
    return judge(url, answer.status, answer.url || url)
  } catch (problem) {
    const cause = (problem as { cause?: { code?: string } }).cause?.code
    return cause === 'ENOTFOUND' ? { url, kind: 'broken', why: 'no such website' } : { url, kind: 'by-hand', why: `no answer (${cause ?? (problem as Error).name})` }
  }
}

/** Different websites at the same time, but never two questions at once to the same one. */
export async function checkAll(links: Iterable<string>, { ask = fetch as Ask, pause = 1000, atOnce = 6 } = {}): Promise<Outcome[]> {
  const bySite = new Map<string, string[]>()
  for (const link of links) {
    const { hostname } = new URL(link)
    bySite.set(hostname, [...(bySite.get(hostname) ?? []), link])
  }
  const sites = [...bySite.values()]
  const outcomes: Outcome[] = []
  await Promise.all(Array.from({ length: atOnce }, async () => {
    for (let site = sites.pop(); site; site = sites.pop()) {
      for (const [index, link] of site.entries()) {
        if (index) await new Promise((done) => setTimeout(done, pause))
        outcomes.push(await one(link, ask))
      }
    }
  }))
  return outcomes.sort((a, b) => a.url.localeCompare(b.url))
}

export function report(outcomes: Outcome[], found: Found): string {
  const part = (kind: Outcome['kind'], title: string) => {
    const these = outcomes.filter((outcome) => outcome.kind === kind)
    return these.length ? [`\n${title}`, ...these.map(({ url, why }) => `  ${url}\n    ${why}\n    in ${found.get(url)?.join(', ')}`)] : []
  }
  const works = outcomes.filter((outcome) => outcome.kind === 'works').length
  return [`${works} of ${outcomes.length} links work.`,
    ...part('broken', 'BROKEN: fix these'), ...part('moved', 'MOVED: they still work. Is the new page still about the same thing?'),
    ...part('by-hand', 'OPEN THESE BY HAND: the website doesn’t answer programs')].join('\n')
}

if (import.meta.main) {
  const found = allLinks()
  console.log(`Opening ${found.size} links. This takes a minute or two…`)
  const outcomes = await checkAll(found.keys())
  console.log(report(outcomes, found))
  process.exitCode = outcomes.some((outcome) => outcome.kind === 'broken') ? 1 : 0
}
