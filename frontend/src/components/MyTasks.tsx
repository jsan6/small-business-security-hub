import { useRef, useState } from 'react'
import { AlertTriangle, ArrowRight, Check, CheckCircle2, ClipboardList } from 'lucide-react'

import {
  apiErrorMessage,
  updateRemediationAction,
  type RemediationAction,
  type User,
} from '../services/api'
import { formatDate, type Report } from '../utils/report'
import { pageName, useWorkspace } from '../workspace'

const card = 'rounded-xl border border-slate-800 bg-[#0d1524] p-5'
const SHOWN = 6

const STATUS_LABELS: Record<RemediationAction['status'], string> = {
  todo: 'To do',
  in_progress: 'In progress',
  blocked: 'Blocked',
  done: 'Done',
}

const PRIORITY_STYLES: Record<RemediationAction['priority'], string> = {
  high: 'bg-red-500/10 text-red-300 ring-red-500/30',
  medium: 'bg-amber-500/10 text-amber-200 ring-amber-500/30',
  low: 'bg-slate-700/40 text-slate-300 ring-slate-600/40',
}

function normalise(value: string | null | undefined) {
  return (value ?? '').trim().toLowerCase()
}

/** Owner is free text, so it matches the person's name or email, ignoring case. */
function isMine(action: RemediationAction, user: Pick<User, 'name' | 'email'>) {
  const owner = normalise(action.owner)
  return owner !== '' && (owner === normalise(user.name) || owner === normalise(user.email))
}

export default function MyTasks({
  report,
  user,
  onChanged,
  onOpenRemediation,
}: {
  report: Report
  user: Pick<User, 'name' | 'email'>
  onChanged: () => void
  onOpenRemediation: () => void
}) {
  const { profile } = useWorkspace()
  const [busyId, setBusyId] = useState<number | null>(null)
  // The task just marked as done, as it was before, so it can be put back.
  const [justDone, setJustDone] = useState<RemediationAction | null>(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const headingRef = useRef<HTMLHeadingElement>(null)

  // report.actions.open is already sorted: overdue, then priority, then due date.
  const mine = report.actions.open.filter((action) => isMine(action, user))
  const unassigned = report.actions.open.filter((action) => !normalise(action.owner))
  const tasks = [...mine, ...unassigned]
  const shown = tasks.slice(0, SHOWN)

  async function markDone(action: RemediationAction) {
    setBusyId(action.id)
    setError('')
    try {
      await updateRemediationAction(action.id, { status: 'done' })
      setMessage(`Marked "${action.title}" as done.`)
      setJustDone(action)
      // The task leaves the list, so keep focus somewhere sensible.
      headingRef.current?.focus()
      onChanged()
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to update that task.'))
    } finally {
      setBusyId(null)
    }
  }

  async function undo(action: RemediationAction) {
    setBusyId(action.id)
    setError('')
    try {
      await updateRemediationAction(action.id, { status: action.status })
      setMessage(`"${action.title}" is back on the list.`)
      setJustDone(null)
      headingRef.current?.focus()
      onChanged()
    } catch (err) {
      setError(apiErrorMessage(err, `Unable to put that task back. You can reopen it on the ${pageName('Remediation', profile)} page.`))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <section aria-labelledby="tasks-heading" className={card}>
      <div className="flex items-center justify-between gap-3">
        <h2
          id="tasks-heading"
          ref={headingRef}
          tabIndex={-1}
          className="flex items-center gap-2 font-semibold text-white focus:outline-none"
        >
          <ClipboardList size={18} className="text-cyan-400" aria-hidden="true" />
          My tasks
          {tasks.length > 0 && (
            <span className="rounded-full bg-slate-800 px-2 py-0.5 text-xs font-semibold text-slate-200">
              {tasks.length}
            </span>
          )}
        </h2>
        <button
          type="button"
          onClick={onOpenRemediation}
          className="inline-flex items-center gap-1 text-sm text-cyan-300 hover:underline"
        >
          {pageName('Remediation', profile)} <ArrowRight size={14} aria-hidden="true" />
        </button>
      </div>

      <p className="mt-1 text-sm text-slate-400">
        Open actions with you as the owner ({user.name}), then any without an owner.
      </p>

      <p role="status" className="sr-only">{message}</p>
      {justDone && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-lg border border-emerald-400/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-100">
          <p className="min-w-0 break-words" aria-hidden="true">{message}</p>
          <button
            type="button"
            onClick={() => undo(justDone)}
            disabled={busyId !== null}
            aria-label={`Undo: put "${justDone.title}" back on the list`}
            className="font-semibold underline underline-offset-2 hover:text-white disabled:opacity-50"
          >
            Undo
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="mt-3 text-sm text-red-300">{error}</p>
      )}

      {report.actions.open.length + report.actions.done === 0 ? (
        <p className="mt-4 text-sm text-slate-300">No tasks yet. They appear here when you plan a fix.</p>
      ) : tasks.length === 0 ? (
        <p className="mt-4 flex items-center gap-2 text-sm text-slate-300">
          <CheckCircle2 size={16} className="text-emerald-400" aria-hidden="true" />
          {report.actions.open.length
            ? 'Nothing assigned to you. Other open actions have their own owners.'
            : 'No open tasks.'}
        </p>
      ) : (
        <>
          <ul className="mt-4 divide-y divide-slate-800 rounded-lg border border-slate-800">
            {shown.map((action) => {
              const overdue = !!action.due_date && action.due_date < report.today
              return (
                <li key={action.id} className="flex flex-col gap-3 p-3 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0">
                    <p className="break-words text-sm font-medium text-white">{action.title}</p>
                    <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-400">
                      <span
                        className={`rounded-full px-2 py-0.5 font-semibold ring-1 ring-inset ${PRIORITY_STYLES[action.priority]}`}
                      >
                        {action.priority === 'high' ? 'High' : action.priority === 'medium' ? 'Medium' : 'Low'} priority
                      </span>
                      <span>{STATUS_LABELS[action.status]}</span>
                      {overdue ? (
                        <span className="inline-flex items-center gap-1 font-medium text-red-300">
                          <AlertTriangle size={13} aria-hidden="true" />
                          Overdue since {formatDate(action.due_date!)}
                        </span>
                      ) : action.due_date ? (
                        <span>Due {formatDate(action.due_date)}</span>
                      ) : (
                        <span>No due date</span>
                      )}
                      {!normalise(action.owner) && <span className="text-amber-200">No owner</span>}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => markDone(action)}
                    disabled={busyId !== null}
                    aria-label={`Mark "${action.title}" as done`}
                    className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-lg border border-slate-600 px-3 py-1.5 text-sm font-medium text-slate-100 hover:border-emerald-400 hover:text-emerald-200 disabled:opacity-50 sm:self-center"
                  >
                    <Check size={15} aria-hidden="true" />
                    {busyId === action.id ? 'Saving…' : 'Done'}
                  </button>
                </li>
              )
            })}
          </ul>
          {tasks.length > SHOWN && (
            <p className="mt-3 text-xs text-slate-400">
              And {tasks.length - SHOWN} more on the {pageName('Remediation', profile)} page.
            </p>
          )}
        </>
      )}
    </section>
  )
}
