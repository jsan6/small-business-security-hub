import { useId, useLayoutEffect, useRef, useState } from 'react'
import { ArrowLeft } from 'lucide-react'

import { LONGEST, checkMessage, type Link, type Result } from '../../data/messageCheck'
import { WHAT_TO_DO } from '../../data/scamCheck'

const quiet = 'inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-600 px-5 py-2.5 text-slate-100 hover:bg-slate-800'

/** Only words: a link in here can never be pressed. */
function OneLink({ link }: { link: Link }) {
  return (
    <li className="rounded-xl border border-slate-700 p-4">
      <p className="break-all font-mono text-sm text-slate-300">{link.written.slice(0, 300)}</p>
      <p className="mt-2">Opens the website <strong className="break-all text-white">{link.owner}</strong>{link.known ? `, which belongs to ${link.known}. Still, type it yourself instead of tapping.` : '.'}</p>
      {link.why.length > 0 && <ul className="mt-2 list-disc space-y-1 pl-5">{link.why.map((why) => <li key={why}>{why}</li>)}</ul>}
    </li>
  )
}

function Answer({ result }: { result: Result }) {
  return (
    <>
      <p>
        {result.level === 'scam' ? 'Don’t do what it asks. If it turns out to be real, waiting costs you little.'
          : result.level === 'careful' ? 'Some real messages look like this too. Check another way before you do anything.'
          : 'We found none of the signs we know. Some scams have none, so check another way before you do anything important.'}
      </p>
      {result.why.length > 0 && (
        <section>
          <h2 className="font-semibold text-white">Why</h2>
          <ul className="mt-2 list-disc space-y-2 pl-5">{result.why.map((why) => <li key={why}>{why}</li>)}</ul>
        </section>
      )}
      {result.links.length > 0 && (
        <section>
          <h2 className="font-semibold text-white">{result.links.length === 1 ? 'The link in it' : 'The links in it'}</h2>
          <p className="mt-1 text-slate-400">We only read the address. We didn’t open it or look it up.</p>
          <ul className="mt-2 space-y-3">{result.links.map((link) => <OneLink key={link.written} link={link} />)}</ul>
        </section>
      )}
      {result.code && (
        <p className="rounded-xl border border-slate-700 p-4">There’s a code in it. Were you just signing in yourself? Then type it there, and give it to nobody. If you weren’t, someone may have your password: change it.</p>
      )}
    </>
  )
}

/** Paste a message or a link, and see what looks wrong with it. It never leaves this browser. */
export default function MessageCheck({ onBack, onSteps }: { onBack: () => void; onSteps: () => void }) {
  const [text, setText] = useState('')
  const [result, setResult] = useState<Result | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const box = useId()
  useLayoutEffect(() => heading.current?.focus(), [result])

  return (
    <div className="space-y-6 text-base leading-7 text-slate-200">
      <h1 ref={heading} tabIndex={-1} className="text-2xl font-semibold text-white outline-none">{result ? result.title : 'Paste the message or link'}</h1>
      {result ? (
        <>
          <Answer result={result} />
          <section>
            <h2 className="font-semibold text-white">What to do</h2>
            <ol className="mt-2 list-decimal space-y-2 pl-5">{WHAT_TO_DO.map((line) => <li key={line}>{line}</li>)}</ol>
          </section>
          <div className="rounded-xl border border-amber-300/40 bg-amber-400/10 p-4 text-amber-100">
            <p>Already clicked, paid, or shared a password or code?</p>
            <button type="button" onClick={onSteps} className="mt-2 min-h-11 font-semibold underline underline-offset-2">Go to the steps for that</button>
          </div>
          <button type="button" onClick={() => { setText(''); setResult(null) }} className={quiet}>Check another one</button>
        </>
      ) : (
        <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); if (text.trim()) setResult(checkMessage(text)) }}>
          <p>Press and hold the message and choose Copy. Don’t tap the link in it. It’s checked here, in your browser: nothing is saved or sent, and no link is opened.</p>
          <div>
            <label htmlFor={box} className="block font-medium text-white">The message or link</label>
            {/* No spell check: some browsers send what you type to a server for it. */}
            <textarea id={box} rows={7} maxLength={LONGEST} value={text} onChange={(event) => setText(event.target.value)}
              spellCheck={false} autoComplete="off" autoCorrect="off" autoCapitalize="off"
              className="mt-2 block w-full rounded-lg border border-slate-600 bg-slate-950 p-3 text-base text-slate-100" />
            <p className="mt-2 text-slate-400">An email? Paste the “From” line too.</p>
          </div>
          <div className="flex flex-wrap gap-3">
            <button type="submit" disabled={!text.trim()} className="min-h-11 rounded-lg bg-blue-600 px-5 py-2.5 font-semibold text-white hover:bg-blue-700 disabled:opacity-60">Check it</button>
            <button type="button" onClick={onBack} className={quiet}><ArrowLeft size={16} aria-hidden="true" /> Back</button>
          </div>
        </form>
      )}
    </div>
  )
}
