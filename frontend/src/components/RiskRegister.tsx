
import {
  useEffect,
  useMemo,
  useState,
  type FormEvent,
} from 'react'

import {
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  Clock3,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  Trash2,
  X,
} from 'lucide-react'

import {
  createRisk,
  deleteRisk,
  getRisks,
  updateRisk,
  type Risk,
  type RiskPayload,
  requestErrorMessage,
} from '../services/api'
import { useWorkspace } from '../workspace'
import { RISK_LEVEL_BADGES, RISK_LEVEL_LABELS, riskLevel, type RiskLevel } from '../utils/risks'
import { FormError } from './auth/fields'
import LoadError from './LoadError'
import { useLoading } from '../utils/useLoading'

type StatusFilter = 'all' | 'open' | 'in_progress' | 'mitigated' | 'accepted'

const emptyForm: RiskPayload = {
  title: '',
  description: '',
  likelihood: 'medium',
  impact: 'medium',
  status: 'open',
  action: '',
}

function formatStatus(status: Risk['status']) {
  if (status === 'in_progress') return 'In Progress'
  if (status === 'mitigated') return 'Mitigated'
  if (status === 'accepted') return 'Accepted'
  return 'Open'
}

function RiskLevelBadge({ level }: { level: RiskLevel }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-3 py-1 text-xs font-semibold ring-1 ring-inset ${RISK_LEVEL_BADGES[level]}`}
    >
      {RISK_LEVEL_LABELS[level]}
    </span>
  )
}

function StatusBadge({ status }: { status: Risk['status'] }) {
  const styles = {
    open: 'bg-red-500/10 text-red-400',
    in_progress: 'bg-blue-500/10 text-blue-400',
    mitigated: 'bg-emerald-500/10 text-emerald-400',
    accepted: 'bg-amber-500/10 text-amber-400',
  }

  return (
    <span
      className={`inline-flex items-center rounded-full px-3 py-1 text-xs font-medium ${styles[status]}`}
    >
      {formatStatus(status)}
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
  value: number
  icon: typeof ShieldAlert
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

export default function RiskRegister() {
  const { wording, say } = useWorkspace()
  const [risks, setRisks] = useState<Risk[]>([])
  const loading = useLoading('Unable to load risks.')
  const { attempt, loaded, failed } = loading
  const [saving, setSaving] = useState(false)
  const [deletingId, setDeletingId] = useState<number | null>(null)
  const [error, setError] = useState('')
  // Shown inside the form, which covers the page.
  const [formError, setFormError] = useState('')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] =
    useState<StatusFilter>('all')
  const [showForm, setShowForm] = useState(false)
  const [form, setForm] = useState<RiskPayload>(emptyForm)
  // The risk being edited, or null when the form is for a new one.
  const [editing, setEditing] = useState<Risk | null>(null)

  useEffect(() => {
    let ignore = false

    getRisks()
      .then((data) => {
        if (ignore) return
        setRisks(data)
        loaded()
      })
      .catch((err) => {
        if (ignore) return
        console.error('Unable to load risks:', err)
        failed(err)
      })

    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed])

  const filteredRisks = useMemo(() => {
    const query = search.trim().toLowerCase()

    return risks.filter((risk) => {
      const matchesSearch =
        !query ||
        risk.title.toLowerCase().includes(query) ||
        risk.description.toLowerCase().includes(query)

      const matchesStatus =
        statusFilter === 'all' || risk.status === statusFilter

      return matchesSearch && matchesStatus
    })
  }, [risks, search, statusFilter])

  const summary = useMemo(() => {
    const open = risks.filter((risk) => risk.status === 'open').length

    const inProgress = risks.filter(
      (risk) => risk.status === 'in_progress',
    ).length

    const isClosed = (risk: Risk) =>
      risk.status === 'mitigated' || risk.status === 'accepted'

    const resolved = risks.filter(isClosed).length

    const high = risks.filter(
      (risk) =>
        (riskLevel(risk) === 'critical' || riskLevel(risk) === 'high') &&
        !isClosed(risk),
    ).length

    return { open, inProgress, resolved, high }
  }, [risks])

  function updateForm<K extends keyof RiskPayload>(
    key: K,
    value: RiskPayload[K],
  ) {
    setForm((current) => ({
      ...current,
      [key]: value,
    }))
  }

  function openNew() {
    // Anything typed for a new risk is still there. What was being edited isn't.
    if (editing) setForm(emptyForm)
    setEditing(null)
    setFormError('')
    setShowForm(true)
  }

  function openEdit(risk: Risk) {
    setForm({
      title: risk.title,
      description: risk.description,
      likelihood: risk.likelihood,
      impact: risk.impact,
      status: risk.status,
      action: risk.action ?? '',
    })
    setEditing(risk)
    setFormError('')
    setShowForm(true)
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    try {
      setSaving(true)
      setFormError('')

      if (editing) {
        const updated = await updateRisk(editing.id, form)
        setRisks((current) => current.map((item) => (item.id === updated.id ? updated : item)))
      } else {
        await createRisk(form)
        loading.reload()
      }

      setForm(emptyForm)
      setEditing(null)
      setShowForm(false)
    } catch (err) {
      console.error('Unable to save risk:', err)
      setFormError(requestErrorMessage(err, 'Unable to save the risk. Check the information and try again.'))
    } finally {
      setSaving(false)
    }
  }

  async function handleStatusChange(
    risk: Risk,
    status: Risk['status'],
  ) {
    try {
      setError('')

      const updated = await updateRisk(risk.id, { status })

      setRisks((current) =>
        current.map((item) =>
          item.id === updated.id ? updated : item,
        ),
      )
    } catch (err) {
      console.error('Unable to update risk:', err)
      setError(requestErrorMessage(err, 'Unable to update the risk status.'))
    }
  }

  async function handleDelete(risk: Risk) {
    const confirmed = window.confirm(
      `Delete the risk "${risk.title}"? This can't be undone. ` +
        say('Any remediation actions linked to it stay, without the link.', 'Any tasks linked to it stay, without the link.'),
    )
    if (!confirmed) return

    try {
      setDeletingId(risk.id)
      setError('')

      await deleteRisk(risk.id)

      setRisks((current) => current.filter((item) => item.id !== risk.id))
    } catch (err) {
      console.error('Unable to delete risk:', err)
      setError(requestErrorMessage(err, 'Unable to delete the risk.'))
    } finally {
      setDeletingId(null)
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
            <span className="text-slate-200">{say('Risk Register', 'Risks')}</span>
          </div>

          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-white">
            {say('Risk Register', 'Risks')}
          </h1>

          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">
            {wording.risksIntro}
          </p>
        </div>

        {loading.ready && (
          <button
            onClick={openNew}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-700"
          >
            <Plus size={17} />
            Add Risk
          </button>
        )}
      </div>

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
          {say('Loading risk register...', 'Loading your risks...')}
        </p>
      )}

      {/* Nothing below shows until it has loaded: zeros would look like the data had gone. */}
      {loading.ready && (
      <>
      {/* Summary cards */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <SummaryCard
          label="Open Risks"
          value={summary.open}
          icon={ShieldAlert}
          description="Require attention"
        />

        <SummaryCard
          label="High or Critical"
          value={summary.high}
          icon={AlertTriangle}
          description="Unresolved high and critical risks"
        />

        <SummaryCard
          label="In Progress"
          value={summary.inProgress}
          icon={Clock3}
          description="Currently being addressed"
        />

        <SummaryCard
          label="Resolved"
          value={summary.resolved}
          icon={CheckCircle2}
          description="Mitigated or accepted"
        />
      </div>

      {/* Risk table */}
      <section className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/70">

        <div className="flex flex-col gap-4 border-b border-slate-800 p-5 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h2 className="font-semibold text-white">Identified Risks</h2>
            <p className="mt-1 text-sm text-slate-400">
              {filteredRisks.length} of {risks.length} risks displayed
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
                placeholder="Search risks..."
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
              <option value="all">All statuses</option>
              <option value="open">Open</option>
              <option value="in_progress">In Progress</option>
              <option value="mitigated">Mitigated</option>
              <option value="accepted">Accepted</option>
            </select>

            <button
              onClick={loading.reload}
              disabled={loading.busy}
              title="Refresh risks"
              className="inline-flex items-center justify-center rounded-lg border border-slate-700 px-3 py-2.5 text-slate-300 transition hover:bg-slate-800 disabled:opacity-50"
            >
              <RefreshCw
                size={17}
                className={loading.busy ? 'animate-spin' : ''}
              />
            </button>
          </div>
        </div>

        {filteredRisks.length === 0 ? (
          <div className="flex flex-col items-center px-6 py-16 text-center">
            <div className="rounded-full bg-slate-800 p-4">
              <ShieldAlert size={25} className="text-slate-400" />
            </div>

            <h3 className="mt-4 font-semibold text-white">
              No risks found
            </h3>

            <p className="mt-2 max-w-sm text-sm text-slate-400">
              Add a security risk or adjust your search and filters.
            </p>

            {risks.length === 0 && (
              <button
                onClick={openNew}
                className="mt-5 text-sm font-semibold text-blue-400 hover:text-blue-300"
              >
                Create your first risk
              </button>
            )}
          </div>
        ) : (
          <div className="@container relative overflow-x-auto">
            <table className="@max-4xl:stacked-table w-full text-left">
              <thead className="bg-slate-950/70 text-xs uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="px-5 py-4 font-medium">Risk</th>
                  <th className="px-5 py-4 font-medium">Likelihood</th>
                  <th className="px-5 py-4 font-medium">Impact</th>
                  <th className="px-5 py-4 font-medium">Risk Level</th>
                  <th className="px-5 py-4 font-medium">Status</th>
                  <th className="px-5 py-4 font-medium">Update Status</th>
                  <th className="px-5 py-4 font-medium">
                    <span className="sr-only">Edit or delete</span>
                  </th>
                </tr>
              </thead>

              <tbody className="divide-y divide-slate-800">
                {filteredRisks.map((risk) => {
                  const level = riskLevel(risk)

                  return (
                    <tr
                      key={risk.id}
                      className="transition hover:bg-slate-800/30"
                    >
                      <td className="max-w-sm px-5 py-5">
                        <p className="font-medium text-white">
                          {risk.title}
                        </p>

                        <p className="mt-1 line-clamp-2 text-sm text-slate-400">
                          {risk.description}
                        </p>

                        {risk.action && (
                          <p className="mt-2 text-xs text-slate-400">
                            Action: {risk.action}
                          </p>
                        )}
                      </td>

                      <td data-label="Likelihood" className="px-5 py-5 text-sm capitalize text-slate-300">
                        {risk.likelihood}
                      </td>

                      <td data-label="Impact" className="px-5 py-5 text-sm capitalize text-slate-300">
                        {risk.impact}
                      </td>

                      <td data-label="Risk level" className="px-5 py-5">
                        <RiskLevelBadge level={level} />
                      </td>

                      <td data-label="Status" className="px-5 py-5">
                        <StatusBadge status={risk.status} />
                      </td>

                      <td data-label="Update status" className="px-5 py-5">
                        <select
                          aria-label={`Status for ${risk.title}`}
                          value={risk.status}
                          onChange={(event) =>
                            void handleStatusChange(
                              risk,
                              event.target.value as Risk['status'],
                            )
                          }
                          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200 outline-none focus:border-blue-500"
                        >
                          <option value="open">Open</option>
                          <option value="in_progress">In Progress</option>
                          <option value="mitigated">Mitigated</option>
                          <option value="accepted">Accepted</option>
                        </select>
                      </td>

                      <td className="px-5 py-5">
                        <button
                          type="button"
                          onClick={() => openEdit(risk)}
                          aria-label={`Edit risk ${risk.title}`}
                          className="inline-flex items-center gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-xs text-slate-300 transition hover:bg-slate-800 hover:text-white"
                        >
                          <Pencil size={15} aria-hidden="true" />
                          Edit
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDelete(risk)}
                          disabled={deletingId === risk.id}
                          aria-label={`Delete risk ${risk.title}`}
                          className="inline-flex items-center gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-xs text-slate-300 transition hover:bg-red-500/10 hover:text-red-300 disabled:opacity-50"
                        >
                          <Trash2 size={15} aria-hidden="true" />
                          Delete risk
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}

        <div className="flex items-center justify-between border-t border-slate-800 px-5 py-4">
          <p className="text-xs text-slate-400">
            Risk levels come from likelihood × impact: high × high is critical.
          </p>

          <span className="inline-flex items-center gap-1 text-xs text-slate-400">
            <ArrowUpRight size={13} />
            {say('Based on recorded assessments', 'Based on what you entered')}
          </span>
        </div>
      </section>
      </>
      )}

      {/* Add or edit a risk */}
      {showForm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto bg-black/70 p-4 backdrop-blur-sm">
          <div className="my-auto w-full max-w-2xl rounded-2xl border border-slate-700 bg-slate-900 shadow-2xl">

            <div className="flex items-center justify-between border-b border-slate-800 p-6">
              <div>
                <h2 className="text-xl font-semibold text-white">
                  {editing ? 'Edit this risk' : 'Document a Security Risk'}
                </h2>

                <p className="mt-1 text-sm text-slate-400">
                  {editing
                    ? 'Correct anything that’s wrong or has changed.'
                    : 'Record the issue and what to do about it.'}
                </p>
              </div>

              <button
                onClick={() => setShowForm(false)}
                className="rounded-lg p-2 text-slate-400 transition hover:bg-slate-800 hover:text-white"
                aria-label="Close form"
              >
                <X size={20} />
              </button>
            </div>

            <form onSubmit={handleSave} className="space-y-5 p-6">
              <FormError message={formError} />

              <div>
                <label htmlFor="risk-risk-title" className="mb-2 block text-sm font-medium text-slate-300">
                  Risk title
                </label>

                <input
                  id="risk-risk-title"
                  required
                  maxLength={200}
                  value={form.title}
                  onChange={(event) =>
                    updateForm('title', event.target.value)
                  }
                  placeholder={wording.riskTitlePlaceholder}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 text-sm text-white outline-none placeholder:text-slate-500 focus:border-blue-500"
                />
              </div>

              <div>
                <label htmlFor="risk-description" className="mb-2 block text-sm font-medium text-slate-300">
                  Description
                </label>

                <textarea
                  id="risk-description"
                  required
                  rows={4}
                  value={form.description}
                  onChange={(event) =>
                    updateForm('description', event.target.value)
                  }
                  placeholder="Describe the security issue, affected systems, and potential consequences..."
                  className="w-full resize-y rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 text-sm text-white outline-none placeholder:text-slate-500 focus:border-blue-500"
                />
              </div>

              <div className="grid gap-5 sm:grid-cols-2">
                <div>
                  <label htmlFor="risk-likelihood" className="mb-2 block text-sm font-medium text-slate-300">
                    Likelihood
                  </label>

                  <select
                    id="risk-likelihood"
                    value={form.likelihood}
                    onChange={(event) =>
                      updateForm(
                        'likelihood',
                        event.target.value as RiskPayload['likelihood'],
                      )
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 text-sm text-white outline-none focus:border-blue-500"
                  >
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                  </select>
                </div>

                <div>
                  <label htmlFor="risk-impact" className="mb-2 block text-sm font-medium text-slate-300">
                    Impact
                  </label>

                  <select
                    id="risk-impact"
                    value={form.impact}
                    onChange={(event) =>
                      updateForm(
                        'impact',
                        event.target.value as RiskPayload['impact'],
                      )
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 text-sm text-white outline-none focus:border-blue-500"
                  >
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                  </select>
                </div>
              </div>

              <div>
                <label htmlFor="risk-proposed-remediation" className="mb-2 block text-sm font-medium text-slate-300">
                  {say('Proposed remediation', 'What could you do about it?')}
                </label>

                <textarea
                  id="risk-proposed-remediation"
                  rows={3}
                  value={form.action ?? ''}
                  onChange={(event) =>
                    updateForm('action', event.target.value)
                  }
                  placeholder="Describe the recommended action to reduce or resolve this risk..."
                  className="w-full resize-y rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 text-sm text-white outline-none placeholder:text-slate-500 focus:border-blue-500"
                />
              </div>

              <div>
                <label htmlFor="risk-initial-status" className="mb-2 block text-sm font-medium text-slate-300">
                  {editing ? 'Status' : 'Initial status'}
                </label>

                <select
                  id="risk-initial-status"
                  value={form.status}
                  onChange={(event) =>
                    updateForm(
                      'status',
                      event.target.value as RiskPayload['status'],
                    )
                  }
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3 text-sm text-white outline-none focus:border-blue-500"
                >
                  <option value="open">Open</option>
                  <option value="in_progress">In Progress</option>
                  <option value="mitigated">Mitigated</option>
                  <option value="accepted">Accepted</option>
                </select>
              </div>

              <div className="flex flex-col-reverse gap-3 border-t border-slate-800 pt-5 sm:flex-row sm:justify-end">
                <button
                  type="button"
                  onClick={() => setShowForm(false)}
                  className="rounded-lg border border-slate-700 px-5 py-2.5 text-sm font-medium text-slate-300 transition hover:bg-slate-800"
                >
                  Cancel
                </button>

                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {saving ? 'Saving...' : editing ? 'Save changes' : 'Save Risk'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}
