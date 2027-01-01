import { useId, useState } from 'react'
import { Check, UserRoundPlus } from 'lucide-react'

import { createRemediationAction, getRemediationActions, requestErrorMessage, type User } from '../services/api'
import { localDateISO } from '../utils/dates'

const DAYS = 7

function inDays(days: number) {
  const date = new Date()
  date.setDate(date.getDate() + days)
  return date
}

/** An owner asks someone to look at one checklist item. It becomes an ordinary task, so it's in that person's bell. */
export default function AskSomeone({ title, me, people }: { title: string; me: User; people: User[] }) {
  const [open, setOpen] = useState(false)
  const [email, setEmail] = useState(people[0]?.email ?? '')
  const [busy, setBusy] = useState(false)
  const [said, setSaid] = useState('')
  const [error, setError] = useState('')
  const id = useId()
  if (people.length === 0) return null

  async function ask() {
    const person = people.find((one) => one.email === email)
    if (!person) return
    // By name, unless two people share it: tasks are matched by name or email.
    const shared = [me, ...people].filter((one) => one.name.trim().toLowerCase() === person.name.trim().toLowerCase()).length > 1
    const task = `Check: ${title}`.slice(0, 200)
    setBusy(true)
    setError('')
    try {
      const theirs = [person.name, person.email].map((one) => one.trim().toLowerCase())
      const already = (await getRemediationActions()).some((action) =>
        action.status !== 'done' && action.title === task && theirs.includes((action.owner ?? '').trim().toLowerCase()))
      if (already) {
        setSaid(`${person.name} has already been asked, and hasn’t finished yet.`)
      } else {
        const due = inDays(DAYS)
        await createRemediationAction({
          title: task,
          description: `${me.name} asked you to look at this and answer it on the checklist. Then mark this task as done.`,
          owner: shared ? person.email : person.name,
          due_date: localDateISO(due),
          priority: 'medium',
          status: 'todo',
        })
        setSaid(`Asked ${person.name}. It’s in their bell, and due ${due.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}.`)
      }
      setOpen(false)
    } catch (err) {
      setError(requestErrorMessage(err, 'That didn’t work, so nobody was asked. Try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mt-2 text-sm">
      {open ? (
        <div className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-700 bg-slate-950/60 p-3">
          <label htmlFor={id} className="space-y-1 text-slate-300">
            <span className="block">Who should check it?</span>
            <select id={id} value={email} onChange={(event) => setEmail(event.target.value)}
              className="min-h-11 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white">
              {people.map((person) => <option key={person.id} value={person.email}>{person.name} ({person.email})</option>)}
            </select>
          </label>
          <button type="button" onClick={() => void ask()} disabled={busy}
            className="min-h-11 rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700 disabled:opacity-60">
            {busy ? 'Asking…' : 'Ask'}
          </button>
          <button type="button" onClick={() => setOpen(false)} disabled={busy} className="min-h-11 px-2 text-slate-300 hover:underline">
            Cancel
          </button>
        </div>
      ) : (
        <button type="button" onClick={() => { setSaid(''); setError(''); setOpen(true) }}
          className="inline-flex items-center gap-1 rounded font-medium text-cyan-300 hover:underline">
          <UserRoundPlus size={15} aria-hidden="true" />
          Ask someone<span className="sr-only"> to check: {title}</span>
        </button>
      )}
      <p role="status" className={said ? 'mt-1 flex items-center gap-1.5 text-emerald-300' : 'sr-only'}>
        {said && <Check size={15} className="shrink-0" aria-hidden="true" />}{said}
      </p>
      {error && <p role="alert" className="mt-1 text-red-300">{error}</p>}
    </div>
  )
}
