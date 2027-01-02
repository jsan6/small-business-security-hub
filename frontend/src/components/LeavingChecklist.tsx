import { useEffect, useId, useState, type FormEvent } from 'react'
import { CheckCircle2, UserMinus } from 'lucide-react'

import { LEAVING_STEPS } from '../data/leaving'
import { apiErrorMessage, updateUser } from '../services/api'
import { finishLeaving, getLeaving, removeLeaving, setLeavingStep, startLeaving, type Leaving, type LeavingLists, type StepState } from '../services/leaving'
import { useLoading } from '../utils/useLoading'
import LoadError from './LoadError'

const quiet = 'btn btn-quiet'
const field = 'mt-1 block min-h-11 w-full field px-3 text-base text-ink sm:w-72'
const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })

interface ListProps {
  item: Leaving
  busy: boolean
  change: (work: () => Promise<unknown>, done: string) => void
}

function OneList({ item, busy, change }: ListProps) {
  const [removing, setRemoving] = useState(false)
  const id = useId()
  const who = item.name ?? 'Someone'
  const answered = LEAVING_STEPS.filter((step) => item.steps[step.key]).length + (item.can_sign_in === false ? 1 : 0)
  const all = LEAVING_STEPS.length + (item.can_sign_in === null ? 0 : 1)
  const finished = item.finished_at !== null

  return (
    <li className="space-y-4 rounded-lg border border-line p-4">
      <div>
        <h3 id={id} className="break-words text-base font-semibold text-ink">{who}</h3>
        <p>{finished ? `Finished ${day(item.finished_at!)}` : `${answered} of ${all} settled`} · Started {day(item.started_at)}</p>
      </div>
      {item.unreadable ? <p className="text-ink">This list can’t be read, because its data key isn’t here.</p> : !finished && (
        <>
          {(item.accounts.length > 0 || item.phones.length > 0) && (
            <div className="rounded-lg bg-sunken p-3">
              <p className="font-medium text-ink">What Security Hub knows they have</p>
              {item.accounts.length > 0 && <p className="break-words">Accounts: {item.accounts.join(', ')}</p>}
              {item.phones.length > 0 && <p className="break-words">Phones and tablets: {item.phones.join(', ')}</p>}
              <p className="text-quiet">There may be more. This is only what was added here.</p>
            </div>
          )}
          <ul aria-labelledby={id} className="divide-y divide-line rounded-lg border border-line">
            {item.can_sign_in !== null && (
              <li className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 p-4">
                <div className="min-w-0 flex-1 basis-64">
                  <h4 className="font-medium text-ink">Their sign-in to Security Hub</h4>
                  <p>{item.can_sign_in ? 'Turning it off signs them out everywhere. You can turn it on again under Account.' : 'It’s off.'}</p>
                </div>
                {item.can_sign_in
                  ? <button type="button" disabled={busy} className={quiet} onClick={() => change(() => updateUser(item.user_id!, { is_active: false }), `${who} can’t sign in here any more.`)}>Turn off their sign-in</button>
                  : <CheckCircle2 size={20} className="text-good" aria-hidden="true" />}
              </li>
            )}
            {LEAVING_STEPS.map((step) => {
              const state: StepState = item.steps[step.key]?.state ?? 'open'
              return (
                <li key={step.key} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 p-4">
                  <div className="min-w-0 flex-1 basis-64">
                    <h4 className="font-medium text-ink">{step.title}</h4>
                    <p>{step.how}</p>
                  </div>
                  <label><span className="sr-only">{step.title}</span>
                    <select value={state} disabled={busy} className="min-h-11 field px-3 text-base text-ink"
                      onChange={(event) => change(() => setLeavingStep(item.id, step.key, event.target.value as StepState), `Saved: ${step.title}.`)}>
                      <option value="open">To do</option>
                      <option value="done">Done</option>
                      <option value="not_needed">Not needed</option>
                    </select>
                  </label>
                </li>
              )
            })}
          </ul>
        </>
      )}
      <div className="flex flex-wrap items-center gap-3">
        {!item.unreadable && (finished
          ? <button type="button" disabled={busy} className={quiet} aria-label={`Open ${who}’s list again`} onClick={() => change(() => finishLeaving(item.id, false), 'Open again.')}>Open it again</button>
          : <button type="button" disabled={busy || answered < all} className={quiet} aria-label={`Finish ${who}’s list`} onClick={() => change(() => finishLeaving(item.id, true), 'Finished. Well done.')}>Finish</button>)}
        {!finished && answered < all && !item.unreadable && <span className="text-quiet">You can finish once everything is done or not needed.</span>}
        {removing ? (
          <span className="flex flex-wrap items-center gap-3">
            <span>Remove this list for good?</span>
            <button type="button" disabled={busy} autoFocus className={quiet} onClick={() => change(() => removeLeaving(item.id), 'The list is removed.')}>Yes, remove it</button>
            <button type="button" className={quiet} onClick={() => setRemoving(false)}>Keep it</button>
          </span>
        ) : <button type="button" disabled={busy} className="min-h-11 text-quiet hover:underline" aria-label={`Remove ${who}’s list`} onClick={() => setRemoving(true)}>Remove this list</button>}
      </div>
    </li>
  )
}

/** Someone is leaving the business. For owners. */
export default function LeavingChecklist() {
  const [lists, setLists] = useState<LeavingLists | null>(null)
  const [who, setWho] = useState('')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [said, setSaid] = useState('')
  const loading = useLoading('We couldn’t load your leaving checklists.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let current = true
    getLeaving().then((answer) => {
      if (!current) return
      setLists(answer)
      loaded()
    }, (problem) => current && failed(problem))
    return () => {
      current = false
    }
  }, [attempt, loaded, failed])

  async function change(work: () => Promise<unknown>, done: string) {
    setBusy(true)
    setError('')
    setSaid('')
    try {
      await work()
      setLists(await getLeaving())
      setSaid(done)
    } catch (problem) {
      setError(apiErrorMessage(problem, 'That didn’t work. Try again.'))
    } finally {
      setBusy(false)
    }
  }

  const other = lists?.people.length === 0 || who === 'other'
  function start(event: FormEvent) {
    event.preventDefault()
    void change(async () => {
      await startLeaving(other ? { name } : { user_id: Number(who) })
      setWho('')
      setName('')
    }, 'The list is ready.')
  }

  return (
    <section aria-labelledby="leaving-heading" className="space-y-4 card p-5 text-sm leading-6 text-body sm:p-6">
      <div>
        <h2 id="leaving-heading" className="flex items-center gap-2 text-lg font-semibold text-ink"><UserMinus size={18} className="text-link" aria-hidden="true" /> Someone is leaving</h2>
        <p className="mt-1 max-w-3xl">A list of what to take back, so that nobody keeps access by accident. Only owners see it. The audit log says what was done, but not for whom. Apart from their sign-in here, Security Hub can’t turn anything off for you.</p>
      </div>
      <LoadError loading={loading} />
      {error && <p role="alert" className="text-bad">{error}</p>}
      <p role="status" className={said ? 'text-good' : 'sr-only'}>{said}</p>
      {lists && (
        <>
          {lists.items.length > 0 && <ul className="space-y-4">{lists.items.map((item) => <OneList key={item.id} item={item} busy={busy} change={(work, done) => void change(work, done)} />)}</ul>}
          <form onSubmit={start} aria-label="Start a leaving checklist" className="flex flex-wrap items-end gap-4">
            {lists.people.length > 0 && (
              <label className="w-full font-medium text-ink sm:w-auto">Who is leaving?
                <select required value={who} onChange={(event) => setWho(event.target.value)} className={field}>
                  <option value="">Choose…</option>
                  {lists.people.map((one) => <option key={one.id} value={one.id}>{one.name}</option>)}
                  <option value="other">Someone who doesn’t sign in here</option>
                </select>
              </label>
            )}
            {other && (
              <label className="w-full font-medium text-ink sm:w-auto">Their name
                <input required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} autoComplete="off" className={field} />
              </label>
            )}
            <button type="submit" disabled={busy} className={quiet}>Start a list</button>
          </form>
        </>
      )}
    </section>
  )
}
