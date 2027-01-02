import { useEffect, useState } from 'react'
import { ArrowRight, CalendarDays, X } from 'lucide-react'

import { getNextStep } from '../services/nextStep'
import { todayISO } from '../utils/dates'
import { formatDate } from '../utils/report'
import { weekLine, type Week } from '../utils/week'
import Modal from './Modal'
import { focusSoon } from './network/ui'

/** At most this many lines of a kind, so that it stays one screen. */
const LINES = 4

function Lines({ title, lines }: { title: string; lines: string[] }) {
  if (lines.length === 0) return null
  return (
    <div>
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      <ul className="mt-1.5 list-disc space-y-1 pl-5 text-sm leading-6 text-body">
        {lines.slice(0, LINES).map((line) => <li key={line} className="break-words">{line}</li>)}
      </ul>
      {lines.length > LINES && <p className="mt-1 pl-5 text-sm text-quiet">And {lines.length - LINES} more.</p>}
    </div>
  )
}

/** A weekly check-in on one screen: what changed, what got better, one next step. */
export default function YourWeek({ week }: { week: Week }) {
  const [open, setOpen] = useState(false)
  const [next, setNext] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    let ignore = false
    // Without it the week is still worth reading.
    getNextStep(todayISO()).then((found) => { if (!ignore) setNext(found.step?.title ?? null) }).catch(() => {})
    return () => { ignore = true }
  }, [open])

  const quiet = week.better.length + week.lower.length + week.added.length === 0
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className="group flex min-h-14 w-full items-center justify-between gap-3 card px-5 py-3 text-left">
        <span className="flex items-center gap-3 text-sm text-ink">
          <CalendarDays size={18} className="shrink-0 text-link" aria-hidden="true" /> {weekLine(week)}
        </span>
        <span className="shrink-0 text-sm font-medium text-link group-hover:underline">See your week</span>
      </button>
      {open && (
        <Modal onClose={() => setOpen(false)}>
          <div className="space-y-5 p-5 sm:p-6">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-ink">Your week</h2>
                <p className="mt-0.5 text-sm text-quiet">{formatDate(week.from)} to today</p>
              </div>
              <button type="button" onClick={() => setOpen(false)} aria-label="Close your week" className="btn btn-quiet btn-small"><X size={18} aria-hidden="true" /></button>
            </div>
            <p className="text-base font-medium text-ink">{weekLine(week)}</p>
            <Lines title="What got better" lines={week.better} />
            <Lines title="What went down" lines={week.lower} />
            {week.added.length > 0 && <p className="text-sm text-body"><span className="font-semibold text-ink">Also new:</span> {week.added.join(', ')}.</p>}
            {quiet && <p className="text-sm text-body">A quiet week: nothing changed. That’s fine.</p>}
            {next && (
              <div className="rounded-lg border border-accent-line bg-accent-soft p-4">
                <h3 className="text-sm font-semibold text-ink">One next step</h3>
                <p className="mt-1 break-words text-sm text-body">{next}</p>
                <button type="button" onClick={() => { setOpen(false); focusSoon('next-step') }} className="btn btn-main mt-3">Go to it <ArrowRight size={16} aria-hidden="true" /></button>
              </div>
            )}
          </div>
        </Modal>
      )}
    </>
  )
}
