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
import { CHANGES_NOTE, changesInShort, changesSince, lastReportDay, rememberReport, scoreLine } from '../utils/changes'
import LoadError from './LoadError'
import { LoadingState } from './States'
import PageHeader from './PageHeader'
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
    <section className="mt-10 break-inside-avoid-page print:mt-6">
      <h2 className="border-b border-paper-line pb-2 text-lg font-semibold text-paper-ink">
        {title}
      </h2>
      <div className="mt-4 print:mt-3">{children}</div>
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
    <div className="rounded-lg border border-paper-line p-4 break-inside-avoid print:px-2.5 print:py-2">
      <p className="text-xs font-medium uppercase tracking-wide text-paper-quiet print:normal-case print:tracking-normal">
        {label}
      </p>
      <p
        className={`mt-1 text-2xl font-semibold tabular-nums ${
          alert ? 'text-paper-bad' : 'text-paper-ink'
        }`}
      >
        {value}
      </p>
      <p className="mt-1 text-xs text-paper-quiet">{detail}</p>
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
      <table className="@max-lg:stacked-table @max-lg:[&_td]:pr-0 [--stacked-label:var(--color-paper-quiet)] w-full border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-paper-line text-xs uppercase tracking-wide text-paper-quiet">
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
        <tbody className="divide-y divide-paper-line text-paper-ink">
          {rows}
        </tbody>
      </table>
    </div>
  )
}

const td = 'py-2.5 pr-4 align-top last:pr-0'
const tdNum = `${td} text-right tabular-nums`

function Muted({ children }: { children: ReactNode }) {
  return <p className="text-sm text-paper-quiet">{children}</p>
}

// -----------------------------------------
// Page
// -----------------------------------------

export default function Reports() {
  const { profile, wording, displayName } = useWorkspace()
  const [data, setData] = useState<ReportData | null>(null)
  const loading = useLoading('We couldn’t load report data.')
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
        console.error('We couldn’t load report data:', err)
        failed(err)
      })

    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed])

  const today = todayISO()
  const [details, setDetails] = useState(true)

  const [since, setSince] = useState(() => lastReportDay(today))
  const changes = useMemo(
    () => (data && since && since <= today ? changesSince(data, since, profile) : null),
    [data, since, today, profile],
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
    }, changes, details)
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
    'w-full field px-3 py-2.5 text-sm text-ink outline-none placeholder:text-quiet focus:border-accent-line'

  return (
    <div className="space-y-6 text-ink">

      {/* Toolbar (not printed) */}
      <div className="space-y-6 print:hidden">
        <PageHeader title="Reports" actions={<>
            <button
              onClick={loading.reload}
              disabled={loading.busy}
              title="Refresh report"
              className="btn btn-quiet btn-small max-sm:self-end"
            >
              <RefreshCw size={17} className={loading.busy ? 'animate-spin' : ''} />
            </button>

            <button
              onClick={downloadMarkdown}
              disabled={!report}
              className="btn btn-quiet"
            >
              <Download size={17} />
              Text file
            </button>

            <button
              onClick={() => {
                rememberReport(today)
                window.print()
              }}
              disabled={!report}
              className="btn btn-main"
            >
              <Printer size={17} />
              Print / Save PDF
            </button></>}>
          One page with where you stand and the next three things to do. The details come after it, if you want them.
        </PageHeader>

        <div className="grid gap-4 card p-5 sm:grid-cols-2">
          <div>
            <label htmlFor="report-for" className="mb-2 block text-sm font-medium text-body">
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
            <label htmlFor="report-by" className="mb-2 block text-sm font-medium text-body">
              Prepared by
            </label>
            <input
              id="report-by"
              value={preparedBy}
              maxLength={120}
              onChange={(event) => updatePreparedBy(event.target.value)}
              placeholder="Your name"
              className={inputClass}
            />
          </div>
          <div>
            <label htmlFor="report-since" className="mb-2 block text-sm font-medium text-body">
              Show what changed since (optional)
            </label>
            <input
              id="report-since"
              type="date"
              value={since}
              max={today}
              onChange={(event) => setSince(event.target.value)}
              className={inputClass}
            />
            <p className="mt-2 text-xs leading-5 text-quiet">
              Filled in with the day of your last report in this browser. Clear it to leave this out.
            </p>
          </div>
          <label className="flex min-h-11 cursor-pointer items-center gap-3 self-start text-sm text-ink sm:mt-7">
            <input type="checkbox" checked={details} onChange={(event) => setDetails(event.target.checked)} className="h-5 w-5 shrink-0" />
            <span>Add the details after the first page</span>
          </label>
        </div>

        <LoadError loading={loading} />
        {!report && !loading.error && <LoadingState>Putting your report together…</LoadingState>}
      </div>


      {/* The report document */}
      {report && (
        <article className="mx-auto max-w-4xl rounded-xl bg-paper px-6 py-10 text-paper-ink shadow-2xl sm:px-12 print:max-w-none print:rounded-none print:p-0 print:shadow-none">

          <header className="border-b-2 border-paper-line pb-6 print:pb-3">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-paper-quiet">
              Security report
            </p>
            <h2 className="mt-2 text-3xl font-bold tracking-tight text-paper-ink">
              {preparedFor.trim() || displayName}
            </h2>
            <p className="mt-2 text-sm text-paper-quiet">
              Prepared {formatDate(report.today)}
              {preparedBy.trim() && <> by {preparedBy.trim()}</>}
            </p>
          </header>

          <p className="mt-6 rounded-lg bg-paper-sunken p-4 print:mt-3 print:p-3 text-xs leading-5 text-paper-quiet ring-1 ring-inset ring-paper-line">
            {aboutReport()}
          </p>

          {/* Summary */}
          <Section title="Summary">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 print:grid-cols-5 print:gap-2">
              <Stat
                label="Checklist answered"
                value={`${report.controls.assessed}/${report.controls.total}`}
                detail={`${report.controls.inPlace} in place · ${report.controls.attention} need attention`}
              />
              <Stat
                label="Checked by someone"
                value={`${report.controls.reviewedEvidence}/${report.controls.assessed}`}
                detail="Answers that someone looked at"
              />
              <Stat
                label="Open risks"
                value={report.risks.open.length}
                detail={`${report.risks.highOpen} high or critical · ${report.risks.unplanned} without a plan`}
                alert={report.risks.highOpen > 0}
              />
              <Stat
                label="Open tasks"
                value={report.actions.open.length}
                detail={`${report.actions.overdue} overdue · ${report.actions.done} done`}
                alert={report.actions.overdue > 0}
              />
              <Stat
                label="Things you own"
                value={report.assets.total}
                detail={`${report.assets.high.length} ${report.assets.high.length === 1 ? 'matters' : 'matter'} most`}
              />
            </div>
          </Section>

          {changes && (
            <p className="mt-4 text-sm text-paper-ink">
              <span className="font-semibold">Since {formatDate(changes.since)}:</span> {changesInShort(changes)}
            </p>
          )}

          {/* The next three things to do */}
          <Section title="The next three things to do">
            {report.nextActions.length === 0 ? (
              <Muted>{noNextActions(report.controls)}</Muted>
            ) : (
              <ol className="space-y-3 print:space-y-2">
                {report.nextActions.map((item, index) => (
                  <li
                    key={`${item.title}-${index}`}
                    className="flex gap-4 rounded-lg border border-paper-line p-4 break-inside-avoid print:px-3 print:py-2"
                  >
                    <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-paper-ink text-sm font-semibold text-paper print:border print:border-paper-ink print:bg-paper print:text-paper-ink">
                      {index + 1}
                    </span>
                    <div>
                      <p className="font-semibold text-paper-ink print:line-clamp-2">{item.title}</p>
                      <p className="mt-1 text-sm text-paper-quiet print:line-clamp-1">{item.reason}</p>
                      <p className="mt-1 text-xs text-paper-quiet">
                        {item.owner
                          ? `Who: ${item.owner}`
                          : item.planned
                            ? 'Who: nobody yet'
                            : 'Not yet planned'}
                        {item.dueDate && (
                          <>
                            {' · '}
                            <span className={item.overdue ? 'font-semibold text-paper-bad' : ''}>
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

          <p className="mt-8 border-t border-paper-line pt-4 text-xs text-paper-quiet print:mt-4 print:pt-2">
            Made with Security Hub on {formatDate(report.today)}.
          </p>

          {details && (
            <div className="mt-12 border-t-2 border-paper-line print:mt-0 print:break-before-page print:border-0">
              <p className="pt-8 text-xs font-semibold uppercase tracking-[0.2em] text-paper-quiet print:pt-0">The details</p>

          {changes && (
            <Section title={`What changed since ${formatDate(changes.since)}`}>
              {scoreLine(changes) && <p className="text-sm font-medium text-paper-ink">{scoreLine(changes)}</p>}
              {changes.groups.length === 0 && <Muted>Nothing was added, answered or finished.</Muted>}
              {changes.groups.map((group) => (
                <div key={group.title} className="mt-4 text-sm break-inside-avoid">
                  <h3 className="font-semibold text-paper-ink">{group.title} ({group.items.length})</h3>
                  <ul className="mt-1 list-disc pl-5">
                    {group.items.map((item, index) => <li key={index}>{item}</li>)}
                  </ul>
                </div>
              ))}
              <p className="mt-4 text-xs text-paper-quiet">{CHANGES_NOTE}</p>
            </Section>
          )}

          {/* Controls */}
          <Section title="Your checklist">
            <Table
              headers={['Category', 'In place', 'Needs work', 'Not in place', 'N/A', 'Not answered']}
              numericFrom={1}
            >
              {report.controls.categories.map((category) => (
                <tr key={category.name}>
                  <td className={td}>{category.name}</td>
                  <td className={tdNum}>{category.inPlace}</td>
                  <td className={tdNum}>{category.needsImprovement}</td>
                  <td className={`${tdNum} ${category.notInPlace ? 'font-semibold text-paper-bad' : ''}`}>
                    {category.notInPlace}
                  </td>
                  <td className={tdNum}>{category.notApplicable}</td>
                  <td className={`${tdNum} text-paper-quiet`}>{category.notAssessed}</td>
                </tr>
              ))}
            </Table>

            <h3 className="mt-8 text-sm font-semibold text-paper-ink">Gaps</h3>
            <div className="mt-3">
              {report.controls.gaps.length === 0 ? (
                <Muted>{noGaps(report.controls)}</Muted>
              ) : (
                <Table headers={['Item', 'Status', 'How you know', 'Notes', 'Planned task']}>
                  {report.controls.gaps.map((gap) => (
                    <tr key={gap.key} className="break-inside-avoid">
                      <td className={td}>
                        <span className="font-mono text-xs text-paper-quiet">{gap.key}</span>
                        <br />
                        {gap.title}
                      </td>
                      <td className={`${td} whitespace-nowrap ${gap.status === 'not_in_place' ? 'font-semibold text-paper-bad' : 'text-paper-warn'}`}>
                        {ASSESSMENT_LABELS[gap.status]}
                      </td>
                      <td className={`${td} whitespace-nowrap`}>{EVIDENCE_LABELS[gap.evidence]}</td>
                      <td className={`${td} text-paper-quiet`}>{gap.notes || '—'}</td>
                      <td className={td}>
                        {gap.plannedAction?.title ?? (
                          <span className="text-paper-quiet">None</span>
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
              <Muted>No open risks are written down.</Muted>
            ) : (
              <Table
                headers={['Risk', 'Level', 'Likelihood', 'Impact', 'Status', 'Open tasks']}
                numericFrom={5}
              >
                {report.risks.open.map((entry) => (
                  <tr key={entry.risk.id} className="break-inside-avoid">
                    <td className={td}>
                      <span className="font-medium text-paper-ink">{entry.risk.title}</span>
                      <br />
                      <span className="text-paper-quiet">{entry.risk.description}</span>
                    </td>
                    <td className={`${td} ${entry.level === 'critical' || entry.level === 'high' ? 'font-semibold text-paper-bad' : ''}`}>
                      {capitalize(entry.level)}
                    </td>
                    <td className={td}>{capitalize(entry.risk.likelihood)}</td>
                    <td className={td}>{capitalize(entry.risk.impact)}</td>
                    <td className={`${td} whitespace-nowrap`}>{RISK_STATUS_LABELS[entry.risk.status]}</td>
                    <td className={`${tdNum} ${entry.openActions === 0 ? 'text-paper-warn' : ''}`}>
                      {entry.openActions}
                    </td>
                  </tr>
                ))}
              </Table>
            )}
            <p className="mt-3 text-xs text-paper-quiet">
              {report.risks.closed} {report.risks.closed === 1 ? 'risk' : 'risks'} dealt with or accepted.
            </p>
          </Section>

          {/* Remediation */}
          <Section title="To do">
            {report.actions.open.length === 0 ? (
              <Muted>Nothing to do right now.</Muted>
            ) : (
              <Table headers={['Task', 'Who', 'Due', 'Priority', 'Status']}>
                {report.actions.open.map((action) => {
                  const overdue = !!action.due_date && action.due_date < report.today

                  return (
                    <tr key={action.id} className="break-inside-avoid">
                      <td className={`${td} font-medium text-paper-ink`}>{action.title}</td>
                      <td className={td}>
                        {action.owner ?? <span className="text-paper-warn">Nobody yet</span>}
                      </td>
                      <td className={`${td} whitespace-nowrap ${overdue ? 'font-semibold text-paper-bad' : ''}`}>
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
            <p className="mt-3 text-xs text-paper-quiet">
              {report.actions.done} {report.actions.done === 1 ? 'task' : 'tasks'} done.
            </p>
          </Section>

          {/* Assets */}
          <Section title="Things you own">
            <p className="text-sm text-paper-quiet">
              {report.assets.total} on your list
              {report.assets.byType.length > 0 &&
                `: ${report.assets.byType.map(([type, count]) => `${count} ${type}`).join(', ')}`}
              .
              {report.assets.lost > 0 && (
                <span className="font-semibold text-paper-bad">
                  {' '}{report.assets.lost} marked lost.
                </span>
              )}
            </p>

            {report.assets.high.length > 0 && (
              <div className="mt-4">
                <Table headers={['Matters most', 'Type', 'Whose', 'Status']}>
                  {report.assets.high.map((asset) => (
                    <tr key={asset.id}>
                      <td className={`${td} font-medium text-paper-ink`}>{asset.name}</td>
                      <td className={td}>{asset.asset_type}</td>
                      <td className={td}>{asset.owner || '—'}</td>
                      <td className={`${td} capitalize`}>{asset.status}</td>
                    </tr>
                  ))}
                </Table>
              </div>
            )}
          </Section>
            </div>
          )}
        </article>
      )}
    </div>
  )
}
