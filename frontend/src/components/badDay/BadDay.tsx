import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, Check, ExternalLink } from 'lucide-react'

import {
  ACCOUNTS,
  BAD_DAY_CHECKED,
  CAN_SIGN_IN,
  HAPPENED,
  accountChoices,
  asksCanSignIn,
  linksFor,
  linksMayBeOld,
  stepsFor,
  type Account,
  type Answers,
  type CanSignIn,
  type Happened,
} from '../../data/badDay'
import { usAdvice } from '../../utils/country'
import { useWorkspace } from '../../workspace'

type Screen = 'start' | 'happened' | 'accounts' | 'can-sign-in' | 'steps' | 'end'
export type Mark = 'done' | 'skipped'

export interface Progress {
  answers: Answers
  inUS: boolean
  marks: Record<string, Mark>
  finished: boolean
}

const CHECKED_ON = new Date(BAD_DAY_CHECKED).toLocaleDateString('en-US', { dateStyle: 'long', timeZone: 'UTC' })

const NOTHING: Answers = { happened: [], accounts: [] }

const BIG_BUTTON =
  'min-h-12 w-full rounded-xl bg-accent px-5 py-3 text-base font-semibold text-on-accent hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-60 sm:w-auto'
const QUIET_BUTTON =
  'min-h-12 rounded-xl border border-line-strong px-5 py-3 text-base font-medium text-ink hover:bg-raised'

/** One screen: a heading that gets the focus, so a screen reader says where you are. */
function Page({ title, children }: { title: string; children: ReactNode }) {
  const heading = useRef<HTMLHeadingElement>(null)
  useLayoutEffect(() => {
    heading.current?.focus()
    window.scrollTo(0, 0)
  }, [title])
  return (
    <>
      <h1 ref={heading} tabIndex={-1} className="text-2xl font-semibold tracking-tight text-ink outline-none sm:text-3xl">
        {title}
      </h1>
      <div className="mt-4 space-y-5 text-base leading-7 text-ink">{children}</div>
    </>
  )
}

function Choice({ label, hint, chosen, onClick }: { label: string; hint?: string; chosen: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-pressed={chosen}
      onClick={onClick}
      className={`flex min-h-14 w-full items-center gap-3 rounded-xl border px-4 py-3 text-left text-base font-medium ${
        chosen ? 'border-accent-line bg-accent-soft text-ink' : 'border-line-strong bg-card text-ink hover:bg-raised'
      }`}
    >
      <span
        aria-hidden="true"
        className={`flex h-6 w-6 shrink-0 items-center justify-center rounded border ${chosen ? 'border-accent-line bg-accent text-on-accent' : 'border-line-strong'}`}
      >
        {chosen && <Check size={18} strokeWidth={3} />}
      </span>
      {hint ? <span className="min-w-0 wrap-anywhere">{label} <span className="block text-sm font-normal text-body">{hint}</span></span> : label}
    </button>
  )
}

function toggled<T>(list: T[], item: T) {
  return list.includes(item) ? list.filter((other) => other !== item) : [...list, item]
}

interface Props {
  /** Signed in: what can be done right here for a step, and what to show under Start. */
  here?: {
    action: (stepId: string) => ReactNode
    /** What they have of this kind, from Online accounts. */
    onList?: (account: Account) => string | undefined
    start: ReactNode
    /** Above Start: who will know. */
    beforeStart: ReactNode
    canStart: boolean
    /** Already filled in, such as after an alert. */
    startWith?: Answers
    /** Where they were: it opens at the first step that isn't marked. */
    saved?: Progress
    onProgress: (progress: Progress) => void
  }
}

function firstLeft(progress: Progress) {
  const left = stepsFor(progress.answers, true).findIndex((step) => !progress.marks[step.id])
  return Math.max(left, 0)
}

/** "I think I got hacked": up to three questions, then one step at a time. */
export default function BadDay({ here }: Props) {
  const saved = here?.saved
  const [screen, setScreen] = useState<Screen>(!saved ? 'start' : saved.finished ? 'end' : 'steps')
  const [answers, setAnswers] = useState<Answers>(saved?.answers ?? here?.startWith ?? NOTHING)
  const [marks, setMarks] = useState<Record<string, Mark>>(saved?.marks ?? {})
  const [at, setAt] = useState(() => (saved ? firstLeft(saved) : 0))
  const { country } = useWorkspace()
  const [inUS, setInUS] = useState(saved?.inUS ?? usAdvice(country))

  const steps = stepsFor(answers, Boolean(here))
  const step = steps[at]

  function progress(changed: Partial<Progress>) {
    here?.onProgress({ answers, inUS, marks, finished: false, ...changed })
  }

  function showSteps(final = answers) {
    setAnswers(final)
    setAt(0)
    setScreen('steps')
    progress({ answers: final })
  }

  function afterHappened() {
    const choices = accountChoices(answers.happened)
    const accounts = answers.accounts.filter((account) => choices.includes(account))
    const next = { ...answers, accounts, canSignIn: undefined }
    setAnswers(next)
    if (choices.length) setScreen('accounts')
    else showSteps(next)
  }

  function mark(as: Mark) {
    const next = { ...marks, [step.id]: as }
    const last = at + 1 === steps.length
    setMarks(next)
    if (last) setScreen('end')
    else setAt(at + 1)
    progress({ marks: next, finished: last })
  }

  function choose(what: Happened) {
    // "I'm not sure" and the others can't both be true.
    const happened = what === 'unsure' ? toggled(answers.happened.filter((h) => h === 'unsure'), what)
      : toggled(answers.happened.filter((h) => h !== 'unsure'), what)
    setAnswers({ ...answers, happened })
  }

  const back = (onClick: () => void) => (
    <button type="button" onClick={onClick} className={QUIET_BUTTON}>
      Back
    </button>
  )

  switch (screen) {
    case 'start':
      return (
        <Page title="You’re not in trouble. Let’s go step by step.">
          <p>This takes about 10 minutes. We’ll start with what matters most.</p>
          <p>
            <strong className="text-ink">Are you on a phone or computer you trust?</strong> If the problem is on this one, use
            another if you can.
          </p>
          <p>In danger right now? Call your local emergency number first.</p>
          {here?.beforeStart}
          <button type="button" disabled={here && !here.canStart} onClick={() => setScreen('happened')} className={BIG_BUTTON}>
            Start
          </button>
          {here?.start}
        </Page>
      )

    case 'happened':
      return (
        <Page title="What happened?">
          <p>Choose everything that fits.</p>
          <div className="space-y-3">
            {(Object.keys(HAPPENED) as Happened[]).map((what) => (
              <Choice key={what} label={HAPPENED[what]} chosen={answers.happened.includes(what)} onClick={() => choose(what)} />
            ))}
          </div>
          <div className="flex flex-wrap gap-3">
            <button type="button" disabled={!answers.happened.length} onClick={afterHappened} className={BIG_BUTTON}>
              Continue
            </button>
            {back(() => setScreen('start'))}
          </div>
        </Page>
      )

    case 'accounts':
      return (
        <Page title="Which account?">
          <p>Choose everything that fits.</p>
          <div className="space-y-3">
            {accountChoices(answers.happened).map((account: Account) => (
              <Choice
                key={account}
                label={ACCOUNTS[account]}
                hint={here?.onList?.(account)}
                chosen={answers.accounts.includes(account)}
                onClick={() => setAnswers({ ...answers, accounts: toggled(answers.accounts, account) })}
              />
            ))}
          </div>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              disabled={!answers.accounts.length}
              onClick={() => (asksCanSignIn(answers.accounts) ? setScreen('can-sign-in') : showSteps())}
              className={BIG_BUTTON}
            >
              Continue
            </button>
            {back(() => setScreen('happened'))}
          </div>
        </Page>
      )

    case 'can-sign-in':
      return (
        <Page title="Can you still sign in to it?">
          <div className="space-y-3">
            {(Object.keys(CAN_SIGN_IN) as CanSignIn[]).map((answer) => (
              <button
                key={answer}
                type="button"
                onClick={() => showSteps({ ...answers, canSignIn: answer })}
                className={`${QUIET_BUTTON} block w-full bg-card text-left`}
              >
                {CAN_SIGN_IN[answer]}
              </button>
            ))}
          </div>
          {back(() => setScreen('accounts'))}
        </Page>
      )

    case 'steps': {
      const links = linksFor(step, inUS)
      return (
        <Page title={step.title}>
          <p className="text-sm font-medium text-link">
            Step {at + 1} of {steps.length}
            {marks[step.id] && ` · ${marks[step.id] === 'done' ? 'Done' : 'Skipped'}`}
          </p>
          {step.how.map((line) => (
            <p key={line}>{line}</p>
          ))}
          {here?.action(step.id)}
          {links.length > 0 && (
            <ul className="space-y-3">
              {links.map((link) => (
                <li key={link.url}>
                  <a
                    href={link.url}
                    target="_blank"
                    rel="noreferrer"
                    className="flex min-h-14 items-center justify-between gap-3 rounded-xl border border-accent-line bg-accent-soft px-4 py-3 font-medium text-link hover:bg-accent-soft"
                  >
                    <span>
                      {link.label}
                      <span className="block text-sm font-normal text-body">Opens {new URL(link.url).hostname}</span>
                    </span>
                    <ExternalLink size={18} aria-hidden="true" className="shrink-0" />
                  </a>
                </li>
              ))}
            </ul>
          )}
          <div className="flex flex-wrap gap-3 pt-2">
            <button type="button" onClick={() => mark('done')} className={BIG_BUTTON}>
              Done
            </button>
            <button type="button" onClick={() => mark('skipped')} className={QUIET_BUTTON}>
              Skip for now
            </button>
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
            {at > 0 && (
              <button type="button" onClick={() => setAt(at - 1)} className="inline-flex min-h-11 items-center gap-2 text-link hover:underline">
                <ArrowLeft size={16} aria-hidden="true" />
                Previous step
              </button>
            )}
            <button type="button" onClick={() => setScreen('happened')} className="min-h-11 text-link hover:underline">
              Change my answers
            </button>
          </div>
          <div className="border-t border-line pt-4 text-sm leading-6 text-body">
            <label className="flex min-h-11 items-center gap-3">
              <input type="checkbox" checked={inUS} onChange={(event) => {
                  setInUS(event.target.checked)
                  progress({ inUS: event.target.checked })
                }} className="h-5 w-5" />
              I’m in the United States (shows US government pages)
            </label>
            <p>
              Links last checked on {CHECKED_ON}.
              {linksMayBeOld() && ' That’s a while ago, so some may have moved.'}
            </p>
          </div>
        </Page>
      )
    }

    case 'end': {
      const left = steps.filter((each) => marks[each.id] !== 'done')
      return (
        <Page title="That’s the end of the list">
          <p>
            You did {steps.length - left.length} of {steps.length} steps.
          </p>
          {left.length > 0 && (
            <div>
              <p>Still to do:</p>
              <ul className="mt-2 space-y-2">
                {left.map((each) => (
                  <li key={each.id}>
                    <button
                      type="button"
                      onClick={() => {
                        setAt(steps.indexOf(each))
                        setScreen('steps')
                      }}
                      className="min-h-11 text-left text-link underline underline-offset-4"
                    >
                      {each.title}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <p>
            <strong className="text-ink">What this can’t tell you:</strong> whether the problem is over. Security Hub can’t see
            your email, bank or other accounts.
          </p>
          <p>For the next few weeks, watch for payments, sign-in alerts and password emails that you don’t recognize.</p>
          <button type="button" onClick={() => setScreen('happened')} className={QUIET_BUTTON}>
            Something else happened
          </button>
        </Page>
      )
    }
  }
}
