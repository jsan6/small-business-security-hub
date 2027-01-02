import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, Check, CircleHelp, Minus, Share2, Shield, X } from 'lucide-react'

import { CHECK, forChecklist, inGoodShape, topFixes, type Carried, type Replies, type Reply } from '../data/freeCheck'
import type { WorkspaceProfile } from '../data/controls'
import { CHECK_PATH, HELP_PATH, PRIVACY_PATH } from '../services/api'

const SAID: Record<Reply, { words: string; Icon: typeof Check; className: string }> = {
  yes: { words: 'In good shape', Icon: Check, className: 'text-good' },
  partly: { words: 'Partly', Icon: Minus, className: 'text-warn' },
  no: { words: 'To do', Icon: X, className: 'text-bad' },
  unsure: { words: 'You weren’t sure', Icon: CircleHelp, className: 'text-quiet' },
}

/**
 * The free check, for anyone. It asks the server nothing and stores nothing, here or anywhere:
 * the answers are only in this page's memory, and gone when it's closed. tests/pages/freeCheck.test.ts watches the network.
 */
export default function FreeCheck({ onCreateAccount }: { onCreateAccount: (carried: Carried | null) => void }) {
  const [about, setAbout] = useState<WorkspaceProfile | null>(null)
  const [at, setAt] = useState(0)
  const [replies, setReplies] = useState<Replies>({})
  const [along, setAlong] = useState(false)
  const [shared, setShared] = useState('')
  const heading = useRef<HTMLHeadingElement>(null)
  const screen = about === null ? 'start' : at < CHECK.length ? CHECK[at].key : 'result'
  const first = useRef(true)

  useEffect(() => {
    document.title = 'The 2-minute check · Security Hub'
  }, [])
  useEffect(() => {
    if (first.current) {
      first.current = false
      return
    }
    window.scrollTo({ top: 0, behavior: 'instant' })
    heading.current?.focus({ preventScroll: true })
  }, [screen])

  function again() {
    setAbout(null)
    setAt(0)
    setReplies({})
    setAlong(false)
    setShared('')
  }

  async function share() {
    // Only the page's address. The answers aren't in it, and never were.
    const url = window.location.origin + CHECK_PATH
    try {
      if (navigator.share) await navigator.share({ title: 'The 2-minute security check', url })
      else {
        await navigator.clipboard.writeText(url)
        setShared('The link is copied. Your answers aren’t in it.')
      }
    } catch (problem) {
      // Closing the phone's share window isn't a problem.
      if (!(problem instanceof DOMException && problem.name === 'AbortError')) setShared(`Copy this link: ${url}`)
    }
  }

  const title = (text: string) => <h1 ref={heading} tabIndex={-1} className="text-2xl font-semibold tracking-tight text-ink focus:outline-none">{text}</h1>
  let page: ReactNode

  if (about === null) {
    page = (
      <>
        {title('How well are you protected?')}
        <p className="mt-2 leading-7 text-body">Eight plain questions, about 2 minutes. At the end: what’s in good shape, and the three things to fix first.</p>
        <p className="mt-2 leading-7 text-body">Your answers stay on this device. We don’t send, save or count them.</p>
        <p id="check-about" className="mt-6 font-medium text-ink">Who is it about?</p>
        <div role="group" aria-labelledby="check-about" className="mt-3 grid gap-3 sm:grid-cols-2">
          <button type="button" onClick={() => setAbout('personal')} className="btn btn-main">Me, or my home</button>
          <button type="button" onClick={() => setAbout('business')} className="btn btn-main">My business</button>
        </div>
      </>
    )
  } else if (at < CHECK.length) {
    const question = CHECK[at]
    const options: [Reply, string][] = [['yes', 'Yes'], ...(question.partly ? [['partly', question.partly] as [Reply, string]] : []), ['no', 'No'], ['unsure', 'I’m not sure']]
    page = (
      <>
        <p className="text-sm text-quiet">Question {at + 1} of {CHECK.length}</p>
        <div className="mt-2 h-1.5 rounded-full bg-line" aria-hidden="true"><div className="h-full rounded-full bg-accent" style={{ width: `${((at + 1) / CHECK.length) * 100}%` }} /></div>
        <div className="mt-6">{title(question.ask[about])}</div>
        {question.hint && <p className="mt-2 leading-7 text-body">{question.hint}</p>}
        <div className="mt-6 grid gap-3">
          {options.map(([reply, words]) => (
            <button key={reply} type="button" aria-pressed={replies[question.key] === reply} className={`btn btn-quiet ${replies[question.key] === reply ? 'border-accent-line bg-accent-soft' : ''}`}
              onClick={() => {
                setReplies({ ...replies, [question.key]: reply })
                setAt(at + 1)
              }}>{words}</button>
          ))}
        </div>
        <button type="button" onClick={() => (at ? setAt(at - 1) : setAbout(null))} className="mt-4 inline-flex min-h-11 items-center gap-2 text-sm font-medium text-link hover:underline"><ArrowLeft size={16} aria-hidden="true" /> Back</button>
      </>
    )
  } else {
    const fixes = topFixes(replies)
    const good = inGoodShape(replies)
    const carries = forChecklist({ about, replies }).length
    page = (
      <>
        {title(good === CHECK.length ? 'All eight are in good shape' : good === 1 ? '1 of 8 is in good shape' : `${good} of ${CHECK.length} are in good shape`)}
        <p className="mt-2 leading-7 text-body">This is only what you told us, about eight things. It isn’t a promise, and it’s a good start.</p>
        {fixes.length > 0 && (
          <section aria-labelledby="check-fixes" className="mt-8">
            <h2 id="check-fixes" className="text-lg font-semibold text-ink">{fixes.length === 1 ? 'Do this next' : 'Do these first, in this order'}</h2>
            <ol className="mt-3 space-y-4">
              {fixes.map(({ key, fix, help }, index) => (
                <li key={key} className="card p-5">
                  <h3 className="font-semibold text-ink">{fixes.length > 1 && `${index + 1}. `}{fix.title}</h3>
                  <p className="mt-1 text-sm leading-6 text-body">{fix.why}</p>
                  <ul className="mt-3 list-disc space-y-1 pl-5 text-sm leading-6 text-body">{fix.how.map((line) => <li key={line}>{line}</li>)}</ul>
                  <a href={`${HELP_PATH}#${help}`} target="_blank" rel="noreferrer" className="mt-2 inline-flex min-h-11 items-center text-sm font-medium text-link hover:underline">Read our guide<span className="sr-only">: {fix.title} (opens a new tab)</span></a>
                </li>
              ))}
            </ol>
          </section>
        )}
        <section aria-labelledby="check-all" className="mt-8">
          <h2 id="check-all" className="text-lg font-semibold text-ink">All eight</h2>
          <ul className="mt-3 divide-y divide-line rounded-lg border border-line">
            {CHECK.map(({ key, name }) => {
              const { words, Icon, className } = SAID[replies[key] ?? 'unsure']
              return (
                <li key={key} className="flex flex-wrap items-center justify-between gap-x-4 px-4 py-3 text-sm">
                  <span className="text-ink">{name}</span>
                  <span className={`inline-flex items-center gap-1.5 ${className}`}><Icon size={15} aria-hidden="true" /> {words}</span>
                </li>
              )
            })}
          </ul>
        </section>
        <section aria-labelledby="check-keep" className="mt-8 rounded-xl border border-accent-line bg-card p-5">
          <h2 id="check-keep" className="text-lg font-semibold text-ink">Keep watching this for me</h2>
          <p className="mt-1 text-sm leading-6 text-body">With a free account you get one next step at a time, and a reminder when something changes.</p>
          {carries > 0 && (
            <label className="mt-3 flex min-h-11 cursor-pointer items-start gap-3 text-sm leading-6 text-ink">
              <input type="checkbox" checked={along} onChange={(event) => setAlong(event.target.checked)} className="mt-0.5 h-5 w-5 shrink-0" />
              <span>Put {carries === 1 ? 'the answer that fits' : `the ${carries} answers that fit`} on my new checklist. Without this, they stay here and are forgotten.</span>
            </label>
          )}
          <button type="button" onClick={() => onCreateAccount(along ? { about, replies } : null)} className="btn btn-main mt-3">Create a free account <ArrowRight size={16} aria-hidden="true" /></button>
        </section>
        <div className="mt-6 flex flex-wrap items-center gap-3">
          <button type="button" onClick={() => void share()} className="btn btn-quiet"><Share2 size={16} aria-hidden="true" /> Share this check</button>
          <button type="button" onClick={again} className="btn btn-quiet">Start again</button>
        </div>
        <p role="status" className="mt-3 break-all text-sm text-body">{shared}</p>
      </>
    )
  }

  return (
    <div className="min-h-screen bg-page px-4 py-8 text-ink">
      <div className="mx-auto max-w-xl">
        <a href="/" className="inline-flex min-h-11 items-center gap-2 text-sm text-link underline-offset-2 hover:underline">
          <ArrowLeft size={16} aria-hidden="true" /> Back to sign in
        </a>
        <p className="mt-4 mb-6 flex items-center gap-3 text-sm font-bold tracking-wide text-ink"><Shield size={22} aria-hidden="true" className="text-link" /> THE 2-MINUTE CHECK</p>
        <main>{page}</main>
        <footer className="mt-10 border-t border-line pt-4 text-sm leading-6 text-quiet">
          Nothing you choose here is saved or sent. Close the page, and it’s gone.{' '}
          <a href={PRIVACY_PATH} className="text-link underline-offset-2 hover:underline">Privacy</a>
        </footer>
      </div>
    </div>
  )
}
