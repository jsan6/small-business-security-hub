import { useLayoutEffect, useRef, useState } from 'react'
import { ArrowLeft } from 'lucide-react'

import MessageCheck from './MessageCheck'
import { QUESTIONS, REPLIES, WHAT_TO_DO, verdict, type Question, type Replies, type Reply } from '../../data/scamCheck'

/** "Is this a scam?": five questions, or paste the message. Then what to do. Nothing is saved or sent. */
export default function ScamCheck({ onBack }: { onBack: () => void }) {
  const [replies, setReplies] = useState<Replies>({})
  const [done, setDone] = useState(false)
  const [pasting, setPasting] = useState(false)
  const heading = useRef<HTMLHeadingElement>(null)
  // A screen reader starts at the top of each new screen.
  useLayoutEffect(() => heading.current?.focus(), [done, pasting])

  const questions = Object.keys(QUESTIONS) as Question[]
  const result = verdict(replies)
  const quiet = 'btn btn-quiet'

  if (pasting) return <MessageCheck onBack={() => setPasting(false)} onSteps={onBack} />
  return (
    <div className="space-y-6 text-base leading-7 text-ink">
      <h1 ref={heading} tabIndex={-1} className="text-2xl font-semibold text-ink outline-none">
        {done ? result.title : 'Is this a scam?'}
      </h1>
      {done ? (
        <>
          <p>{result.text}</p>
          {result.signs.length > 0 && (
            <section>
              <h2 className="font-semibold text-ink">Warning signs</h2>
              <ul className="mt-2 list-disc space-y-2 pl-5">{result.signs.map((sign) => <li key={sign}>{sign}</li>)}</ul>
            </section>
          )}
          <section>
            <h2 className="font-semibold text-ink">What to do</h2>
            <ol className="mt-2 list-decimal space-y-2 pl-5">{WHAT_TO_DO.map((line) => <li key={line}>{line}</li>)}</ol>
          </section>
          <div className="rounded-xl border border-warn-line bg-warn-soft p-4 text-ink">
            <p>Already clicked, paid, or shared a password or code?</p>
            <button type="button" onClick={onBack} className="mt-2 min-h-11 font-semibold underline underline-offset-2">
              Go to the steps for that
            </button>
          </div>
          <button type="button" onClick={() => { setReplies({}); setDone(false) }} className={quiet}>
            Check another message
          </button>
        </>
      ) : (
        <>
          <p>Think of the message, call or email, and answer five questions. Nothing is saved or sent.</p>
          <button type="button" onClick={() => setPasting(true)} className={quiet}>Paste the message or link instead</button>
          {questions.map((question) => (
            <fieldset key={question} className="rounded-xl border border-line p-4">
              <legend className="px-1 font-medium text-ink">{QUESTIONS[question]}</legend>
              <div className="flex flex-wrap gap-x-6">
                {(Object.keys(REPLIES) as Reply[]).map((reply) => (
                  <label key={reply} className="flex min-h-11 cursor-pointer items-center gap-2">
                    <input type="radio" name={question} checked={replies[question] === reply} className="h-5 w-5"
                      onChange={() => setReplies({ ...replies, [question]: reply })} />
                    {REPLIES[reply]}
                  </label>
                ))}
              </div>
            </fieldset>
          ))}
          <div className="flex flex-wrap gap-3">
            <button type="button" onClick={() => setDone(true)} disabled={questions.some((question) => !replies[question])}
              className="btn btn-main">
              What should I do?
            </button>
            <button type="button" onClick={onBack} className={quiet}>
              <ArrowLeft size={16} aria-hidden="true" />
              Back
            </button>
          </div>
        </>
      )}
    </div>
  )
}
