import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { ArrowLeft, LifeBuoy } from 'lucide-react'

import { BAD_DAY_PATH } from '../services/api'
import SiteLinks from './SiteLinks'
import { blocks, HELP_GROUPS, pieces, titleOf, type Block } from '../utils/help'

/*
 * The help pages, for anyone, signed in or not. The words are in docs/help/*.md,
 * and come with the app: nothing is fetched, and nobody is told what you read.
 */

const files = import.meta.glob<string>('../../../docs/help/*.md', { query: '?raw', import: 'default', eager: true })
const PAGES: Record<string, string> = Object.fromEntries(
  Object.entries(files).map(([path, text]) => [path.slice(path.lastIndexOf('/') + 1, -'.md'.length), text]),
)

const asked = () => {
  const slug = window.location.hash.slice(1)
  return Object.hasOwn(PAGES, slug) ? slug : 'start'
}

function Words({ text }: { text: string }) {
  return pieces(text).map((piece, index) => index % 2 ? <strong key={index} className="font-semibold text-ink">{piece}</strong> : piece)
}

function Part({ block }: { block: Block }) {
  if ('text' in block) {
    if (block.kind === 'h1') return null // the page's own heading, below
    return block.kind === 'h2' ? <h2 className="pt-4 text-lg font-semibold text-ink">{block.text}</h2> : <p><Words text={block.text} /></p>
  }
  const List = block.kind
  return (
    <List className={`${block.kind === 'ol' ? 'list-decimal' : 'list-disc'} space-y-2 pl-6 marker:text-quiet`}>
      {block.items.map((item, index) => <li key={index}><Words text={item} /></li>)}
    </List>
  )
}

export default function HelpPage() {
  const [slug, setSlug] = useState(asked)
  const heading = useRef<HTMLHeadingElement>(null)
  const first = useRef(true)
  const title = titleOf(PAGES[slug])

  useEffect(() => {
    const changed = () => setSlug(asked())
    window.addEventListener('hashchange', changed)
    return () => window.removeEventListener('hashchange', changed)
  }, [])
  useEffect(() => {
    document.title = `${title} · Help · Security Hub`
  }, [title])
  useLayoutEffect(() => {
    // Coming from the list, which is below the words on a phone: to the new page's heading.
    if (!first.current) {
      window.scrollTo({ top: 0, behavior: 'instant' })
      heading.current?.focus({ preventScroll: true })
    }
    first.current = false
  }, [slug])

  return (
    <div className="min-h-screen bg-page px-4 py-10 text-ink">
      <div className="mx-auto max-w-5xl">
        <a href="/" className="inline-flex min-h-11 items-center gap-2 text-sm text-link underline-offset-2 hover:underline print:hidden">
          <ArrowLeft size={16} aria-hidden="true" /> Back to Security Hub
        </a>
        <div className="mt-6 gap-12 lg:grid lg:grid-cols-[1fr_16rem]">
          <main className="min-w-0 max-w-2xl">
            <h1 ref={heading} tabIndex={-1} className="text-2xl font-semibold tracking-tight text-ink">{title}</h1>
            <div className="mt-4 space-y-4 leading-7 text-body">
              {blocks(PAGES[slug]).map((block, index) => <Part key={`${slug}-${index}`} block={block} />)}
            </div>
            <p className="mt-10 border-t border-line pt-6 text-sm print:hidden">
              <a href={BAD_DAY_PATH} className="inline-flex min-h-11 items-center gap-2 text-link underline-offset-2 hover:underline">
                <LifeBuoy size={16} aria-hidden="true" /> Something wrong right now? I think I got hacked
              </a>
            </p>
            <p className="mt-4 text-sm print:hidden"><SiteLinks /></p>
          </main>
          <nav aria-label="Help pages" className="mt-8 border-t border-line pt-6 lg:mt-0 lg:border-l lg:border-t-0 lg:pl-6 lg:pt-0 print:hidden">
            <p className="text-sm font-semibold text-ink">All help pages</p>
            {HELP_GROUPS.map((group) => (
              <div key={group.title} className="mt-4">
                <p id={`help-${group.pages[0]}`} className="text-xs font-semibold text-quiet">{group.title}</p>
                <ul aria-labelledby={`help-${group.pages[0]}`}>
                  {group.pages.map((page) => (
                    <li key={page}>
                      <a href={`#${page}`} aria-current={page === slug ? 'page' : undefined}
                        className={`flex min-h-11 items-center text-sm underline-offset-2 hover:underline lg:pointer-fine:min-h-9 ${page === slug ? 'font-semibold text-ink' : 'text-link'}`}>
                        {titleOf(PAGES[page])}
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
        </div>
      </div>
    </div>
  )
}
