import { useEffect, useRef, useState } from 'react'
import { ArrowRight, CheckCircle2, ChevronDown } from 'lucide-react'

import { apiErrorMessage, dismissReminder, restoreReminder, snoozeReminder, type ReminderPage } from '../services/api'
import { getNextStep, type NextStepData, type Step } from '../services/nextStep'
import { CANT_WAIT, PAGE_LABELS, WHY_FIRST } from '../data/nextStep'
import { localDateISO, todayISO } from '../utils/dates'
import { CALLED, isHandheld, thisDevice, type DeviceStart } from '../utils/thisDevice'
import { useLoading } from '../utils/useLoading'
import { pageName, useWorkspace } from '../workspace'
import LoadError from './LoadError'

const primary = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-cyan-500 px-5 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-60'
const secondary = 'inline-flex min-h-11 items-center justify-center rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-100 hover:border-cyan-400 disabled:opacity-60'

function inAWeek() {
  const date = new Date()
  date.setDate(date.getDate() + 7)
  return localDateISO(date)
}

/** The device in their hand comes first: one press, and the check starts. */
function FirstDevice({ owner, onCheck }: { owner: boolean; onCheck: (start: DeviceStart) => void }) {
  const mine = thisDevice()
  const handheld = isHandheld(mine)
  const computer = <button key="computer" type="button" onClick={() => onCheck('computer')} className={handheld ? secondary : primary}>
    {handheld || !mine ? 'Check a computer' : `Check this ${CALLED[mine]}`} {!handheld && <ArrowRight size={16} aria-hidden="true" />}
  </button>
  const phone = <button key="phone" type="button" onClick={() => onCheck(handheld ? 'this-phone' : 'phone')} className={handheld || !owner ? primary : secondary}>
    {handheld ? `Check this ${CALLED[mine]}` : 'Check a phone or tablet'} {(handheld || !owner) && <ArrowRight size={16} aria-hidden="true" />}
  </button>
  if (!owner) return phone
  return handheld ? <>{phone}{computer}</> : <>{computer}{phone}</>
}

/** The one thing to do now, and what comes after it folded away. The order is in docs/next-step-order.md. */
export default function NextStep({ refreshKey, owner, onOpen, onCheck, onHacked, onChanged }: {
  refreshKey: number
  /** Only owners can add a computer. */
  owner: boolean
  onOpen: (page: ReminderPage) => void
  /** Straight into checking a device. */
  onCheck: (start: DeviceStart) => void
  /** "I think I got hacked", for a sign-in that wasn't them. */
  onHacked: () => void
  /** Something was put away or answered here, so the bell has to look again. */
  onChanged: () => void
}) {
  const { profile, named } = useWorkspace()
  const [data, setData] = useState<NextStepData | null>(null)
  const loading = useLoading('Your next step couldn’t be loaded.')
  const { attempt, loaded, failed } = loading
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [said, setSaid] = useState<{ text: string; undo: string } | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    let ignore = false
    getNextStep(todayISO())
      .then((found) => {
        if (ignore) return
        setData(found)
        loaded()
      })
      .catch((error) => !ignore && failed(error))
    return () => {
      ignore = true
    }
  }, [refreshKey, attempt, loaded, failed])

  async function change(work: () => Promise<void>, then: { text: string; undo: string } | null) {
    setBusy(true)
    setProblem('')
    try {
      await work()
      setData(await getNextStep(todayISO()))
      setSaid(then)
      onChanged()
      // The button that was pressed is gone.
      heading.current?.focus()
    } catch (error) {
      setProblem(apiErrorMessage(error, 'That didn’t work. Try again.'))
    } finally {
      setBusy(false)
    }
  }

  const label = (step: Step) => `Open ${pageName(PAGE_LABELS[step.page], profile)}`
  const step = data?.step

  return (
    <section aria-labelledby="next-step" aria-busy={loading.busy} className="rounded-xl border border-cyan-500/40 bg-[#0d1524] p-5 sm:p-6">
      <h2 id="next-step" ref={heading} tabIndex={-1} className="text-xs font-semibold uppercase tracking-wide text-cyan-300 focus:outline-none">Your next step</h2>
      <LoadError loading={loading} />
      {!data && !loading.error && <p role="status" className="mt-3 text-sm text-slate-300">Looking for what helps most…</p>}
      {data && !step && (
        <div className="mt-3">
          <p className="flex items-center gap-2 text-lg font-semibold text-white"><CheckCircle2 size={20} className="shrink-0 text-emerald-400" aria-hidden="true" /> Nothing is waiting right now</p>
          <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-300">We only know what you told us and what your devices reported, so this isn’t a promise that all is well. We’ll tell you here when something comes up.</p>
        </div>
      )}
      {step && (
        <div className="mt-2">
          <p className="break-words text-xl font-semibold text-white">{step.title}</p>
          <p className="mt-1 max-w-2xl break-words text-sm leading-6 text-slate-200">{named(step.detail)}</p>
          <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-400">{WHY_FIRST[step.level]}</p>
          <div className="mt-4 flex flex-wrap gap-3">
            {step.kind === 'new_sign_in' ? (
              <>
                <button type="button" disabled={busy} onClick={onHacked} className={primary}>No, it wasn’t me</button>
                <button type="button" disabled={busy} className={secondary}
                  onClick={() => void change(() => dismissReminder(step.key), { text: 'Thanks. We won’t ask about that one again.', undo: step.key })}>Yes, it was me</button>
              </>
            ) : step.kind === 'first_device' ? <FirstDevice owner={owner} onCheck={onCheck} /> : step.kind !== 'bad_day' && (
              <button type="button" onClick={() => onOpen(step.page)} className={primary}>{label(step)} <ArrowRight size={16} aria-hidden="true" /></button>
            )}
            {!CANT_WAIT.has(step.level) && (
              <button type="button" disabled={busy} className={secondary}
                onClick={() => void change(() => snoozeReminder(step.key, inAWeek()), { text: `Put away for a week: ${step.title}`, undo: step.key })}>Not now</button>
            )}
          </div>
        </div>
      )}
      {problem && <p role="alert" className="mt-3 text-sm text-red-300">{problem}</p>}
      <div role="status" className={said ? 'mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-slate-300' : 'sr-only'}>
        {said && <span className="min-w-0 break-words">{said.text}</span>}
        {said && <button type="button" disabled={busy} onClick={() => void change(() => restoreReminder(said.undo), null)} className="min-h-11 font-medium text-cyan-300 hover:underline">Undo</button>}
      </div>
      {data && data.more.length > 0 && (
        <details className="group mt-4 border-t border-slate-800 pt-3">
          <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 text-sm font-medium text-cyan-300 [&::-webkit-details-marker]:hidden">
            <ChevronDown size={16} className="shrink-0 transition-transform group-open:rotate-180 motion-reduce:transition-none" aria-hidden="true" />
            <span className="group-hover:underline">After that ({data.more.length + data.left})</span>
          </summary>
          <ol className="mt-1 divide-y divide-slate-800">
            {data.more.map((item) => (
              <li key={item.key} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2 text-sm">
                <span className="min-w-0 flex-1 basis-60 break-words text-slate-200">{item.title}</span>
                {item.kind !== 'bad_day' && <button type="button" onClick={() => onOpen(item.page)} aria-label={`${label(item)}: ${item.title}`} className="inline-flex min-h-11 items-center gap-1 font-medium text-cyan-300 hover:underline">{label(item)} <ArrowRight size={14} aria-hidden="true" /></button>}
              </li>
            ))}
          </ol>
          {data.left > 0 && <p className="mt-2 text-sm text-slate-400">And {data.left} more after those. They show up here as you go.</p>}
        </details>
      )}
    </section>
  )
}
