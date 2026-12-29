import { useEffect, useMemo, useState, type ReactNode } from 'react'

import {
  AlertTriangle,
  Download,
  Printer,
  RefreshCw,
} from 'lucide-react'

import {
  getAllAssets,
  getAssessments,
  getRemediationActions,
  getRisks,
  type Asset,
  type Assessment,
  type RemediationAction,
  type Risk,
  requestErrorMessage,
} from '../services/api'
import { todayISO } from '../utils/dates'
import { useWorkspace } from '../workspace'

import {
  ACTION_STATUS_LABELS,
  ASSESSMENT_LABELS,
  EVIDENCE_LABELS,
  RISK_STATUS_LABELS,
  buildReport,
  capitalize,
  formatDate,
  reportToMarkdown,
} from '../utils/report'

// -----------------------------------------
// Helpers
// -----------------------------------------


const STORAGE_KEYS = {
  preparedFor: 'securityHub.report.preparedFor',
  preparedBy: 'securityHub.report.preparedBy',
}

function readStored(key: string) {
  try {
    return window.localStorage.getItem(key) ?? ''
  } catch {
    return ''
  }
}

function writeStored(key: string, value: string) {
  try {
    window.localStorage.setItem(key, value)
  } catch {
    // Storage can be unavailable (private mode); the field still works.
  }
}

function slugify(value: string) {
  return value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
}

interface ReportData {
  assets: Asset[]
  assessments: Assessment[]
  risks: Risk[]
  actions: RemediationAction[]
}

function fetchReportData(): Promise<ReportData> {
  return Promise.all([
    getAllAssets(),
    getAssessments(),
    getRisks(),
    getRemediationActions(),
  ]).then(([assets, assessments, risks, actions]) => ({
    assets,
    assessments,
    risks,
    actions,
  }))
}

// -----------------------------------------
// Report building blocks (light "paper" styling, print-friendly)
// -----------------------------------------

function Section({
  title,
  children,
}: {
  title: string
  children: ReactNode
}) {
  return (
    <section className="mt-10 break-inside-avoid-page">
      <h2 className="border-b border-slate-200 pb-2 text-lg font-semibold text-slate-900">
        {title}
      </h2>
      <div className="mt-4">{children}</div>
    </section>
  )
}

function Stat({
  label,
  value,
  detail,
  alert = false,
}: {
  label: string
  value: string | number
  detail: string
  alert?: boolean
}) {
  return (
    <div className="rounded-lg border border-slate-200 p-4 break-inside-avoid">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
        {label}
      </p>
      <p
        className={`mt-1 text-2xl font-semibold tabular-nums ${
          alert ? 'text-red-700' : 'text-slate-900'
        }`}
      >
        {value}
      </p>
      <p className="mt-1 text-xs text-slate-500">{detail}</p>
    </div>
  )
}

function Table({
  headers,
  children,
  numericFrom,
}: {
  headers: string[]
  children: ReactNode
  /** Index of the first right-aligned (numeric) column. */
  numericFrom?: number
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-slate-300 text-xs uppercase tracking-wide text-slate-500">
            {headers.map((header, index) => (
              <th
                key={header}
                className={`py-2 pr-4 font-medium last:pr-0 ${
                  numericFrom !== undefined && index >= numericFrom
                    ? 'text-right'
                    : ''
                }`}
              >
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-200 text-slate-800">
          {children}
        </tbody>
      </table>
    </div>
  )
}

const td = 'py-2.5 pr-4 align-top last:pr-0'
const tdNum = `${td} text-right tabular-nums`

function Muted({ children }: { children: ReactNode }) {
  return <p className="text-sm text-slate-500">{children}</p>
}

// -----------------------------------------
// Page
// -----------------------------------------

export default function Reports() {
  const { profile, wording, displayName } = useWorkspace()
  const [data, setData] = useState<ReportData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [preparedFor, setPreparedFor] = useState(() =>
    readStored(STORAGE_KEYS.preparedFor),
  )
  const [preparedBy, setPreparedBy] = useState(() =>
    readStored(STORAGE_KEYS.preparedBy),
  )

  async function loadData() {
    try {
      setError('')
      setLoading(true)
      setData(await fetchReportData())
    } catch (err) {
      console.error('Unable to load report data:', err)
      setError(requestErrorMessage(err, 'Unable to load report data.'))
    } finally {
      setLoading(false)
    }
  }

  // Initial load. State is only set in promise callbacks (loading already
  // starts as true), and late responses are ignored after unmount.
  useEffect(() => {
    let ignore = false

    fetchReportData()
      .then((result) => {
        if (!ignore) setData(result)
      })
      .catch((err) => {
        if (ignore) return
        console.error('Unable to load report data:', err)
        setError(requestErrorMessage(err, 'Unable to load report data.'))
      })
      .finally(() => {
        if (!ignore) setLoading(false)
      })

    return () => {
      ignore = true
    }
  }, [])

  const today = todayISO()

  const report = useMemo(
    () => (data ? buildReport({ ...data, today, profile }) : null),
    [data, today, profile],
  )

  function updatePreparedFor(value: string) {
    setPreparedFor(value)
    writeStored(STORAGE_KEYS.preparedFor, value)
  }

  function updatePreparedBy(value: string) {
    setPreparedBy(value)
    writeStored(STORAGE_KEYS.preparedBy, value)
  }

  function downloadMarkdown() {
    if (!report) return

    const markdown = reportToMarkdown(report, {
      preparedFor: preparedFor.trim(),
      preparedBy: preparedBy.trim(),
    })
    const name = slugify(preparedFor) || 'security'
    const blob = new Blob([markdown], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)

    const link = document.createElement('a')
    link.href = url
    link.download = `${name}-findings-${today}.md`
    link.click()

    URL.revokeObjectURL(url)
  }

  const inputClass =
    'w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-white outline-none placeholder:text-slate-500 focus:border-blue-500'

  return (
    <div className="space-y-6 text-slate-100">

      {/* Toolbar (not printed) */}
      <div className="space-y-6 print:hidden">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2 text-sm text-slate-400">
              <span>Security</span>
              <span>/</span>
              <span className="text-slate-200">Reports</span>
            </div>

            <h1 className="mt-3 text-3xl font-semibold tracking-tight text-white">
              Reports
            </h1>

            <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">
              A findings summary built from your current records, with the next
              three actions to take. Print it, save it as a PDF, or download it
              as Markdown.
            </p>
          </div>

          <div className="flex flex-wrap gap-3">
            <button
              onClick={() => void loadData()}
              disabled={loading}
              title="Refresh report"
              className="inline-flex items-center justify-center rounded-lg border border-slate-700 px-3 py-2.5 text-slate-300 transition hover:bg-slate-800 disabled:opacity-50"
            >
              <RefreshCw size={17} className={loading ? 'animate-spin' : ''} />
            </button>

            <button
              onClick={downloadMarkdown}
              disabled={!report}
              className="inline-flex items-center justify-center gap-2 rounded-lg border border-slate-700 px-4 py-2.5 text-sm font-semibold text-slate-200 transition hover:bg-slate-800 disabled:opacity-50"
            >
              <Download size={17} />
              Markdown
            </button>

            <button
              onClick={() => window.print()}
              disabled={!report}
              className="inline-flex items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-700 disabled:opacity-50"
            >
              <Printer size={17} />
              Print / Save PDF
            </button>
          </div>
        </div>

        <div className="grid gap-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:grid-cols-2">
          <div>
            <label className="mb-2 block text-sm font-medium text-slate-300">
              Prepared for
            </label>
            <input
              value={preparedFor}
              maxLength={120}
              onChange={(event) => updatePreparedFor(event.target.value)}
              placeholder={wording.reportForPlaceholder}
              className={inputClass}
            />
          </div>
          <div>
            <label className="mb-2 block text-sm font-medium text-slate-300">
              Prepared by
            </label>
            <input
              value={preparedBy}
              maxLength={120}
              onChange={(event) => updatePreparedBy(event.target.value)}
              placeholder="Your name or firm"
              className={inputClass}
            />
          </div>
        </div>

        {error && (
          <div className="flex items-center gap-3 rounded-lg border border-red-500/20 bg-red-500/10 p-4 text-sm text-red-300">
            <AlertTriangle size={18} />
            {error}
          </div>
        )}
      </div>

      {loading && !report && (
        <div className="rounded-xl border border-slate-800 p-12 text-center text-sm text-slate-400">
          Building report...
        </div>
      )}

      {/* The report document */}
      {report && (
        <article className="mx-auto max-w-4xl rounded-xl bg-white px-6 py-10 text-slate-800 shadow-2xl sm:px-12 print:max-w-none print:rounded-none print:p-0 print:shadow-none">

          <header className="border-b-2 border-slate-900 pb-6">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-slate-500">
              Security Findings Summary
            </p>
            <h1 className="mt-2 text-3xl font-bold tracking-tight text-slate-900">
              {preparedFor.trim() || displayName}
            </h1>
            <p className="mt-2 text-sm text-slate-600">
              Prepared {formatDate(report.today)}
              {preparedBy.trim() && <> by {preparedBy.trim()}</>}
            </p>
          </header>

          <p className="mt-6 rounded-lg bg-slate-50 p-4 text-xs leading-5 text-slate-600 ring-1 ring-inset ring-slate-200">
            This report summarizes records entered in the Security Hub. It is
            not a vulnerability scan, an audit, or a compliance certification.
            Statuses are self-reported unless evidence is marked "Reviewed".
          </p>

          {/* Summary */}
          <Section title="Summary">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 print:grid-cols-3">
              <Stat
                label="Controls assessed"
                value={`${report.controls.assessed}/${report.controls.total}`}
                detail={`${report.controls.inPlace} in place · ${report.controls.attention} need attention`}
              />
              <Stat
                label="Evidence reviewed"
                value={`${report.controls.reviewedEvidence}/${report.controls.assessed}`}
                detail="Assessed controls with reviewed evidence"
              />
              <Stat
                label="Open risks"
                value={report.risks.open.length}
                detail={`${report.risks.highOpen} high or critical · ${report.risks.unplanned} without an action`}
                alert={report.risks.highOpen > 0}
              />
              <Stat
                label="Open actions"
                value={report.actions.open.length}
                detail={`${report.actions.overdue} overdue · ${report.actions.done} completed`}
                alert={report.actions.overdue > 0}
              />
              <Stat
                label="Assets tracked"
                value={report.assets.total}
                detail={`${report.assets.high.length} high criticality`}
              />
            </div>
          </Section>

          {/* Next three actions */}
          <Section title="Next three actions">
            {report.nextActions.length === 0 ? (
              <Muted>
                No open actions or unaddressed gaps were found in the recorded data.
              </Muted>
            ) : (
              <ol className="space-y-3">
                {report.nextActions.map((item, index) => (
                  <li
                    key={`${item.title}-${index}`}
                    className="flex gap-4 rounded-lg border border-slate-200 p-4 break-inside-avoid"
                  >
                    <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-900 text-sm font-semibold text-white print:border print:border-slate-900 print:bg-white print:text-slate-900">
                      {index + 1}
                    </span>
                    <div>
                      <p className="font-semibold text-slate-900">{item.title}</p>
                      <p className="mt-1 text-sm text-slate-600">{item.reason}</p>
                      <p className="mt-1 text-xs text-slate-500">
                        {item.owner
                          ? `Owner: ${item.owner}`
                          : item.planned
                            ? 'Owner: unassigned'
                            : 'Not yet planned'}
                        {item.dueDate && (
                          <>
                            {' · '}
                            <span className={item.overdue ? 'font-semibold text-red-700' : ''}>
                              Due {formatDate(item.dueDate)}
                              {item.overdue && ' (overdue)'}
                            </span>
                          </>
                        )}
                      </p>
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </Section>

          {/* Controls */}
          <Section title="Control assessment">
            <Table
              headers={['Category', 'In place', 'Needs impr.', 'Not in place', 'N/A', 'Not assessed']}
              numericFrom={1}
            >
              {report.controls.categories.map((category) => (
                <tr key={category.name}>
                  <td className={td}>{category.name}</td>
                  <td className={tdNum}>{category.inPlace}</td>
                  <td className={tdNum}>{category.needsImprovement}</td>
                  <td className={`${tdNum} ${category.notInPlace ? 'font-semibold text-red-700' : ''}`}>
                    {category.notInPlace}
                  </td>
                  <td className={tdNum}>{category.notApplicable}</td>
                  <td className={`${tdNum} text-slate-500`}>{category.notAssessed}</td>
                </tr>
              ))}
            </Table>

            <h3 className="mt-8 text-sm font-semibold text-slate-900">Gaps</h3>
            <div className="mt-3">
              {report.controls.gaps.length === 0 ? (
                <Muted>No assessed control is marked as needing improvement or not in place.</Muted>
              ) : (
                <Table headers={['Control', 'Status', 'Evidence', 'Notes', 'Planned action']}>
                  {report.controls.gaps.map((gap) => (
                    <tr key={gap.key} className="break-inside-avoid">
                      <td className={td}>
                        <span className="font-mono text-xs text-slate-500">{gap.key}</span>
                        <br />
                        {gap.title}
                      </td>
                      <td className={`${td} whitespace-nowrap ${gap.status === 'not_in_place' ? 'font-semibold text-red-700' : 'text-amber-700'}`}>
                        {ASSESSMENT_LABELS[gap.status]}
                      </td>
                      <td className={`${td} whitespace-nowrap`}>{EVIDENCE_LABELS[gap.evidence]}</td>
                      <td className={`${td} text-slate-600`}>{gap.notes || '—'}</td>
                      <td className={td}>
                        {gap.plannedAction?.title ?? (
                          <span className="text-slate-500">None</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </Table>
              )}
            </div>
          </Section>

          {/* Risks */}
          <Section title="Open risks">
            {report.risks.open.length === 0 ? (
              <Muted>No open risks recorded.</Muted>
            ) : (
              <Table
                headers={['Risk', 'Level', 'Likelihood', 'Impact', 'Status', 'Open actions']}
                numericFrom={5}
              >
                {report.risks.open.map((entry) => (
                  <tr key={entry.risk.id} className="break-inside-avoid">
                    <td className={td}>
                      <span className="font-medium text-slate-900">{entry.risk.title}</span>
                      <br />
                      <span className="text-slate-600">{entry.risk.description}</span>
                    </td>
                    <td className={`${td} ${entry.level === 'critical' || entry.level === 'high' ? 'font-semibold text-red-700' : ''}`}>
                      {capitalize(entry.level)}
                    </td>
                    <td className={td}>{capitalize(entry.risk.likelihood)}</td>
                    <td className={td}>{capitalize(entry.risk.impact)}</td>
                    <td className={`${td} whitespace-nowrap`}>{RISK_STATUS_LABELS[entry.risk.status]}</td>
                    <td className={`${tdNum} ${entry.openActions === 0 ? 'text-amber-700' : ''}`}>
                      {entry.openActions}
                    </td>
                  </tr>
                ))}
              </Table>
            )}
            <p className="mt-3 text-xs text-slate-500">
              {report.risks.closed} risk(s) mitigated or accepted.
            </p>
          </Section>

          {/* Remediation */}
          <Section title="Remediation plan">
            {report.actions.open.length === 0 ? (
              <Muted>No open remediation actions.</Muted>
            ) : (
              <Table headers={['Action', 'Owner', 'Due', 'Priority', 'Status']}>
                {report.actions.open.map((action) => {
                  const overdue = !!action.due_date && action.due_date < report.today

                  return (
                    <tr key={action.id} className="break-inside-avoid">
                      <td className={`${td} font-medium text-slate-900`}>{action.title}</td>
                      <td className={td}>
                        {action.owner ?? <span className="text-amber-700">Unassigned</span>}
                      </td>
                      <td className={`${td} whitespace-nowrap ${overdue ? 'font-semibold text-red-700' : ''}`}>
                        {action.due_date ? formatDate(action.due_date) : '—'}
                        {overdue && ' (overdue)'}
                      </td>
                      <td className={td}>{capitalize(action.priority)}</td>
                      <td className={`${td} whitespace-nowrap`}>{ACTION_STATUS_LABELS[action.status]}</td>
                    </tr>
                  )
                })}
              </Table>
            )}
            <p className="mt-3 text-xs text-slate-500">
              {report.actions.done} action(s) completed.
            </p>
          </Section>

          {/* Assets */}
          <Section title="Assets">
            <p className="text-sm text-slate-700">
              {report.assets.total} asset(s) tracked
              {report.assets.byType.length > 0 &&
                `: ${report.assets.byType.map(([type, count]) => `${count} ${type}`).join(', ')}`}
              .
              {report.assets.lost > 0 && (
                <span className="font-semibold text-red-700">
                  {' '}{report.assets.lost} marked lost.
                </span>
              )}
            </p>

            {report.assets.high.length > 0 && (
              <div className="mt-4">
                <Table headers={['High-criticality asset', 'Type', 'Owner', 'Status']}>
                  {report.assets.high.map((asset) => (
                    <tr key={asset.id}>
                      <td className={`${td} font-medium text-slate-900`}>{asset.name}</td>
                      <td className={td}>{asset.asset_type}</td>
                      <td className={td}>{asset.owner || '—'}</td>
                      <td className={`${td} capitalize`}>{asset.status}</td>
                    </tr>
                  ))}
                </Table>
              </div>
            )}
          </Section>

          <footer className="mt-12 border-t border-slate-200 pt-4 text-xs text-slate-500">
            Generated by Small Business Security Hub on {formatDate(report.today)}.
          </footer>
        </article>
      )}
    </div>
  )
}
