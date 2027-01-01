import {
  useEffect,
  useMemo,
  useState,
  type FormEvent,
} from 'react'

import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  FileSearch,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react'

import {
  createAssessment,
  deleteAssessment,
  getAssessments,
  getUsers,
  updateAssessment,
  type Assessment,
  type AssessmentStatus,
  type EvidenceStatus,
  type User,
  requestErrorMessage,
} from '../services/api'

import {
  CATALOGS,
  CHECK_UP_DAYS,
  CHECK_UP_KEYS,
  CUSTOM_CATEGORY,
  categoryForKey,
  type Catalog,
  type WorkspaceProfile,
} from '../data/controls'

import { latestForProfile } from '../utils/assessments'
import { useWorkspace, type Say, type Wording } from '../workspace'
import LoadError from './LoadError'
import AskSomeone from './AskSomeone'
import CheckUp from './CheckUp'
import ShowMeHow from './ShowMeHow'
import { useLoading } from '../utils/useLoading'

// -----------------------------------------
// Labels and styles
// -----------------------------------------

const STATUS_OPTIONS: {
  value: AssessmentStatus
  label: string
  description: string
}[] = [
  {
    value: 'in_place',
    label: 'In place',
    description: 'Fully implemented across the business',
  },
  {
    value: 'needs_improvement',
    label: 'Needs improvement',
    description: 'Partly in place or applied inconsistently',
  },
  {
    value: 'not_in_place',
    label: 'Not in place',
    description: 'Not implemented yet',
  },
  {
    value: 'not_applicable',
    label: 'Not applicable',
    description: 'Does not apply to this business',
  },
  {
    value: 'not_assessed',
    label: 'Not assessed',
    description: 'Not reviewed yet',
  },
]

const EVIDENCE_OPTIONS: {
  value: EvidenceStatus
  label: string
  description: string
}[] = [
  {
    value: 'not_provided',
    label: 'Not provided',
    description: 'No evidence collected yet',
  },
  {
    value: 'customer_reported',
    label: 'Self-reported',
    description: 'Stated by the business, not verified',
  },
  {
    value: 'reviewed',
    label: 'Reviewed',
    description: 'Someone has looked at supporting evidence',
  },
]

const STATUS_STYLES: Record<AssessmentStatus, string> = {
  in_place: 'bg-emerald-500/10 text-emerald-400',
  needs_improvement: 'bg-amber-500/10 text-amber-400',
  not_in_place: 'bg-red-500/10 text-red-400',
  not_applicable: 'bg-slate-700/60 text-slate-300',
  not_assessed: 'bg-slate-800 text-slate-400',
}

const EVIDENCE_STYLES: Record<EvidenceStatus, string> = {
  reviewed: 'bg-blue-500/10 text-blue-400 ring-blue-500/20',
  customer_reported: 'bg-slate-700/40 text-slate-300 ring-slate-600/40',
  not_provided: 'bg-transparent text-slate-400 ring-slate-700',
}

function statusLabel(status: AssessmentStatus, say: Say) {
  if (status === 'not_assessed') return say('Not assessed', 'Not answered')
  return STATUS_OPTIONS.find((option) => option.value === status)?.label ?? status
}

function evidenceLabel(evidence: EvidenceStatus) {
  return (
    EVIDENCE_OPTIONS.find((option) => option.value === evidence)?.label ??
    evidence
  )
}

function needsAttention(status: AssessmentStatus) {
  return status === 'needs_improvement' || status === 'not_in_place'
}

function formatDate(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'

  return date.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

// -----------------------------------------
// Rows: catalog controls joined to their latest assessment
// -----------------------------------------

interface ControlRow {
  key: string
  title: string
  guidance: string
  category: string
  custom: boolean
  assessment: Assessment | null
}

function currentStatus(row: ControlRow): AssessmentStatus {
  return row.assessment?.status ?? 'not_assessed'
}

function buildRows(assessments: Assessment[], profile: WorkspaceProfile): ControlRow[] {
  const catalog = CATALOGS[profile]
  const latest = latestForProfile(assessments, profile)
  const catalogKeys = new Set(catalog.controls.map((control) => control.key))

  const catalogRows: ControlRow[] = catalog.controls.map((control) => ({
    ...control,
    category: categoryForKey(control.key, catalog),
    custom: false,
    assessment: latest.get(control.key) ?? null,
  }))

  const customRows: ControlRow[] = [...latest.entries()]
    .filter(([key]) => !catalogKeys.has(key))
    .map(([key, assessment]) => ({
      key,
      title: assessment.title,
      guidance: '',
      category: categoryForKey(key, catalog),
      custom: true,
      assessment,
    }))
    .sort((a, b) => a.key.localeCompare(b.key))

  return [...catalogRows, ...customRows]
}

function categoryOrder(catalog: Catalog) {
  return [...catalog.categories.map((category) => category.name), CUSTOM_CATEGORY]
}

/** The heading for items people added themselves. */
function categoryLabel(category: string, say: Say) {
  return category === CUSTOM_CATEGORY ? say(CUSTOM_CATEGORY, 'Your own items') : category
}

/** Option descriptions that depend on who the workspace is for. */
function describe(value: string, fallback: string, wording: Wording) {
  if (value === 'in_place') return wording.inPlace
  if (value === 'not_applicable') return wording.notApplicable
  if (value === 'customer_reported') return wording.selfReported
  if (value === 'not_provided') return wording.notChecked
  if (value === 'reviewed') return wording.reviewed
  return fallback
}

type StatusFilter = 'all' | 'attention' | AssessmentStatus

// -----------------------------------------
// Small components
// -----------------------------------------

function StatusBadge({ status }: { status: AssessmentStatus }) {
  const { say } = useWorkspace()
  return (
    <span
      className={`inline-flex items-center whitespace-nowrap rounded-full px-3 py-1 text-xs font-medium ${STATUS_STYLES[status]}`}
    >
      {statusLabel(status, say)}
    </span>
  )
}

function EvidenceBadge({ evidence }: { evidence: EvidenceStatus }) {
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-1 text-xs ring-1 ring-inset ${EVIDENCE_STYLES[evidence]}`}
    >
      {evidence === 'reviewed' && <FileSearch size={12} />}
      {evidenceLabel(evidence)}
    </span>
  )
}

function SummaryCard({
  label,
  value,
  icon: Icon,
  description,
}: {
  label: string
  value: string | number
  icon: typeof ShieldCheck
  description: string
}) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-sm text-slate-400">{label}</p>
          <p className="mt-3 text-3xl font-semibold tracking-tight text-white">
            {value}
          </p>
          <p className="mt-2 text-xs text-slate-400">{description}</p>
        </div>

        <div className="rounded-lg bg-slate-800 p-3">
          <Icon size={20} className="text-slate-300" />
        </div>
      </div>
    </div>
  )
}

// -----------------------------------------
// Assessment form (modal)
// -----------------------------------------

interface FormState {
  control_key: string
  title: string
  /** Null until someone chooses: an answer is never chosen for them. */
  status: AssessmentStatus | null
  evidence_status: EvidenceStatus
  notes: string
}

type Answered = FormState & { status: AssessmentStatus }

type Editing =
  | { mode: 'catalog'; row: ControlRow }
  | { mode: 'custom' }

function initialForm(editing: Editing): FormState {
  if (editing.mode === 'custom') {
    return {
      control_key: '',
      title: '',
      status: null,
      evidence_status: 'customer_reported',
      notes: '',
    }
  }

  const { row } = editing

  return {
    control_key: row.key,
    title: row.title,
    status: row.assessment?.status ?? null,
    evidence_status: row.assessment?.evidence_status ?? 'customer_reported',
    notes: row.assessment?.notes ?? '',
  }
}

const CONTROL_KEY_PATTERN = /^[A-Z]{2,10}-\d{1,4}$/

function AssessmentModal({
  editing,
  existingKeys,
  saving,
  onClose,
  onSave,
  onClear,
}: {
  editing: Editing
  existingKeys: Set<string>
  saving: boolean
  onClose: () => void
  onSave: (form: Answered) => void
  onClear: (row: ControlRow) => void
}) {
  const [form, setForm] = useState<FormState>(() => initialForm(editing))
  const [formError, setFormError] = useState('')
  const { wording, say } = useWorkspace()

  const row = editing.mode === 'catalog' ? editing.row : null
  const isCustomNew = editing.mode === 'custom'

  function update<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((current) => ({ ...current, [key]: value }))
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    const { status } = form
    if (!status) return // the browser asks for one first, because the choices are required

    if (isCustomNew) {
      const key = form.control_key.trim().toUpperCase()

      if (!CONTROL_KEY_PATTERN.test(key)) {
        setFormError(say('Use a control ID like "HR-01": letters, a dash, then numbers.', 'Use a code like "HOME-01": letters, a dash, then numbers.'))
        return
      }

      if (existingKeys.has(key)) {
        setFormError(`${key} already exists. Pick it from the list to update it.`)
        return
      }

      if (!form.title.trim()) {
        setFormError(say('Enter a control title.', 'Say what should be true.'))
        return
      }

      onSave({ ...form, status, control_key: key, title: form.title.trim() })
      return
    }

    onSave({ ...form, status })
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto bg-black/70 p-4 backdrop-blur-sm">
      <div className="my-auto w-full max-w-2xl rounded-2xl border border-slate-700 bg-slate-900 shadow-2xl">

        <div className="flex items-start justify-between gap-4 border-b border-slate-800 p-6">
          <div>
            {row ? (
              <>
                <p className="font-mono text-xs text-slate-400">
                  {row.key} · {categoryLabel(row.category, say)}
                </p>
                <h2 className="mt-1 text-xl font-semibold text-white">
                  {row.title}
                </h2>
                {row.guidance && (
                  <p className="mt-2 text-sm leading-6 text-slate-400">
                    {row.guidance}
                  </p>
                )}
              </>
            ) : (
              <>
                <h2 className="text-xl font-semibold text-white">
                  {say('Add a Custom Control', 'Add your own item')}
                </h2>
                <p className="mt-1 text-sm text-slate-400">
                  Track a practice that isn't in the baseline questionnaire.
                </p>
              </>
            )}
          </div>

          <button
            onClick={onClose}
            className="rounded-lg p-2 text-slate-400 transition hover:bg-slate-800 hover:text-white"
            aria-label="Close form"
          >
            <X size={20} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-6 p-6">

          {formError && (
            <div className="flex items-center gap-3 rounded-lg border border-red-500/20 bg-red-500/10 p-3 text-sm text-red-300">
              <AlertTriangle size={16} />
              {formError}
            </div>
          )}

          {isCustomNew && (
            <div className="grid gap-5 sm:grid-cols-[10rem_1fr]">
              <div>
                <label htmlFor="assessment-control-id" className="mb-2 block text-sm font-medium text-slate-300">
                  {say('Control ID', 'A short code for it')}
                </label>
                <input
                  id="assessment-control-id"
                  required
                  maxLength={40}
                  value={form.control_key}
                  onChange={(event) =>
                    update('control_key', event.target.value.toUpperCase())
                  }
                  placeholder="HR-01"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 font-mono text-sm text-white outline-none placeholder:text-slate-500 focus:border-blue-500"
                />
              </div>

              <div>
                <label htmlFor="assessment-control-title" className="mb-2 block text-sm font-medium text-slate-300">
                  {say('Control title', 'What should be true?')}
                </label>
                <input
                  id="assessment-control-title"
                  required
                  maxLength={200}
                  value={form.title}
                  onChange={(event) => update('title', event.target.value)}
                  placeholder={wording.customControlPlaceholder}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 text-sm text-white outline-none placeholder:text-slate-500 focus:border-blue-500"
                />
              </div>
            </div>
          )}

          <fieldset>
            <legend className="mb-3 text-sm font-medium text-slate-300">
              {say('Is this control in place?', 'Is this done?')}
            </legend>

            <div className="grid gap-2 sm:grid-cols-2">
              {STATUS_OPTIONS.map((option) => {
                const selected = form.status === option.value

                return (
                  <label
                    key={option.value}
                    className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition ${
                      selected
                        ? 'border-blue-500 bg-blue-500/10'
                        : 'border-slate-700 hover:border-slate-600 hover:bg-slate-800/50'
                    }`}
                  >
                    <input
                      type="radio"
                      name="status"
                      required
                      value={option.value}
                      checked={selected}
                      onChange={() => update('status', option.value)}
                      className="mt-1 accent-blue-500"
                    />
                    <span>
                      <span className="block text-sm font-medium text-white">
                        {statusLabel(option.value, say)}
                      </span>
                      <span className="block text-xs text-slate-400">
                        {describe(option.value, option.description, wording)}
                      </span>
                    </span>
                  </label>
                )
              })}
            </div>
          </fieldset>

          <div>
            <label htmlFor="assessment-evidence-status" className="mb-2 block text-sm font-medium text-slate-300">
              {say('Evidence status', 'How do you know?')}
            </label>

            <select
              id="assessment-evidence-status"
              value={form.evidence_status}
              onChange={(event) =>
                update('evidence_status', event.target.value as EvidenceStatus)
              }
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 text-sm text-white outline-none focus:border-blue-500"
            >
              {EVIDENCE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}: {describe(option.value, option.description, wording)}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="assessment-notes" className="mb-2 block text-sm font-medium text-slate-300">
              Notes
            </label>

            <textarea
              id="assessment-notes"
              rows={3}
              value={form.notes}
              onChange={(event) => update('notes', event.target.value)}
              placeholder={say("What was checked, where the evidence lives, or what still needs to happen. Don't paste passwords or secrets.", "What you checked, or what still needs to happen. Don't paste passwords or secrets.")}
              className="w-full resize-y rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 text-sm text-white outline-none placeholder:text-slate-500 focus:border-blue-500"
            />
          </div>

          <div className="flex flex-col-reverse gap-3 border-t border-slate-800 pt-5 sm:flex-row sm:items-center sm:justify-between">
            <div>
              {row?.assessment && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => onClear(row)}
                  className="inline-flex items-center gap-2 rounded-lg px-3 py-2.5 text-sm text-slate-400 transition hover:bg-red-500/10 hover:text-red-400 disabled:opacity-50"
                >
                  <Trash2 size={15} />
                  {row.custom ? say('Delete control', 'Delete item') : say('Clear assessment', 'Clear answer')}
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
                {saving ? 'Saving...' : say('Save Assessment', 'Save answer')}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  )
}

// -----------------------------------------
// Page
// -----------------------------------------

export default function SecurityAssessments({ user }: { user: User }) {
  // Who an owner can ask. If it can't be loaded, the button just isn't there.
  const [people, setPeople] = useState<User[]>([])
  useEffect(() => {
    if (user.role !== 'owner') return
    let ignore = false
    getUsers()
      .then((all) => !ignore && setPeople(all.filter((one) => one.is_active && one.id !== user.id)))
      .catch(() => {})
    return () => {
      ignore = true
    }
  }, [user.id, user.role])

  const [assessments, setAssessments] = useState<Assessment[]>([])
  const loading = useLoading('Unable to load assessments.')
  const { attempt, loaded, failed } = loading
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [categoryFilter, setCategoryFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all')
  const [editing, setEditing] = useState<Editing | null>(null)

  useEffect(() => {
    let ignore = false

    getAssessments()
      .then((data) => {
        if (ignore) return
        setAssessments(data)
        loaded()
      })
      .catch((err) => {
        if (ignore) return
        console.error('Unable to load assessments:', err)
        failed(err)
      })

    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed])

  const { profile, catalog, say } = useWorkspace()
  const rows = useMemo(() => buildRows(assessments, profile), [assessments, profile])
  const categories = useMemo(() => categoryOrder(catalog), [catalog])

  // Keys in use, including the other checklist's: a custom control with one
  // of those keys would be hidden as part of that checklist.
  const existingKeys = useMemo(
    () =>
      new Set([
        ...rows.map((row) => row.key),
        ...Object.values(CATALOGS).flatMap((other) => other.controls.map((control) => control.key)),
      ]),
    [rows],
  )

  const summary = useMemo(() => {
    const total = rows.length
    const assessed = rows.filter((row) => currentStatus(row) !== 'not_assessed')
    const inPlace = rows.filter((row) => currentStatus(row) === 'in_place').length
    const attention = rows.filter((row) => needsAttention(currentStatus(row))).length
    const reviewed = assessed.filter(
      (row) => row.assessment?.evidence_status === 'reviewed',
    ).length

    return {
      total,
      assessed: assessed.length,
      inPlace,
      attention,
      reviewed,
      percent: total ? Math.round((assessed.length / total) * 100) : 0,
    }
  }, [rows])

  const groups = useMemo(() => {
    const query = search.trim().toLowerCase()

    const visible = rows.filter((row) => {
      const status = currentStatus(row)

      const matchesSearch =
        !query ||
        row.key.toLowerCase().includes(query) ||
        row.title.toLowerCase().includes(query) ||
        row.guidance.toLowerCase().includes(query) ||
        (row.assessment?.notes ?? '').toLowerCase().includes(query)

      const matchesCategory =
        categoryFilter === 'all' || row.category === categoryFilter

      const matchesStatus =
        statusFilter === 'all' ||
        (statusFilter === 'attention'
          ? needsAttention(status)
          : status === statusFilter)

      return matchesSearch && matchesCategory && matchesStatus
    })

    return categories.map((category) => {
      const all = rows.filter((row) => row.category === category)

      return {
        category,
        rows: visible.filter((row) => row.category === category),
        assessed: all.filter((row) => currentStatus(row) !== 'not_assessed').length,
        total: all.length,
      }
    }).filter((group) => group.rows.length > 0)
  }, [rows, search, categoryFilter, statusFilter, categories])

  // The check-up: answers that go out of date by themselves, and haven't been looked at for a while.
  const [checkingUp, setCheckingUp] = useState(false)
  const [now] = useState(() => Date.now())
  const due = rows.flatMap((row) => {
    const { assessment } = row
    if (!assessment || !CHECK_UP_KEYS.includes(row.key) || ['not_assessed', 'not_applicable'].includes(assessment.status)) return []
    return Math.floor((now - new Date(assessment.assessed_at).getTime()) / 86_400_000) > CHECK_UP_DAYS ? [{ ...row, assessment }] : []
  })

  const visibleCount = groups.reduce((sum, group) => sum + group.rows.length, 0)

  async function handleSave(form: Answered) {
    if (!editing) return

    const existing = editing.mode === 'catalog' ? editing.row.assessment : null

    try {
      setSaving(true)
      setError('')

      const notes = form.notes.trim() || null

      const saved = existing
        ? await updateAssessment(existing.id, {
            status: form.status,
            evidence_status: form.evidence_status,
            notes,
          })
        : await createAssessment({
            control_key: form.control_key,
            title: form.title,
            status: form.status,
            evidence_status: form.evidence_status,
            notes,
          })

      setAssessments((current) =>
        existing
          ? current.map((item) => (item.id === saved.id ? saved : item))
          : [...current, saved],
      )

      setEditing(null)
    } catch (err) {
      console.error('Unable to save assessment:', err)
      setError(requestErrorMessage(err, 'Unable to save the assessment. Check the information and try again.'))
    } finally {
      setSaving(false)
    }
  }

  async function handleClear(row: ControlRow) {
    const message = row.custom
      ? `Delete custom control ${row.key}? This removes its answer, evidence status and notes, and can't be undone.`
      : `Clear the assessment for ${row.key}? This removes your answer, evidence status and notes, and can't be undone. It will show as not assessed.`

    if (!window.confirm(message)) return

    // Delete every record for this control, so an older duplicate does not
    // take its place.
    const ids = assessments
      .filter((item) => item.control_key.toUpperCase() === row.key)
      .map((item) => item.id)

    try {
      setSaving(true)
      setError('')

      await Promise.all(ids.map((id) => deleteAssessment(id)))

      setAssessments((current) =>
        current.filter((item) => !ids.includes(item.id)),
      )
      setEditing(null)
    } catch (err) {
      console.error('Unable to clear assessment:', err)
      setError(requestErrorMessage(err, 'Unable to clear the assessment.'))
      loading.reload()
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-8 text-slate-100">

      {/* Page heading */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2 text-sm text-slate-400">
            <span>Security</span>
            <span>/</span>
            <span className="text-slate-200">{say('Security Assessments', 'Checklist')}</span>
          </div>

          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-white">
            {say('Security Assessments', 'Checklist')}
          </h1>

          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">
            {say('Work through the baseline controls, record whether each one is in place, and note what evidence supports the answer.', 'Go through the list at your own pace, and say which of these you already do.')}
          </p>
        </div>

        {loading.ready && (
          <button
            onClick={() => setEditing({ mode: 'custom' })}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-slate-700 px-4 py-2.5 text-sm font-semibold text-slate-200 transition hover:bg-slate-800"
          >
            <Plus size={17} />
            {say('Custom Control', 'Add your own item')}
          </button>
        )}
      </div>

      {checkingUp ? (
        <CheckUp
          items={due}
          label={(status) => statusLabel(status, say)}
          onSaved={(saved) => setAssessments((current) => current.map((item) => (item.id === saved.id ? saved : item)))}
          onClose={() => setCheckingUp(false)}
        />
      ) : due.length > 0 && (
        <div className="flex flex-col gap-4 rounded-xl border border-cyan-300/30 bg-cyan-500/5 p-5 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="font-semibold text-white">Time for a 10-minute check-up</h2>
            <p className="mt-1 text-sm leading-6 text-slate-300">
              {due.length === 1 ? 'One answer is' : `${due.length} answers are`} over 3 months old and may have changed. One question at a time, and you can stop at any point.
            </p>
          </div>
          <button type="button" onClick={() => setCheckingUp(true)} className="min-h-11 shrink-0 rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-700">
            Start the check-up
          </button>
        </div>
      )}

      {/* Error message */}
      {error && (
        <div className="flex items-center gap-3 rounded-lg border border-red-500/20 bg-red-500/10 p-4 text-sm text-red-300">
          <AlertTriangle size={18} />
          {error}
        </div>
      )}

      <LoadError loading={loading} />

      {!loading.ready && !loading.error && (
        <p role="status" className="rounded-xl border border-slate-800 p-12 text-center text-sm text-slate-400">
          {say('Loading assessments...', 'Loading your checklist...')}
        </p>
      )}

      {/* Nothing below shows until it has loaded: zeros would look like the data had gone. */}
      {loading.ready && (
      <>
      {/* Progress */}
      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <p className="text-sm text-slate-400">Questionnaire progress</p>
            <p className="mt-1 text-lg font-semibold text-white">
              {summary.assessed} of {summary.total} {say('controls assessed', 'answered')}
            </p>
          </div>
          <p className="text-2xl font-semibold tabular-nums text-white">
            {summary.percent}%
          </p>
        </div>

        <div
          className="mt-4 h-2 overflow-hidden rounded-full bg-slate-800"
          role="progressbar"
          aria-valuenow={summary.percent}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label={say('Controls assessed', 'Questions answered')}
        >
          <div
            className="h-full rounded-full bg-blue-500 transition-all"
            style={{ width: `${summary.percent}%` }}
          />
        </div>
      </section>

      {/* Summary cards */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <SummaryCard
          label="In Place"
          value={summary.inPlace}
          icon={CheckCircle2}
          description={say('Controls fully implemented', 'Done')}
        />

        <SummaryCard
          label="Needs Attention"
          value={summary.attention}
          icon={AlertTriangle}
          description="Needs improvement or not in place"
        />

        <SummaryCard
          label={say('Not Assessed', 'Not answered')}
          value={summary.total - summary.assessed}
          icon={ClipboardCheck}
          description="Still to be answered"
        />

        <SummaryCard
          label={say('Evidence Reviewed', 'Checked by someone')}
          value={`${summary.reviewed}/${summary.assessed}`}
          icon={FileSearch}
          description={say('Assessed controls with reviewed evidence', 'Answers that someone looked at')}
        />
      </div>

      {/* Controls */}
      <section className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/70">

        <div className="flex flex-col gap-4 border-b border-slate-800 p-5 xl:flex-row xl:items-center xl:justify-between">
          <div>
            <h2 className="font-semibold text-white">{say('Controls', 'Your checklist')}</h2>
            <p className="mt-1 text-sm text-slate-400">
              {visibleCount} of {rows.length} {say('controls displayed', 'shown')}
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
                placeholder={say('Search controls...', 'Search the checklist...')}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 py-2.5 pl-10 pr-3 text-sm text-white outline-none placeholder:text-slate-500 focus:border-blue-500 sm:w-56"
              />
            </div>

            <select
              aria-label="Filter by category"
              value={categoryFilter}
              onChange={(event) => setCategoryFilter(event.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-200 outline-none focus:border-blue-500"
            >
              <option value="all">All categories</option>
              {categories.map((category) => (
                <option key={category} value={category}>
                  {categoryLabel(category, say)}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(event) =>
                setStatusFilter(event.target.value as StatusFilter)
              }
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-200 outline-none focus:border-blue-500"
            >
              <option value="all">All statuses</option>
              <option value="attention">Needs attention</option>
              {STATUS_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {statusLabel(option.value, say)}
                </option>
              ))}
            </select>

            <button
              onClick={loading.reload}
              disabled={loading.busy}
              title={say('Refresh assessments', 'Refresh')}
              className="inline-flex items-center justify-center rounded-lg border border-slate-700 px-3 py-2.5 text-slate-300 transition hover:bg-slate-800 disabled:opacity-50"
            >
              <RefreshCw
                size={17}
                className={loading.busy ? 'animate-spin' : ''}
              />
            </button>
          </div>
        </div>

        {groups.length === 0 ? (
          <div className="flex flex-col items-center px-6 py-16 text-center">
            <div className="rounded-full bg-slate-800 p-4">
              <ShieldCheck size={25} className="text-slate-400" />
            </div>

            <h3 className="mt-4 font-semibold text-white">
              {say('No controls match', 'Nothing matches')}
            </h3>

            <p className="mt-2 max-w-sm text-sm text-slate-400">
              {say('Adjust your search or filters to see more controls.', 'Change your search or filters to see more.')}
            </p>
          </div>
        ) : (
          <div className="divide-y divide-slate-800">
            {groups.map((group) => (
              <div key={group.category}>
                <div className="flex items-center justify-between bg-slate-950/50 px-5 py-3">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    {categoryLabel(group.category, say)}
                  </h3>
                  <span className="text-xs tabular-nums text-slate-400">
                    {group.assessed}/{group.total} {say('assessed', 'answered')}
                  </span>
                </div>

                <ul className="divide-y divide-slate-800/70">
                  {group.rows.map((row) => {
                    const status = currentStatus(row)

                    return (
                      <li
                        key={row.key}
                        className="flex flex-col gap-4 px-5 py-4 transition hover:bg-slate-800/30 lg:flex-row lg:items-center"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs text-slate-400">
                              {row.key}
                            </span>
                            {row.custom && (
                              <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-slate-400">
                                Custom
                              </span>
                            )}
                          </div>

                          <p className="mt-1 font-medium text-white">
                            {row.title}
                          </p>

                          {row.assessment?.notes ? (
                            <p className="mt-1 line-clamp-2 text-sm text-slate-400">
                              {row.assessment.notes}
                            </p>
                          ) : row.guidance ? (
                            <p className="mt-1 line-clamp-2 text-sm text-slate-400">
                              {row.guidance}
                            </p>
                          ) : null}
                          <ShowMeHow controlKey={row.key} title={row.title} />
                          <AskSomeone title={row.title} me={user} people={people} key={people.length} />
                        </div>

                        <div className="flex flex-wrap items-center gap-2 lg:w-[22rem] lg:flex-nowrap lg:justify-end">
                          <StatusBadge status={status} />

                          {row.assessment && status !== 'not_assessed' && (
                            <EvidenceBadge
                              evidence={row.assessment.evidence_status}
                            />
                          )}

                          {row.assessment && (
                            <span className="whitespace-nowrap text-xs text-slate-400">
                              {formatDate(row.assessment.assessed_at)}
                            </span>
                          )}
                        </div>

                        <button
                          onClick={() => setEditing({ mode: 'catalog', row })}
                          className={`shrink-0 rounded-lg px-4 py-2 text-sm font-semibold transition lg:w-24 ${
                            status === 'not_assessed'
                              ? 'bg-blue-600 text-white hover:bg-blue-700'
                              : 'border border-slate-700 text-slate-300 hover:bg-slate-800'
                          }`}
                        >
                          {status === 'not_assessed' ? say('Assess', 'Answer') : 'Update'}
                        </button>
                      </li>
                    )
                  })}
                </ul>
              </div>
            ))}
          </div>
        )}

        <div className="border-t border-slate-800 px-5 py-4">
          <p className="text-xs leading-5 text-slate-400">
            {say('Statuses are recorded answers, not verified test results. "Reviewed" means someone looked at supporting evidence; it is not an audit or a compliance certification.', 'These are your own answers. Security Hub hasn’t checked them.')}
          </p>
        </div>
      </section>
      </>
      )}

      {editing && (
        <AssessmentModal
          key={editing.mode === 'catalog' ? editing.row.key : 'custom'}
          editing={editing}
          existingKeys={existingKeys}
          saving={saving}
          onClose={() => {
            if (!saving) setEditing(null)
          }}
          onSave={(form) => void handleSave(form)}
          onClear={(row) => void handleClear(row)}
        />
      )}
    </div>
  )
}
