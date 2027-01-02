import { pageName } from '../utils/menuWords'
import { useRef, useState } from 'react'
import { AlertTriangle, ArrowRight, Check, CheckCircle2, ClipboardList } from 'lucide-react'

import {
  apiErrorMessage,
  updateRemediationAction,
  type RemediationAction,
  type User,
} from '../services/api'
import { formatDate, type Report } from '../utils/report'
import { useWorkspace } from '../workspace'

const card = 'card p-5'
const SHOWN = 6

const STATUS_LABELS: Record<RemediationAction['status'], string> = {
  todo: 'To do',
  in_progress: 'In progress',
  blocked: 'Blocked',
  done: 'Done',
}

const PRIORITY_STYLES: Record<RemediationAction['priority'], string> = {
  high: 'bg-bad-soft text-bad ring-bad-line',
  medium: 'bg-warn-soft text-warn ring-warn-line',
  low: 'bg-raised-strong text-body ring-line-strong',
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
  const { canChange } = useWorkspace()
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
      setError(apiErrorMessage(err, 'We couldn’t update that task.'))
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
      setError(apiErrorMessage(err, `We couldn’t put that task back. You can reopen it on the ${pageName('Remediation')} page.`))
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
          className="flex items-center gap-2 font-semibold text-ink focus:outline-none"
        >
          <ClipboardList size={18} className="text-link" aria-hidden="true" />
          My tasks
          {tasks.length > 0 && (
            <span className="rounded-full bg-raised px-2 py-0.5 text-xs font-semibold text-ink">
              {tasks.length}
            </span>
          )}
        </h2>
        <button
          type="button"
          onClick={onOpenRemediation}
          className="inline-flex items-center gap-1 text-sm text-link hover:underline"
        >
          {pageName('Remediation')} <ArrowRight size={14} aria-hidden="true" />
        </button>
      </div>

      <p className="mt-1 text-sm text-quiet">
        Open tasks that are yours ({user.name}), then any that are nobody’s yet.
      </p>

      <p role="status" className="sr-only">{message}</p>
      {justDone && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-lg border border-good-line bg-good-soft px-3 py-2 text-sm text-ink">
          <p className="min-w-0 break-words" aria-hidden="true">{message}</p>
          <button
            type="button"
            onClick={() => undo(justDone)}
            disabled={busyId !== null}
            aria-label={`Undo: put "${justDone.title}" back on the list`}
            className="font-semibold underline underline-offset-2 hover:text-ink disabled:opacity-50"
          >
            Undo
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="mt-3 text-sm text-bad">{error}</p>
      )}

      {report.actions.open.length + report.actions.done === 0 ? (
        <p className="mt-4 text-sm text-body">No tasks yet. They appear here when you plan a fix.</p>
      ) : tasks.length === 0 ? (
        <p className="mt-4 flex items-center gap-2 text-sm text-body">
          <CheckCircle2 size={16} className="text-good" aria-hidden="true" />
          {report.actions.open.length
            ? 'Nothing for you. The other open tasks belong to someone else.'
            : 'No open tasks.'}
        </p>
      ) : (
        <>
          <ul className="mt-4 divide-y divide-line rounded-lg border border-line">
            {shown.map((action) => {
              const overdue = !!action.due_date && action.due_date < report.today
              return (
                <li key={action.id} className="flex flex-col gap-3 p-3 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0">
                    <p className="break-words text-sm font-medium text-ink">{action.title}</p>
                    <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-quiet">
                      <span
                        className={`rounded-full px-2 py-0.5 font-semibold ring-1 ring-inset ${PRIORITY_STYLES[action.priority]}`}
                      >
                        {action.priority === 'high' ? 'High' : action.priority === 'medium' ? 'Medium' : 'Low'} priority
                      </span>
                      <span>{STATUS_LABELS[action.status]}</span>
                      {overdue ? (
                        <span className="inline-flex items-center gap-1 font-medium text-bad">
                          <AlertTriangle size={13} aria-hidden="true" />
                          Overdue since {formatDate(action.due_date!)}
                        </span>
                      ) : action.due_date ? (
                        <span>Due {formatDate(action.due_date)}</span>
                      ) : (
                        <span>No due date</span>
                      )}
                      {!normalise(action.owner) && <span className="text-warn">Nobody yet</span>}
                    </p>
                  </div>
                  {canChange && <button
                    type="button"
                    onClick={() => markDone(action)}
                    disabled={busyId !== null}
                    aria-label={`Mark "${action.title}" as done`}
                    className="btn btn-quiet btn-small shrink-0 self-start sm:self-center"
                  >
                    <Check size={15} aria-hidden="true" />
                    {busyId === action.id ? 'Saving…' : 'Done'}
                  </button>}
                </li>
              )
            })}
          </ul>
          {tasks.length > SHOWN && (
            <p className="mt-3 text-xs text-quiet">
              And {tasks.length - SHOWN} more on the {pageName('Remediation')} page.
            </p>
          )}
        </>
      )}
    </section>
  )
}
