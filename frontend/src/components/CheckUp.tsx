import { useLayoutEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'

import { requestErrorMessage, updateAssessment, type Assessment, type AssessmentStatus } from '../services/api'

export interface CheckUpItem {
  key: string
  title: string
  guidance: string
  assessment: Assessment
}

const QUIET = 'min-h-12 rounded-lg border border-slate-600 px-5 py-2.5 text-left text-slate-100 hover:bg-slate-800 disabled:opacity-60'

/** One answer per screen: is it still true? Each choice is saved as it's made, so stopping loses nothing. */
export default function CheckUp({ items, label, onSaved, onClose }: {
  items: CheckUpItem[]
  label: (status: AssessmentStatus) => string
  onSaved: (saved: Assessment) => void
  onClose: () => void
}) {
  // The list as it was at the start: a saved answer leaves the "due" list while we're still going through it.
  const [list] = useState(items)
  const [at, setAt] = useState(0)
  const [changing, setChanging] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [counts, setCounts] = useState({ same: 0, changed: 0, skipped: 0 })
  const heading = useRef<HTMLHeadingElement>(null)
  // A screen reader starts at the top of each new question.
  useLayoutEffect(() => heading.current?.focus(), [at, changing])

  const item = list[at]
  function next(what: keyof typeof counts) {
    setCounts((now) => ({ ...now, [what]: now[what] + 1 }))
    setChanging(false)
    setAt(at + 1)
  }

  async function save(status: AssessmentStatus) {
    const same = status === item.assessment.status
    setSaving(true)
    setError('')
    try {
      // Whoever looked at the old answer hasn't looked at the new one.
      onSaved(await updateAssessment(item.assessment.id, same ? { status } : { status, evidence_status: 'customer_reported' }))
      next(same ? 'same' : 'changed')
    } catch (err) {
      setError(requestErrorMessage(err, 'That wasn’t saved. Try again.'))
    } finally {
      setSaving(false)
    }
  }

  const others = (['in_place', 'needs_improvement', 'not_in_place', 'not_applicable'] as const)
    .filter((status) => status !== item?.assessment.status)
  return (
    <section aria-label="Check-up" className="rounded-xl border border-cyan-300/30 bg-slate-900/70 p-5 sm:p-6">
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm text-cyan-200">{item ? `Check-up · ${at + 1} of ${list.length}` : 'Check-up'}</p>
        <button type="button" onClick={onClose} aria-label="Close the check-up" className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg text-slate-300 hover:bg-slate-800">
          <X size={18} aria-hidden="true" />
        </button>
      </div>
      {item ? (
        <>
          <h2 ref={heading} tabIndex={-1} className="text-xl font-semibold text-white outline-none">
            {changing ? 'What’s true now?' : item.title}
          </h2>
          <p className="mt-2 leading-7 text-slate-300">
            {changing ? item.title : item.guidance}
          </p>
          {!changing && (
            <p className="mt-3 text-slate-200">
              On {new Date(item.assessment.assessed_at).toLocaleDateString(undefined, { dateStyle: 'medium' })} the answer was{' '}
              <strong className="text-white">{label(item.assessment.status)}</strong>. Is that still true?
            </p>
          )}
          <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
            {changing ? (
              <>
                {others.map((status) => (
                  <button key={status} type="button" disabled={saving} onClick={() => void save(status)} className={QUIET}>{label(status)}</button>
                ))}
                <button type="button" disabled={saving} onClick={() => setChanging(false)} className="min-h-12 px-3 text-slate-300 hover:underline">Back</button>
              </>
            ) : (
              <>
                <button type="button" disabled={saving} onClick={() => void save(item.assessment.status)}
                  className="min-h-12 rounded-lg bg-blue-600 px-5 py-2.5 font-semibold text-white hover:bg-blue-700 disabled:opacity-60">
                  Yes, still true
                </button>
                <button type="button" disabled={saving} onClick={() => setChanging(true)} className={QUIET}>No, it changed</button>
                <button type="button" disabled={saving} onClick={() => next('skipped')} className="min-h-12 px-3 text-slate-300 hover:underline">Skip</button>
              </>
            )}
          </div>
          {error && <p role="alert" className="mt-3 text-sm text-red-300">{error}</p>}
        </>
      ) : (
        <>
          <h2 ref={heading} tabIndex={-1} className="text-xl font-semibold text-white outline-none">That’s all of it</h2>
          <p className="mt-2 text-slate-300">
            Still true: {counts.same}. Changed: {counts.changed}. Skipped: {counts.skipped}.
            {counts.skipped > 0 && ' What you skipped stays on the check-up.'}
          </p>
          <button type="button" onClick={onClose} className={`mt-5 ${QUIET}`}>Close</button>
        </>
      )}
    </section>
  )
}
