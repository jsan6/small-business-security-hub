import { Children, cloneElement, isValidElement, useEffect, useMemo, useState, type ReactElement, type ReactNode } from 'react'

import {
  Download,
  Printer,
  RefreshCw,
} from 'lucide-react'

import {
  getAllAssets,
  getAssessments,
  getOverview,
  getRemediationActions,
  getRisks,
  type Asset,
  type Assessment,
  type OverviewData,
  type RemediationAction,
  type Risk,
} from '../services/api'
import { todayISO } from '../utils/dates'
import { useWorkspace } from '../workspace'

import {
  ACTION_STATUS_LABELS,
  ASSESSMENT_LABELS,
  EVIDENCE_LABELS,
  RISK_STATUS_LABELS,
  aboutReport,
  buildReport,
  capitalize,
  formatDate,
  noGaps,
  noNextActions,
  reportToMarkdown,
} from '../utils/report'
import { CHANGES_NOTE, changesSince, lastReportDay, rememberReport, scoreLine } from '../utils/changes'
import LoadError from './LoadError'
import { useLoading } from '../utils/useLoading'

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
  overview: OverviewData | null
}

function fetchReportData(): Promise<ReportData> {
  return Promise.all([
    getAllAssets(),
    getAssessments(),
    getRisks(),
    getRemediationActions(),
    // Only for "what changed": the report is still worth making without it.
    getOverview().catch(() => null),
  ]).then(([assets, assessments, risks, actions, overview]) => ({
    assets,
    assessments,
    risks,
    actions,
    overview,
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
  // On a phone each row becomes a card, so every cell carries its column's name.
  const rows = Children.map(children, (row) =>
    isValidElement<{ children: ReactNode }>(row)
      ? cloneElement(row, {}, Children.map(row.props.children, (cell, index) =>
          isValidElement(cell) && index > 0
            ? cloneElement(cell as ReactElement<{ 'data-label'?: string }>, { 'data-label': headers[index] })
            : cell,
        ))
      : row,
  )

  return (
    <div className="@container overflow-x-auto">
      <table className="@max-lg:stacked-table @max-lg:[&_td]:pr-0 [--stacked-label:#475569] w-full border-collapse text-left text-sm">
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
          {rows}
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
  const { profile, wording, displayName, say } = useWorkspace()
  const [data, setData] = useState<ReportData | null>(null)
  const loading = useLoading('Unable to load report data.')
  const { attempt, loaded, failed } = loading
  const [preparedFor, setPreparedFor] = useState(() =>
    readStored(STORAGE_KEYS.preparedFor),
  )
  const [preparedBy, setPreparedBy] = useState(() =>
    readStored(STORAGE_KEYS.preparedBy),
  )

  useEffect(() => {
    let ignore = false

    fetchReportData()
      .then((data) => {
        if (ignore) return
        setData(data)
        loaded()
      })
      .catch((err) => {
        if (ignore) return
        console.error('Unable to load report data:', err)
        failed(err)
      })

    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed])

  const today = todayISO()

  const [since, setSince] = useState(() => lastReportDay(today))
  const changes = useMemo(
    () => (data && since && since <= today ? changesSince(data, since, profile, say) : null),
    [data, since, today, profile, say],
  )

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
    }, changes)
    rememberReport(today)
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
              onClick={loading.reload}
              disabled={loading.busy}
              title="Refresh report"
              className="inline-flex items-center justify-center rounded-lg border border-slate-700 px-3 py-2.5 text-slate-300 transition hover:bg-slate-800 disabled:opacity-50"
            >
              <RefreshCw size={17} className={loading.busy ? 'animate-spin' : ''} />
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
              onClick={() => {
                rememberReport(today)
                window.print()
              }}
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
            <label htmlFor="report-for" className="mb-2 block text-sm font-medium text-slate-300">
              Prepared for
            </label>
            <input
              id="report-for"
              value={preparedFor}
              maxLength={120}
              onChange={(event) => updatePreparedFor(event.target.value)}
              placeholder={wording.reportForPlaceholder}
              className={inputClass}
            />
          </div>
          <div>
            <label htmlFor="report-by" className="mb-2 block text-sm font-medium text-slate-300">
              Prepared by
            </label>
            <input
              id="report-by"
              value={preparedBy}
              maxLength={120}
              onChange={(event) => updatePreparedBy(event.target.value)}
              placeholder="Your name or firm"
              className={inputClass}
            />
          </div>
          <div>
            <label htmlFor="report-since" className="mb-2 block text-sm font-medium text-slate-300">
              Show what changed since (optional)
            </label>
            <input
              id="report-since"
              type="date"
              value={since}
              max={today}
              onChange={(event) => setSince(event.target.value)}
              className={`${inputClass} [color-scheme:dark]`}
            />
            <p className="mt-2 text-xs leading-5 text-slate-400">
              Filled in with the day of your last report in this browser. Clear it to leave this out.
            </p>
          </div>
        </div>

        <LoadError loading={loading} />
      </div>

      {!report && !loading.error && (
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
            <h2 className="mt-2 text-3xl font-bold tracking-tight text-slate-900">
              {preparedFor.trim() || displayName}
            </h2>
            <p className="mt-2 text-sm text-slate-600">
              Prepared {formatDate(report.today)}
              {preparedBy.trim() && <> by {preparedBy.trim()}</>}
            </p>
          </header>

          <p className="mt-6 rounded-lg bg-slate-50 p-4 text-xs leading-5 text-slate-600 ring-1 ring-inset ring-slate-200">
            {aboutReport(say)}
          </p>

          {/* Summary */}
          <Section title="Summary">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 print:grid-cols-3">
              <Stat
                label={say('Controls assessed', 'Checklist answered')}
                value={`${report.controls.assessed}/${report.controls.total}`}
                detail={`${report.controls.inPlace} in place · ${report.controls.attention} need attention`}
              />
              <Stat
                label={say('Evidence reviewed', 'Checked by someone')}
                value={`${report.controls.reviewedEvidence}/${report.controls.assessed}`}
                detail={say('Assessed controls with reviewed evidence', 'Answers that someone looked at')}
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
                label={say('Assets tracked', 'Things you own')}
                value={report.assets.total}
                detail={`${report.assets.high.length} ${say('high criticality', 'matter most')}`}
              />
            </div>
          </Section>

          {changes && (
            <Section title={`What changed since ${formatDate(changes.since)}`}>
              {scoreLine(changes) && <p className="text-sm font-medium text-slate-900">{scoreLine(changes)}</p>}
              {changes.groups.length === 0 && <Muted>Nothing was added, answered or finished.</Muted>}
              {changes.groups.map((group) => (
                <div key={group.title} className="mt-4 text-sm break-inside-avoid">
                  <h3 className="font-semibold text-slate-900">{group.title} ({group.items.length})</h3>
                  <ul className="mt-1 list-disc pl-5">
                    {group.items.map((item, index) => <li key={index}>{item}</li>)}
                  </ul>
                </div>
              ))}
              <p className="mt-4 text-xs text-slate-500">{CHANGES_NOTE}</p>
            </Section>
          )}

          {/* Next three actions */}
          <Section title="Next three actions">
            {report.nextActions.length === 0 ? (
              <Muted>{noNextActions(report.controls)}</Muted>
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
          <Section title={say('Control assessment', 'Your checklist')}>
            <Table
              headers={['Category', 'In place', 'Needs impr.', 'Not in place', 'N/A', say('Not assessed', 'Not answered')]}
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
                <Muted>{noGaps(report.controls, say)}</Muted>
              ) : (
                <Table headers={[say('Control', 'Item'), 'Status', say('Evidence', 'How you know'), 'Notes', 'Planned action']}>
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
              {report.risks.closed} {report.risks.closed === 1 ? 'risk' : 'risks'} mitigated or accepted.
            </p>
          </Section>

          {/* Remediation */}
          <Section title={say('Remediation plan', 'To do')}>
            {report.actions.open.length === 0 ? (
              <Muted>{say('No open remediation actions.', 'Nothing to do right now.')}</Muted>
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
              {report.actions.done} {say(report.actions.done === 1 ? 'action' : 'actions', report.actions.done === 1 ? 'task' : 'tasks')} completed.
            </p>
          </Section>

          {/* Assets */}
          <Section title={say('Assets', 'Things you own')}>
            <p className="text-sm text-slate-700">
              {report.assets.total} {say(report.assets.total === 1 ? 'asset tracked' : 'assets tracked', 'on your list')}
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
                <Table headers={[say('High-criticality asset', 'Matters most'), 'Type', 'Owner', 'Status']}>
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
