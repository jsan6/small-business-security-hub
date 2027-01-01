import { useId, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'

import type { NetworkAnswers, YesNo } from '../../services/network'
import { OWNED } from '../../data/networkQuestions'
import { ROUTERS } from '../../data/routers'
import { card, heading, linkButton, primaryButton, secondaryButton, selectClass } from './ui'

const TOTAL = 5

function Choice({ name, options, value, onChange }: {
  name: string
  options: { value: YesNo; label: string }[]
  value: YesNo | null | undefined
  onChange: (value: YesNo) => void
}) {
  return (
    <div className="mt-3 flex flex-wrap gap-2">
      {options.map((option) => (
        <label
          key={option.value}
          className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-600 px-4 py-2.5 text-sm text-slate-100 hover:border-cyan-400 has-[:checked]:border-cyan-400 has-[:checked]:bg-cyan-500/10 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-sky-400"
        >
          <input
            type="radio"
            name={name}
            checked={value === option.value}
            onChange={() => onChange(option.value)}
            className="h-4 w-4 accent-cyan-500"
          />
          {option.label}
        </label>
      ))}
    </div>
  )
}

const YES_NO: { value: YesNo; label: string }[] = [
  { value: 'yes', label: 'Yes' }, { value: 'no', label: 'No' }, { value: 'unknown', label: 'I don’t know' },
]

/** Up to five short questions, one at a time. Each can be skipped, and so can all of them. */
export default function Questions({ answers, onDone, busy }: {
  answers: NetworkAnswers
  onDone: (answers: NetworkAnswers) => void
  busy: boolean
}) {
  const [at, setAt] = useState(0)
  const [given, setGiven] = useState<NetworkAnswers>(answers)
  const [count, setCount] = useState(answers.count ? String(answers.count) : '')
  const headingRef = useRef<HTMLHeadingElement>(null)
  const moved = useRef(false)
  const name = useId()
  const fieldId = useId()

  useLayoutEffect(() => {
    if (moved.current) headingRef.current?.focus()
  }, [at])

  const set = (more: NetworkAnswers) => setGiven((before) => ({ ...before, ...more }))

  /** Save what's there, or without this one's answer when it's skipped. */
  function next(final: NetworkAnswers) {
    moved.current = true
    setGiven(final)
    if (at < TOTAL - 1) setAt(at + 1)
    else onDone({ ...final, asked: true })
  }

  const questions: { title: string; why: string; body: ReactNode }[] = [
    {
      title: 'What brand is your router?',
      why: 'Then the steps later are for yours. The brand is usually on the front or on the sticker underneath.',
      body: (
        <>
          <label htmlFor={fieldId} className="sr-only">Brand</label>
          <select id={fieldId} value={given.router ?? ''} onChange={(event) => set({ router: event.target.value || null })} className={`mt-3 ${selectClass}`}>
            <option value="">Choose a brand</option>
            {Object.entries(ROUTERS).map(([key, item]) => <option key={key} value={key}>{item.name}</option>)}
          </select>
        </>
      ),
    },
    {
      title: 'Do you use a Wi-Fi extender or a mesh system?',
      why: 'Extra boxes that make your Wi-Fi reach further. Some hide the devices behind them, so it helps to know.',
      body: <Choice name={`${name}-extender`} options={YES_NO} value={given.extenders} onChange={(extenders) => set({ extenders })} />,
    },
    {
      title: 'Do you have a guest network?',
      why: 'A second Wi-Fi name for visitors. Devices on it are kept apart, so a scan doesn’t see them.',
      body: <Choice name={`${name}-guest`} options={YES_NO} value={given.guest} onChange={(guest) => set({ guest })} />,
    },
    {
      title: 'About how many devices do you have on your Wi-Fi?',
      why: 'A guess is fine. Count phones, computers, TVs, speakers, plugs and so on. We’ll tell you if we find fewer.',
      body: (
        <>
          <label htmlFor={fieldId} className="sr-only">About how many</label>
          <input
            id={fieldId}
            type="number"
            inputMode="numeric"
            min={1}
            max={500}
            value={count}
            onChange={(event) => setCount(event.target.value)}
            className={`mt-3 w-28 ${selectClass}`}
          />
        </>
      ),
    },
    {
      title: 'Which of these do you have?',
      why: 'If one doesn’t show up, we’ll tell you what to try.',
      body: (
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          {OWNED.map((kind) => (
            <label key={kind.key} className="flex cursor-pointer items-center gap-3 rounded-lg border border-slate-700 px-3 py-2.5 text-sm text-slate-100 hover:border-cyan-400">
              <input
                type="checkbox"
                checked={given.types?.includes(kind.key) ?? false}
                onChange={(event) => set({
                  types: event.target.checked ? [...(given.types ?? []), kind.key] : given.types?.filter((key) => key !== kind.key),
                })}
                className="h-5 w-5 accent-cyan-500"
              />
              {kind.label}
            </label>
          ))}
        </div>
      ),
    },
  ]
  const field = (['router', 'extenders', 'guest', 'count', 'types'] as const)[at]
  const { title, why, body } = questions[at]

  function submit(event: FormEvent) {
    event.preventDefault()
    next(at === 3 ? { ...given, count: count ? Number(count) : null } : given)
  }

  return (
    <section aria-labelledby="network-question" className={card}>
      <form onSubmit={submit}>
        <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Question {at + 1} of {TOTAL}, all optional</p>
        <h2 id="network-question" ref={headingRef} tabIndex={-1} className={`mt-1 ${heading}`}>{title}</h2>
        <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-300">{why}</p>
        {body}
        <div className="mt-5 flex flex-wrap items-center gap-3">
          <button type="submit" disabled={busy} className={primaryButton}>{at < TOTAL - 1 ? 'Next' : busy ? 'Saving…' : 'Done'}</button>
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              if (at === 3) setCount('')
              // null, not missing: an answer from before is taken away too.
              next({ ...given, [field]: null })
            }}
            className={secondaryButton}
          >
            {at === 0 || at === 3 || at === 4 ? 'I don’t know' : 'Skip'}
          </button>
          {at > 0 && (
            <button
              type="button"
              onClick={() => {
                moved.current = true
                setAt(at - 1)
              }}
              className={linkButton}
            >
              Back
            </button>
          )}
          <button type="button" disabled={busy} onClick={() => onDone({ ...given, asked: true })} className={`${linkButton} sm:ml-auto`}>Skip the rest</button>
        </div>
      </form>
    </section>
  )
}
