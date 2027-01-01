import {
  useEffect,
  useMemo,
  useState,
  type FormEvent,
} from 'react'

import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  ListTodo,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Wrench,
  X,
} from 'lucide-react'

import {
  createRemediationAction,
  deleteRemediationAction,
  getAssessments,
  getRemediationActions,
  getRisks,
  updateRemediationAction,
  type Assessment,
  type RemediationAction,
  type RemediationPayload,
  type RemediationPriority,
  type RemediationStatus,
  type Risk,
  requestErrorMessage,
} from '../services/api'
import { daysAheadISO, todayISO } from '../utils/dates'

import { CATALOGS } from '../data/controls'
import { latestForProfile } from '../utils/assessments'
import { useWorkspace } from '../workspace'
import { riskLevel, riskScore } from '../utils/risks'
import LoadError from './LoadError'
import Modal from './Modal'
import { useLoading } from '../utils/useLoading'

// -----------------------------------------
// Labels, styles and date helpers
// -----------------------------------------

const STATUS_OPTIONS: { value: RemediationStatus; label: string }[] = [
  { value: 'todo', label: 'To do' },
  { value: 'in_progress', label: 'In progress' },
  { value: 'blocked', label: 'Blocked' },
  { value: 'done', label: 'Done' },
]

const PRIORITY_OPTIONS: { value: RemediationPriority; label: string }[] = [
  { value: 'high', label: 'High' },
  { value: 'medium', label: 'Medium' },
  { value: 'low', label: 'Low' },
]

const STATUS_STYLES: Record<RemediationStatus, string> = {
  todo: 'text-slate-200',
  in_progress: 'text-blue-300',
  blocked: 'text-red-300',
  done: 'text-emerald-300',
}

const PRIORITY_STYLES: Record<RemediationPriority, string> = {
  high: 'bg-red-500/10 text-red-400 ring-red-500/20',
  medium: 'bg-amber-500/10 text-amber-400 ring-amber-500/20',
  low: 'bg-slate-700/40 text-slate-300 ring-slate-600/40',
}

const PRIORITY_RANK: Record<RemediationPriority, number> = {
  high: 0,
  medium: 1,
  low: 2,
}

function priorityForRisk(risk: Risk): RemediationPriority {
  const level = riskLevel(risk)
  return level === 'critical' ? 'high' : level
}


function addDaysISO(iso: string, days: number) {
  const [year, month, day] = iso.split('-').map(Number)
  const date = new Date(year, month - 1, day + days)
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${date.getFullYear()}-${m}-${d}`
}

function formatDueDate(iso: string) {
  const [year, month, day] = iso.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })
}

function isOpen(action: RemediationAction) {
  return action.status !== 'done'
}

function isOverdue(action: RemediationAction, today: string) {
  return isOpen(action) && !!action.due_date && action.due_date < today
}

// Titles from both checklists, so actions linked to the other one still read well.
const ALL_CONTROLS = Object.values(CATALOGS).flatMap((catalog) => catalog.controls)

function controlTitle(key: string, latest: Map<string, Assessment>) {
  return (
    ALL_CONTROLS.find((control) => control.key === key)?.title ??
    latest.get(key)?.title ??
    key
  )
}

// -----------------------------------------
// Small components
// -----------------------------------------

function SummaryCard({
  label,
  value,
  icon: Icon,
  description,
  tone = 'default',
}: {
  label: string
  value: number
  icon: typeof ShieldAlert
  description: string
  tone?: 'default' | 'alert'
}) {
  const alert = tone === 'alert' && value > 0

  return (
    <div
      className={`rounded-xl border bg-slate-900/70 p-5 ${
        alert ? 'border-red-500/30' : 'border-slate-800'
      }`}
    >
      <div className="flex items-start justify-between">
        <div>
          <p className="text-sm text-slate-400">{label}</p>
          <p
            className={`mt-3 text-3xl font-semibold tracking-tight ${
              alert ? 'text-red-400' : 'text-white'
            }`}
          >
            {value}
          </p>
          <p className="mt-2 text-xs text-slate-400">{description}</p>
        </div>

        <div className="rounded-lg bg-slate-800 p-3">
          <Icon size={20} className={alert ? 'text-red-400' : 'text-slate-300'} />
        </div>
      </div>
    </div>
  )
}

function PriorityBadge({ priority }: { priority: RemediationPriority }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-semibold capitalize ring-1 ring-inset ${PRIORITY_STYLES[priority]}`}
    >
      {priority}
    </span>
  )
}

function DueDate({
  action,
  today,
}: {
  action: RemediationAction
  today: string
}) {
  if (!action.due_date) {
    return <span className="text-sm text-slate-400">No due date</span>
  }

  if (isOverdue(action, today)) {
    return (
      <span className="inline-flex items-center gap-1.5 text-sm font-medium text-red-400">
        <AlertTriangle size={14} />
        {formatDueDate(action.due_date)}
      </span>
    )
  }

  return (
    <span
      className={`text-sm ${
        action.status === 'done' ? 'text-slate-400' : 'text-slate-300'
      }`}
    >
      {formatDueDate(action.due_date)}
    </span>
  )
}

function LinkChips({
  risk,
  controlKey,
  latest,
}: {
  risk: Risk | undefined
  controlKey: string | null
  latest: Map<string, Assessment>
}) {
  if (!risk && !controlKey) return null

  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {risk && (
        <span className="inline-flex max-w-full items-center gap-1 truncate rounded bg-slate-800 px-2 py-0.5 text-xs text-slate-300">
          <ShieldAlert size={12} className="shrink-0" />
          <span className="truncate">{risk.title}</span>
        </span>
      )}
      {controlKey && (
        <span
          className="inline-flex items-center gap-1 rounded bg-slate-800 px-2 py-0.5 text-xs text-slate-300"
          title={controlTitle(controlKey, latest)}
        >
          <ShieldCheck size={12} />
          <span className="font-mono">{controlKey}</span>
        </span>
      )}
    </div>
  )
}

function StatusSelect({
  action,
  onChange,
}: {
  action: RemediationAction
  onChange: (status: RemediationStatus) => void
}) {
  return (
    <select
      value={action.status}
      onChange={(event) => onChange(event.target.value as RemediationStatus)}
      aria-label={`Status for ${action.title}`}
      className={`rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs font-medium outline-none focus:border-blue-500 ${STATUS_STYLES[action.status]}`}
    >
      {STATUS_OPTIONS.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </select>
  )
}

function EditButton({ onClick }: { onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      title="Edit action"
      aria-label="Edit action"
      className="rounded-lg border border-slate-700 p-2 text-slate-400 hover:border-blue-500/50 hover:text-blue-400"
    >
      <Pencil size={15} />
    </button>
  )
}

// -----------------------------------------
// Action form (modal)
// -----------------------------------------

interface FormState {
  title: string
  description: string
  owner: string
  due_date: string
  priority: RemediationPriority
  status: RemediationStatus
  risk_id: string
  control_key: string
}

const emptyForm: FormState = {
  title: '',
  description: '',
  owner: '',
  due_date: '',
  priority: 'medium',
  status: 'todo',
  risk_id: '',
  control_key: '',
}

function formFromAction(action: RemediationAction): FormState {
  return {
    title: action.title,
    description: action.description ?? '',
    owner: action.owner ?? '',
    due_date: action.due_date ?? '',
    priority: action.priority,
    status: action.status,
    risk_id: action.risk_id === null ? '' : String(action.risk_id),
    control_key: action.control_key ?? '',
  }
}

function toPayload(form: FormState): RemediationPayload {
  return {
    title: form.title.trim(),
    description: form.description.trim() || null,
    owner: form.owner.trim() || null,
    due_date: form.due_date || null,
    priority: form.priority,
    status: form.status,
    risk_id: form.risk_id ? Number(form.risk_id) : null,
    control_key: form.control_key || null,
  }
}

type Editing =
  | { mode: 'new'; initial: FormState }
  | { mode: 'edit'; action: RemediationAction }

const inputClass =
  'w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 text-sm text-white outline-none placeholder:text-slate-500 focus:border-blue-500'

function ActionModal({
  editing,
  risks,
  controlOptions,
  saving,
  error,
  onClose,
  onSave,
  onDelete,
}: {
  editing: Editing
  risks: Risk[]
  controlOptions: { key: string; title: string }[]
  saving: boolean
  error: string
  onClose: () => void
  onSave: (form: FormState) => void
  onDelete: (action: RemediationAction) => void
}) {
  const { say } = useWorkspace()
  const [form, setForm] = useState<FormState>(() =>
    editing.mode === 'edit' ? formFromAction(editing.action) : editing.initial,
  )

  function update<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((current) => ({ ...current, [key]: value }))
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    onSave(form)
  }

  // Keep a link visible even if it points to a control outside the list.
  const controls =
    form.control_key &&
    !controlOptions.some((option) => option.key === form.control_key)
      ? [...controlOptions, { key: form.control_key, title: form.control_key }]
      : controlOptions

  return (
    <Modal onClose={onClose} error={error}>
        <div className="flex items-center justify-between border-b border-slate-800 p-6">
          <div>
            <h2 className="text-xl font-semibold text-white">
              {editing.mode === 'edit' ? say('Edit Remediation Action', 'Edit this task') : say('New Remediation Action', 'New task')}
            </h2>
            <p className="mt-1 text-sm text-slate-400">
              A concrete step, who owns it, and when it should be done.
            </p>
          </div>

          <button
            onClick={onClose}
            className="rounded-lg p-2 text-slate-400 transition hover:bg-slate-800 hover:text-white"
            aria-label="Close form"
          >
            <X size={20} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-5 p-6">
          <div>
            <label htmlFor="action-action" className="mb-2 block text-sm font-medium text-slate-300">
              Action
            </label>
            <input
              id="action-action"
              required
              maxLength={200}
              value={form.title}
              onChange={(event) => update('title', event.target.value)}
              placeholder="Example: Turn on MFA for all Microsoft 365 accounts"
              className={inputClass}
            />
          </div>

          <div>
            <label htmlFor="action-details" className="mb-2 block text-sm font-medium text-slate-300">
              Details
            </label>
            <textarea
              id="action-details"
              rows={3}
              value={form.description}
              onChange={(event) => update('description', event.target.value)}
              placeholder="Steps, scope, or what done looks like."
              className={`${inputClass} resize-y`}
            />
          </div>

          <div className="grid gap-5 sm:grid-cols-2">
            <div>
              <label htmlFor="action-owner" className="mb-2 block text-sm font-medium text-slate-300">
                Owner
              </label>
              <input
                id="action-owner"
                maxLength={160}
                value={form.owner}
                onChange={(event) => update('owner', event.target.value)}
                placeholder="Person or provider responsible"
                className={inputClass}
              />
            </div>

            <div>
              <label htmlFor="action-due-date" className="mb-2 block text-sm font-medium text-slate-300">
                Due date
              </label>
              <input
                id="action-due-date"
                type="date"
                value={form.due_date}
                onChange={(event) => update('due_date', event.target.value)}
                className={`${inputClass} [color-scheme:dark]`}
              />
              {/* Offered, never filled in: a date nobody chose would soon be overdue. */}
              <div className="mt-2 flex flex-wrap gap-2">
                {([['In a week', 7], ['In 2 weeks', 14], ['In a month', 30]] as const).map(([label, days]) => (
                  <button
                    key={days}
                    type="button"
                    onClick={() => update('due_date', daysAheadISO(days))}
                    className="rounded-md border border-slate-700 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label htmlFor="action-priority" className="mb-2 block text-sm font-medium text-slate-300">
                Priority
              </label>
              <select
                id="action-priority"
                value={form.priority}
                onChange={(event) =>
                  update('priority', event.target.value as RemediationPriority)
                }
                className={inputClass}
              >
                {PRIORITY_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="action-status" className="mb-2 block text-sm font-medium text-slate-300">
                Status
              </label>
              <select
                id="action-status"
                value={form.status}
                onChange={(event) =>
                  update('status', event.target.value as RemediationStatus)
                }
                className={inputClass}
              >
                {STATUS_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="action-linked-risk" className="mb-2 block text-sm font-medium text-slate-300">
                Linked risk
              </label>
              <select
                id="action-linked-risk"
                value={form.risk_id}
                onChange={(event) => update('risk_id', event.target.value)}
                className={inputClass}
              >
                <option value="">None</option>
                {risks.map((risk) => (
                  <option key={risk.id} value={risk.id}>
                    {risk.title}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="action-linked-control" className="mb-2 block text-sm font-medium text-slate-300">
                {say('Linked control', 'Linked checklist item')}
              </label>
              <select
                id="action-linked-control"
                value={form.control_key}
                onChange={(event) => update('control_key', event.target.value)}
                className={inputClass}
              >
                <option value="">None</option>
                {controls.map((control) => (
                  <option key={control.key} value={control.key}>
                    {control.key}: {control.title}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex flex-col-reverse gap-3 border-t border-slate-800 pt-5 sm:flex-row sm:items-center sm:justify-between">
            <div>
              {editing.mode === 'edit' && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => onDelete(editing.action)}
                  className="inline-flex items-center gap-2 rounded-lg px-3 py-2.5 text-sm text-slate-400 transition hover:bg-red-500/10 hover:text-red-400 disabled:opacity-50"
                >
                  <Trash2 size={15} />
                  Delete action
                </button>
              )}
            </div>

            <div className="flex flex-col-reverse gap-3 sm:flex-row">
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg border border-slate-700 px-5 py-2.5 text-sm font-medium text-slate-300 transition hover:bg-slate-800"
              >
                Cancel
              </button>

              <button
                type="submit"
                disabled={saving}
                className="rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {saving ? 'Saving...' : 'Save Action'}
              </button>
            </div>
          </div>
        </form>
    </Modal>
  )
}

// -----------------------------------------
// Page
// -----------------------------------------

type StatusFilter = 'open' | 'overdue' | 'all' | RemediationStatus

interface Suggestion {
  id: string
  kind: 'risk' | 'control'
  label: string
  title: string
  detail: string
  initial: FormState
}

const SUGGESTIONS_SHOWN = 4

export default function Remediation() {
  const [actions, setActions] = useState<RemediationAction[]>([])
  const [risks, setRisks] = useState<Risk[]>([])
  const [assessments, setAssessments] = useState<Assessment[]>([])
  const loading = useLoading('Unable to load remediation actions.')
  const { attempt, loaded, failed } = loading
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('open')
  const [editing, setEditing] = useState<Editing | null>(null)
  const [showAllSuggestions, setShowAllSuggestions] = useState(false)

  const today = todayISO()

  useEffect(() => {
    let ignore = false

    Promise.all([getRemediationActions(), getRisks(), getAssessments()])
      .then(([actionData, riskData, assessmentData]) => {
        if (ignore) return
        setActions(actionData)
        setRisks(riskData)
        setAssessments(assessmentData)
        loaded()
      })
      .catch((err) => {
        if (ignore) return
        console.error('Unable to load remediation data:', err)
        failed(err)
      })

    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed])

  const { profile, catalog: workspaceCatalog, say } = useWorkspace()
  const latest = useMemo(() => latestForProfile(assessments, profile), [assessments, profile])

  const risksById = useMemo(
    () => new Map(risks.map((risk) => [risk.id, risk])),
    [risks],
  )

  const controlOptions = useMemo(() => {
    const catalog = workspaceCatalog.controls.map(({ key, title }) => ({ key, title }))
    const catalogKeys = new Set(catalog.map((control) => control.key))

    const custom = [...latest.entries()]
      .filter(([key]) => !catalogKeys.has(key))
      .map(([key, assessment]) => ({ key, title: assessment.title }))
      .sort((a, b) => a.key.localeCompare(b.key))

    return [...catalog, ...custom]
  }, [latest, workspaceCatalog])

  const summary = useMemo(() => {
    const weekAhead = addDaysISO(today, 7)
    const open = actions.filter(isOpen)

    return {
      open: open.length,
      overdue: open.filter((action) => isOverdue(action, today)).length,
      dueSoon: open.filter(
        (action) =>
          !!action.due_date &&
          action.due_date >= today &&
          action.due_date <= weekAhead,
      ).length,
      done: actions.length - open.length,
    }
  }, [actions, today])

  // Open risks and failing controls with no remediation action yet.
  const suggestions = useMemo<Suggestion[]>(() => {
    const linkedRisks = new Set(
      actions.map((action) => action.risk_id).filter((id) => id !== null),
    )
    const linkedControls = new Set(
      actions.map((action) => action.control_key).filter(Boolean),
    )

    const riskSuggestions: Suggestion[] = risks
      .filter(
        (risk) =>
          (risk.status === 'open' || risk.status === 'in_progress') &&
          !linkedRisks.has(risk.id),
      )
      .sort((a, b) => riskScore(b) - riskScore(a))
      .map((risk) => {
        const priority = priorityForRisk(risk)
        const plan = risk.action?.trim()

        return {
          id: `risk-${risk.id}`,
          kind: 'risk',
          label: `${priority[0].toUpperCase()}${priority.slice(1)} risk`,
          title: risk.title,
          detail: plan ? `Proposed: ${plan}` : say('No remediation planned yet', 'No fix planned yet'),
          initial: {
            ...emptyForm,
            title: plan
              ? plan.split('\n')[0].slice(0, 200)
              : `Address risk: ${risk.title}`.slice(0, 200),
            description: plan ?? '',
            priority,
            risk_id: String(risk.id),
          },
        }
      })

    const controlSuggestions: Suggestion[] = [...latest.entries()]
      .filter(
        ([key, assessment]) =>
          (assessment.status === 'not_in_place' ||
            assessment.status === 'needs_improvement') &&
          !linkedControls.has(key),
      )
      .sort(([, a], [, b]) =>
        a.status === b.status ? 0 : a.status === 'not_in_place' ? -1 : 1,
      )
      .map(([key, assessment]) => {
        const title = controlTitle(key, latest)
        const missing = assessment.status === 'not_in_place'

        return {
          id: `control-${key}`,
          kind: 'control',
          label: missing ? 'Not in place' : 'Needs improvement',
          title: `${key}: ${title}`,
          detail: assessment.notes?.trim() || say('Control assessment flagged a gap', 'From your checklist'),
          initial: {
            ...emptyForm,
            title: `${missing ? 'Put in place' : 'Improve'}: ${title}`.slice(0, 200),
            description: assessment.notes ?? '',
            priority: missing ? 'high' : 'medium',
            control_key: key,
          },
        }
      })

    return [...riskSuggestions, ...controlSuggestions]
  }, [actions, risks, latest, say])

  const visibleActions = useMemo(() => {
    const query = search.trim().toLowerCase()

    return actions
      .filter((action) => {
        const matchesSearch =
          !query ||
          action.title.toLowerCase().includes(query) ||
          (action.owner ?? '').toLowerCase().includes(query) ||
          (action.description ?? '').toLowerCase().includes(query) ||
          (action.control_key ?? '').toLowerCase().includes(query)

        const matchesStatus =
          statusFilter === 'all' ||
          (statusFilter === 'open' && isOpen(action)) ||
          (statusFilter === 'overdue' && isOverdue(action, today)) ||
          action.status === statusFilter

        return matchesSearch && matchesStatus
      })
      .sort((a, b) => {
        // Open before done; then overdue, earliest due date, priority.
        if (isOpen(a) !== isOpen(b)) return isOpen(a) ? -1 : 1

        if (!isOpen(a)) {
          return (b.completed_at ?? '').localeCompare(a.completed_at ?? '')
        }

        const aDue = a.due_date ?? '9999-12-31'
        const bDue = b.due_date ?? '9999-12-31'
        if (aDue !== bDue) return aDue.localeCompare(bDue)

        return PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority]
      })
  }, [actions, search, statusFilter, today])

  async function handleSave(form: FormState) {
    if (!editing) return

    try {
      setSaving(true)
      setError('')

      const payload = toPayload(form)

      if (editing.mode === 'edit') {
        const saved = await updateRemediationAction(editing.action.id, payload)
        setActions((current) =>
          current.map((item) => (item.id === saved.id ? saved : item)),
        )
      } else {
        const saved = await createRemediationAction(payload)
        setActions((current) => [...current, saved])
      }

      setEditing(null)
    } catch (err) {
      console.error('Unable to save remediation action:', err)
      setError(requestErrorMessage(err, 'Unable to save the action. Check the information and try again.'))
    } finally {
      setSaving(false)
    }
  }

  async function handleStatusChange(
    action: RemediationAction,
    status: RemediationStatus,
  ) {
    try {
      setError('')
      const saved = await updateRemediationAction(action.id, { status })
      setActions((current) =>
        current.map((item) => (item.id === saved.id ? saved : item)),
      )
    } catch (err) {
      console.error('Unable to update remediation action:', err)
      setError(requestErrorMessage(err, 'Unable to update the action status.'))
    }
  }

  async function handleDelete(action: RemediationAction) {
    if (!window.confirm(`Delete "${action.title}"?`)) return

    try {
      setSaving(true)
      setError('')
      await deleteRemediationAction(action.id)
      setActions((current) => current.filter((item) => item.id !== action.id))
      setEditing(null)
    } catch (err) {
      console.error('Unable to delete remediation action:', err)
      setError(requestErrorMessage(err, 'Unable to delete the action.'))
    } finally {
      setSaving(false)
    }
  }

  const shownSuggestions = showAllSuggestions
    ? suggestions
    : suggestions.slice(0, SUGGESTIONS_SHOWN)

  return (
    <div className="space-y-8 text-slate-100">

      {/* Page heading */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2 text-sm text-slate-400">
            <span>Security</span>
            <span>/</span>
            <span className="text-slate-200">{say('Remediation', 'To do')}</span>
          </div>

          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-white">
            {say('Remediation', 'To do')}
          </h1>

          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">
            {say('Turn risks and control gaps into concrete actions with an owner and a due date, and track them to done.', 'Everything you’ve decided to do, who’s doing it and by when.')}
          </p>
        </div>

        {loading.ready && (
          <button
            onClick={() => setEditing({ mode: 'new', initial: emptyForm })}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-700"
          >
            <Plus size={17} />
            {say('New Action', 'New task')}
          </button>
        )}
      </div>

      {/* Error message */}
      {error && !editing && (
        <div className="flex items-center gap-3 rounded-lg border border-red-500/20 bg-red-500/10 p-4 text-sm text-red-300">
          <AlertTriangle size={18} />
          {error}
        </div>
      )}

      <LoadError loading={loading} />

      {!loading.ready && !loading.error && (
        <p role="status" className="rounded-xl border border-slate-800 p-12 text-center text-sm text-slate-400">
          {say('Loading remediation actions...', 'Loading your tasks...')}
        </p>
      )}

      {/* Nothing below shows until it has loaded: zeros would look like the data had gone. */}
      {loading.ready && (
      <>
      {/* Summary cards */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <SummaryCard
          label="Open Actions"
          value={summary.open}
          icon={ListTodo}
          description="To do, in progress, or blocked"
        />

        <SummaryCard
          label="Overdue"
          value={summary.overdue}
          icon={AlertTriangle}
          description="Past their due date"
          tone="alert"
        />

        <SummaryCard
          label="Due This Week"
          value={summary.dueSoon}
          icon={CalendarClock}
          description="Due in the next 7 days"
        />

        <SummaryCard
          label="Completed"
          value={summary.done}
          icon={CheckCircle2}
          description="Marked done"
        />
      </div>

      {/* Suggestions */}
      {suggestions.length > 0 && (
        <section className="rounded-xl border border-amber-500/20 bg-amber-500/[0.03]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-500/10 px-5 py-4">
            <div>
              <h2 className="font-semibold text-white">Needs a plan</h2>
              <p className="mt-1 text-sm text-slate-400">
                {suggestions.length} open{' '}
                {suggestions.length === 1 ? 'item has' : 'items have'} no
                {say('remediation action yet.', 'plan yet.')}
              </p>
            </div>
          </div>

          <ul className="divide-y divide-slate-800/70">
            {shownSuggestions.map((suggestion) => (
              <li
                key={suggestion.id}
                className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center"
              >
                <div className="rounded-lg bg-slate-800 p-2 text-slate-400">
                  {suggestion.kind === 'risk' ? (
                    <ShieldAlert size={17} />
                  ) : (
                    <ShieldCheck size={17} />
                  )}
                </div>

                <div className="min-w-0 flex-1">
                  <p className="text-xs text-amber-400">{suggestion.label}</p>
                  <p className="mt-0.5 font-medium text-white">
                    {suggestion.title}
                  </p>
                  <p className="mt-0.5 line-clamp-1 text-sm text-slate-400">
                    {suggestion.detail}
                  </p>
                </div>

                <button
                  onClick={() =>
                    setEditing({ mode: 'new', initial: suggestion.initial })
                  }
                  className="inline-flex shrink-0 items-center justify-center gap-2 rounded-lg border border-slate-700 px-4 py-2 text-sm font-semibold text-slate-200 transition hover:bg-slate-800"
                >
                  <Plus size={15} />
                  Create action
                </button>
              </li>
            ))}
          </ul>

          {suggestions.length > SUGGESTIONS_SHOWN && (
            <button
              onClick={() => setShowAllSuggestions((current) => !current)}
              className="w-full border-t border-slate-800/70 px-5 py-3 text-left text-sm font-medium text-blue-400 hover:text-blue-300"
            >
              {showAllSuggestions
                ? 'Show fewer'
                : `Show all ${suggestions.length}`}
            </button>
          )}
        </section>
      )}

      {/* Actions */}
      <section className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/70">

        <div className="flex flex-col gap-4 border-b border-slate-800 p-5 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h2 className="font-semibold text-white">Actions</h2>
            <p className="mt-1 text-sm text-slate-400">
              {visibleActions.length} of {actions.length} actions displayed
            </p>
          </div>

          <div className="flex flex-col gap-3 sm:flex-row">
            <div className="relative">
              <Search
                size={17}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
              />
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search actions or owners..."
                aria-label="Search actions or owners"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 py-2.5 pl-10 pr-3 text-sm text-white outline-none placeholder:text-slate-500 focus:border-blue-500 sm:w-64"
              />
            </div>

            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(event) =>
                setStatusFilter(event.target.value as StatusFilter)
              }
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-200 outline-none focus:border-blue-500"
            >
              <option value="open">Open</option>
              <option value="overdue">Overdue</option>
              <option value="all">All actions</option>
              {STATUS_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>

            <button
              onClick={loading.reload}
              disabled={loading.busy}
              title="Refresh actions"
              className="inline-flex items-center justify-center rounded-lg border border-slate-700 px-3 py-2.5 text-slate-300 transition hover:bg-slate-800 disabled:opacity-50"
            >
              <RefreshCw size={17} className={loading.busy ? 'animate-spin' : ''} />
            </button>
          </div>
        </div>

        {visibleActions.length === 0 ? (
          <div className="flex flex-col items-center px-6 py-16 text-center">
            <div className="rounded-full bg-slate-800 p-4">
              <Wrench size={25} className="text-slate-400" />
            </div>

            <h3 className="mt-4 font-semibold text-white">
              {actions.length === 0 ? say('No remediation actions yet', 'No tasks yet') : 'No actions match'}
            </h3>

            <p className="mt-2 max-w-sm text-sm text-slate-400">
              {actions.length === 0
                ? say('Create an action', 'Add a task') + ', or start from an item under "Needs a plan".'
                : 'Adjust your search or status filter.'}
            </p>
          </div>
        ) : (
          <>
          {/* Phone layout */}
          <ul className="divide-y divide-slate-800 md:hidden">
            {visibleActions.map((action) => {
              const risk =
                action.risk_id !== null ? risksById.get(action.risk_id) : undefined
              const done = action.status === 'done'

              return (
                <li key={action.id} className={`space-y-3 p-4 ${done ? 'opacity-60' : ''}`}>
                  <div>
                    <p
                      className={`font-medium ${
                        done ? 'text-slate-300 line-through decoration-slate-600' : 'text-white'
                      }`}
                    >
                      {action.title}
                    </p>
                    <LinkChips risk={risk} controlKey={action.control_key} latest={latest} />
                  </div>

                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                    <span className="text-slate-300">
                      {action.owner || (
                        <span className="text-amber-400/80">Unassigned</span>
                      )}
                    </span>
                    <DueDate action={action} today={today} />
                    <PriorityBadge priority={action.priority} />
                  </div>

                  <div className="flex items-center gap-2">
                    <StatusSelect
                      action={action}
                      onChange={(status) => void handleStatusChange(action, status)}
                    />
                    <EditButton onClick={() => setEditing({ mode: 'edit', action })} />
                  </div>
                </li>
              )
            })}
          </ul>

          {/* Table layout */}
          <div className="hidden overflow-x-auto md:block">
            <table className="w-full min-w-[860px] text-left">
              <thead className="bg-slate-950/70 text-xs uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="px-5 py-4 font-medium">Action</th>
                  <th className="px-5 py-4 font-medium">Owner</th>
                  <th className="px-5 py-4 font-medium">Due</th>
                  <th className="px-5 py-4 font-medium">Priority</th>
                  <th className="px-5 py-4 font-medium">Status</th>
                  <th className="px-5 py-4" />
                </tr>
              </thead>

              <tbody className="divide-y divide-slate-800">
                {visibleActions.map((action) => {
                  const risk =
                    action.risk_id !== null ? risksById.get(action.risk_id) : undefined
                  const done = action.status === 'done'

                  return (
                    <tr
                      key={action.id}
                      className={`transition hover:bg-slate-800/30 ${
                        done ? 'opacity-60' : ''
                      }`}
                    >
                      <td className="max-w-md px-5 py-4">
                        <p
                          className={`font-medium ${
                            done ? 'text-slate-300 line-through decoration-slate-600' : 'text-white'
                          }`}
                        >
                          {action.title}
                        </p>

                        {action.description && (
                          <p className="mt-1 line-clamp-1 text-sm text-slate-400">
                            {action.description}
                          </p>
                        )}

                        <LinkChips
                          risk={risk}
                          controlKey={action.control_key}
                          latest={latest}
                        />
                      </td>

                      <td className="px-5 py-4 text-sm text-slate-300">
                        {action.owner || (
                          <span className="text-amber-400/80">Unassigned</span>
                        )}
                      </td>

                      <td className="whitespace-nowrap px-5 py-4">
                        <DueDate action={action} today={today} />
                      </td>

                      <td className="px-5 py-4">
                        <PriorityBadge priority={action.priority} />
                      </td>

                      <td className="px-5 py-4">
                        <StatusSelect
                          action={action}
                          onChange={(status) => void handleStatusChange(action, status)}
                        />
                      </td>

                      <td className="px-5 py-4 text-right">
                        <EditButton
                          onClick={() => setEditing({ mode: 'edit', action })}
                        />
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          </>
        )}
      </section>
      </>
      )}

      {editing && (
        <ActionModal
          key={editing.mode === 'edit' ? `edit-${editing.action.id}` : 'new'}
          editing={editing}
          risks={risks}
          controlOptions={controlOptions}
          saving={saving}
          error={error}
          onClose={() => {
            if (!saving) setEditing(null)
          }}
          onSave={(form) => void handleSave(form)}
          onDelete={(action) => void handleDelete(action)}
        />
      )}
    </div>
  )
}
