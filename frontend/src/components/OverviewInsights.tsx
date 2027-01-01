import { useEffect, useId, useMemo, useState, type ReactNode } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  ListChecks,
  Circle,
  Minus,
  ShieldCheck,
  Sparkles,
  TrendingDown,
  TrendingUp,
} from 'lucide-react'

import {
  getAllAssets,
  getAssessments,
  getOverview,
  getRemediationActions,
  getRisks,
  recordUsage,
  type ReminderPage,
  type Asset,
  type Assessment,
  type OverviewData,
  type RemediationAction,
  type Risk,
  type SecurityScore,
  type User,
} from '../services/api'
import { shortDate, todayISO } from '../utils/dates'
import { buildReport, formatDate, type Report } from '../utils/report'
import { SCORE_BAND_LABELS, dailyScores, scoreBand, scoreChanges, type ScoreBand } from '../utils/score'
import { pageName, useWorkspace } from '../workspace'
import Fortress from './Fortress'
import ChartProblem from './charts/ChartProblem'
import Later from './Later'
import MyTasks from './MyTasks'
import NextStep from './NextStep'
import ScoreUp from './ScoreUp'
import { RiskAging, RiskMatrix } from './RiskCharts'
import LoadError from './LoadError'
import { ScoreChart, fetchPagesAhead } from '../utils/parts'
import { useLoading } from '../utils/useLoading'
import type { DeviceStart } from '../utils/thisDevice'

const RANGES = [
  { days: 30, label: '30 days' },
  { days: 90, label: '90 days' },
  { days: 365, label: '12 months' },
] as const

const DELTA_DAYS = 30

const BAND_STYLES: Record<ScoreBand, { className: string; Icon: typeof ShieldCheck }> = {
  strong: { className: 'border-emerald-400/40 bg-emerald-500/10 text-emerald-200', Icon: ShieldCheck },
  good: { className: 'border-emerald-400/40 bg-emerald-500/10 text-emerald-200', Icon: CheckCircle2 },
  fair: { className: 'border-amber-400/40 bg-amber-500/10 text-amber-200', Icon: AlertTriangle },
  weak: { className: 'border-red-400/40 bg-red-500/10 text-red-200', Icon: AlertTriangle },
}

const card = 'rounded-xl border border-slate-800 bg-[#0d1524] p-5'

type Page = 'Asset Inventory' | 'Security Assessments' | 'Risk Register' | 'Remediation' | 'Devices' | 'Online accounts'

function dateTime(value: string) {
  return new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function daysBetween(fromISO: string, toISO: string) {
  const [a, b] = [fromISO, toISO].map((iso) => {
    const [year, month, day] = iso.split('-').map(Number)
    return Date.UTC(year, month - 1, day)
  })
  return Math.round((b - a) / 86_400_000)
}

function plural(count: number, word: string) {
  return `${count} ${word}${count === 1 ? '' : 's'}`
}

function phonesOrTablets(count: number) {
  return `${count} ${count === 1 ? 'phone or tablet' : 'phones or tablets'}`
}

// -----------------------------------------
// Data
// -----------------------------------------

interface RawData {
  assets: Asset[]
  assessments: Assessment[]
  risks: Risk[]
  actions: RemediationAction[]
}

interface Loaded {
  overview: OverviewData
  data: RawData
}

function useOverviewData(refreshKey: number) {
  const [result, setResult] = useState<Loaded | null>(null)
  const loading = useLoading('Unable to load the security score.')
  const { attempt, loaded, failed } = loading
  const [shownKey, setShownKey] = useState(refreshKey)

  useEffect(() => {
    let ignore = false
    Promise.all([getOverview(365), getAllAssets(), getAssessments(), getRisks(), getRemediationActions()])
      .then(([overview, assets, assessments, risks, actions]) => {
        if (ignore) return
        setResult({ overview, data: { assets, assessments, risks, actions } })
        setShownKey(refreshKey)
        loaded()
      })
      .catch((err) => {
        if (ignore) return
        setShownKey(refreshKey)
        failed(err)
      })
    return () => {
      ignore = true
    }
  }, [refreshKey, attempt, loaded, failed])

  return { result, loading, refreshing: loading.busy || shownKey !== refreshKey }
}

// -----------------------------------------
// Score tile
// -----------------------------------------

function Meter({ value, max }: { value: number; max: number }) {
  return (
    <div className="h-2 w-full rounded-full bg-cyan-950" aria-hidden="true">
      <div
        className="h-2 rounded-full bg-cyan-600"
        style={{ width: `${Math.max(0, Math.min(100, (value / max) * 100))}%` }}
      />
    </div>
  )
}

function ScoreTile({
  score,
  up,
  history,
  onNavigate,
}: {
  score: SecurityScore | null
  up: OverviewData['up']
  history: OverviewData['history']
  onNavigate: (page: Page) => void
}) {
  const { say, profile } = useWorkspace()
  if (!score) {
    return (
      <section aria-labelledby="score-heading" className={card}>
        <h2 id="score-heading" className="font-semibold text-white">Security score</h2>
        <p className="mt-4 text-sm leading-6 text-slate-300">
          {say('No score yet. Assess at least one control and Security Hub will score how well the', 'No score yet. Answer one question on the checklist and Security Hub will score how well the')}
          {' '}basics are covered, and track it over time.
        </p>
        <button
          type="button"
          onClick={() => onNavigate('Security Assessments')}
          className="mt-5 inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700"
        >
          {say('Start the assessment', 'Start the checklist')} <ArrowRight size={16} aria-hidden="true" />
        </button>
      </section>
    )
  }

  const band = scoreBand(score.score)
  const { className: bandClass, Icon: BandIcon } = BAND_STYLES[band]

  const days = dailyScores(history, DELTA_DAYS + 1)
  const baseline = days.find((day) => day.score !== null)
  const delta = baseline?.score != null ? score.score - baseline.score : 0
  const since =
    baseline && baseline.date !== days[0].date ? `since ${shortDate(baseline.date)}` : `in the last ${DELTA_DAYS} days`

  const risks = score.open_risks
  const critical = risks.critical ?? 0
  const openRiskCount = critical + risks.high + risks.medium + risks.low
  const parts = [
    {
      name: say('Controls', 'Checklist'),
      value: score.controls_points,
      max: score.controls_max,
      detail:
        `${score.controls_in_place} of ${score.controls_counted} in place` +
        (score.controls_needs_improvement ? `, ${score.controls_needs_improvement} need improvement` : '') +
        (score.controls_not_assessed ? `, ${score.controls_not_assessed} ${say('not assessed', 'not answered')}` : ''),
    },
    ...(score.devices_points === null
      ? []
      : [
          {
            name: 'Devices',
            value: score.devices_points,
            max: score.devices_max,
            detail: [
              score.devices_reporting > 0 &&
                `${score.device_checks_passed} of ${score.device_checks_passed + score.device_checks_failed} checks pass` +
                  ` on ${plural(score.devices_reporting, 'device')}`,
              (score.self_checked_devices ?? 0) > 0 &&
                `${score.self_checks_done ?? 0} of ${(score.self_checks_done ?? 0) + (score.self_checks_not_done ?? 0)}` +
                  ` self-checked items done on ${phonesOrTablets(score.self_checked_devices ?? 0)} (counted at half weight)`,
              (score.self_checks_stale ?? 0) > 0 &&
                `${phonesOrTablets(score.self_checks_stale ?? 0)} to check again`,
            ].filter(Boolean).join('; '),
          },
        ]),
    ...(score.network_points === null
      ? []
      : [
          {
            name: 'Network',
            value: score.network_points,
            max: score.network_max,
            detail: `A tenth of your network score (${score.network_score} of 100)`,
          },
        ]),
    ...(score.accounts_points === null
      ? []
      : [
          {
            name: 'Online accounts',
            value: score.accounts_points,
            max: score.accounts_max,
            detail: 'How well the accounts on your list are protected',
          },
        ]),
    {
      name: 'Open risks',
      value: score.risks_points,
      max: score.risks_max,
      detail: openRiskCount
        ? [critical && `${critical} critical`, risks.high && `${risks.high} high`, risks.medium && `${risks.medium} medium`, risks.low && `${risks.low} low`]
            .filter(Boolean)
            .join(', ') + ' still open'
        : 'No open risks',
    },
    {
      name: 'Follow-through',
      value: score.actions_points,
      max: score.actions_max,
      detail: score.overdue_actions ? `${plural(score.overdue_actions, 'action')} overdue` : 'Nothing overdue',
    },
  ]

  const DeltaIcon = delta > 0 ? TrendingUp : delta < 0 ? TrendingDown : Minus
  const deltaText =
    delta === 0
      ? `No change ${since}`
      : `${delta > 0 ? 'Up' : 'Down'} ${plural(Math.abs(delta), 'point')} ${since}`

  return (
    <section aria-labelledby="score-heading" className={card}>
      <h2 id="score-heading" className="font-semibold text-white">Security score</h2>

      <div className="mt-4 flex flex-wrap items-end gap-x-4 gap-y-2">
        <p className="text-white">
          <span className="text-6xl font-bold tracking-tight">{score.score}</span>
          <span className="ml-1 text-lg text-slate-400">/ 100</span>
        </p>
        <span className={`mb-2 inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm font-medium ${bandClass}`}>
          <BandIcon size={15} aria-hidden="true" />
          {SCORE_BAND_LABELS[band]}
        </span>
      </div>

      <p
        className={`mt-2 flex items-center gap-1.5 text-sm ${
          delta > 0 ? 'text-emerald-300' : delta < 0 ? 'text-amber-300' : 'text-slate-400'
        }`}
      >
        <DeltaIcon size={16} aria-hidden="true" />
        {deltaText}
      </p>

      {up && <ScoreUp now={score.score} up={up} onOpen={onNavigate} />}

      <ul className="mt-6 space-y-4">
        {parts.map((part) => (
          <li key={part.name}>
            <div className="mb-1.5 flex items-baseline justify-between gap-3 text-sm">
              <span className="font-medium text-slate-200">{part.name}</span>
              <span className="text-slate-300">
                {part.value} <span className="text-slate-400">of {part.max}</span>
              </span>
            </div>
            <Meter value={part.value} max={part.max} />
            <p className="mt-1.5 text-xs text-slate-400">{part.detail}</p>
          </li>
        ))}
      </ul>

      <details className="mt-5 text-sm text-slate-300">
        <summary className="cursor-pointer font-medium text-cyan-300 hover:underline">
          How is the score worked out?
        </summary>
        <div className="mt-3 space-y-2 leading-6 text-slate-300">
          <p>
            <strong className="font-semibold text-white">{say('Controls', 'Checklist')} (up to {score.controls_max}):</strong>{' '}
            {say("each baseline control, plus any custom control you've assessed.", "each item on it, plus any you've added yourself.")} In
            place earns full credit, needs improvement earns half. {say("Not applicable controls aren't counted.", "Items that don't apply aren't counted.")}
          </p>
          {score.devices_points === null ? (
            <p>
              <strong className="font-semibold text-white">Devices:</strong> once a computer is paired on the{' '}
              {pageName('Devices', profile)} page, its checks become a part of their own, worth up to 20 points, and the other parts make
              room for it ({say('Controls', 'Checklist')} {45 - score.network_max - score.accounts_max}, Open risks 20).
            </p>
          ) : (
            <p>
              <strong className="font-semibold text-white">Devices (up to {score.devices_max}):</strong> the
              share of checks that pass in each paired device's latest report. Checks that couldn't run
              don't count either way.
            </p>
          )}
          {score.network_points !== null && (
            <p>
              <strong className="font-semibold text-white">Network (up to {score.network_max}):</strong> a tenth of
              the score on the Network page. Controls makes room for it.
            </p>
          )}
          {score.accounts_points !== null && (
            <p>
              <strong className="font-semibold text-white">Online accounts (up to {score.accounts_max}):</strong> mostly
              two-step sign-in, then recovery details and saved codes. Important accounts weigh more, and what you haven’t
              checked yet doesn’t count either way. {say('Controls', 'Checklist')} makes room for it.
            </p>
          )}
          <p>
            <strong className="font-semibold text-white">Open risks (up to {score.risks_max}):</strong> each open or
            in-progress risk costs points: critical or high 10, medium 5, low 2. Mitigated and accepted risks
            cost nothing.
          </p>
          <p>
            <strong className="font-semibold text-white">Follow-through (up to {score.actions_max}):</strong> each
            overdue {say('remediation action', 'task')} costs 5.
          </p>
          <p className="text-slate-400">
            It's a rough guide to direction, not a certification or a guarantee of security.
          </p>
        </div>
      </details>
    </section>
  )
}

// -----------------------------------------
// Fortress or chart
// -----------------------------------------

type ScoreView = 'fortress' | 'chart'
const SCORE_VIEW_KEY = 'securityHub.overview.scoreView'

function readScoreView(): ScoreView {
  try {
    return window.localStorage.getItem(SCORE_VIEW_KEY) === 'chart' ? 'chart' : 'fortress'
  } catch {
    return 'fortress'
  }
}

function ScoreViewSwitch({ view, onChange }: { view: ScoreView; onChange: (view: ScoreView) => void }) {
  return (
    <div role="group" aria-label="Show the score as" className="flex rounded-lg border border-slate-700 p-0.5">
      {(['fortress', 'chart'] as const).map((item) => (
        <button
          key={item}
          type="button"
          aria-pressed={view === item}
          onClick={() => onChange(item)}
          className={`rounded-md px-3 py-1.5 text-xs font-medium ${
            view === item ? 'bg-slate-700 text-white' : 'text-slate-300 hover:text-white'
          }`}
        >
          {item === 'fortress' ? 'Fortress' : 'Chart'}
        </button>
      ))}
    </div>
  )
}

function ScoreViews({
  overview,
  viewer,
  onNavigate,
}: {
  overview: OverviewData
  viewer: string
  onNavigate: (page: Page) => void
}) {
  const [view, setView] = useState<ScoreView>(readScoreView)

  function choose(next: ScoreView) {
    setView(next)
    try {
      window.localStorage.setItem(SCORE_VIEW_KEY, next)
    } catch {
      // Storage can be unavailable (private mode); the switch still works.
    }
  }

  const toggle = <ScoreViewSwitch view={view} onChange={choose} />
  return view === 'fortress' ? (
    <Fortress score={overview.score} viewer={viewer} onNavigate={onNavigate} headerAction={toggle} />
  ) : (
    <ScoreHistory history={overview.history} headerAction={toggle} />
  )
}

// -----------------------------------------
// Score over time
// -----------------------------------------

function ScoreHistory({ history, headerAction }: { history: OverviewData['history']; headerAction?: ReactNode }) {
  const [days, setDays] = useState<number>(30)
  const summaryId = useId()

  const series = useMemo(() => dailyScores(history, days), [history, days])
  const changes = useMemo(() => scoreChanges(history, days), [history, days])
  const known = series.filter((day) => day.score !== null)
  const first = known[0]
  const last = known[known.length - 1]
  const range = RANGES.find((item) => item.days === days)!

  const summary = first && last
    ? first.date === last.date
      ? `Your score is ${last.score}. History starts on ${shortDate(first.date)} and builds up as things change.`
      : `Over the last ${range.label}, your score went from ${first.score} on ${shortDate(first.date)} to ${last.score} today.`
    : 'No score history yet.'

  return (
    <section aria-labelledby="history-heading" className={card}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="history-heading" className="font-semibold text-white">Score over time</h2>
        <div className="flex flex-wrap items-center gap-2">
          {headerAction}
          <div role="group" aria-label="Time range" className="flex rounded-lg border border-slate-700 p-0.5">
            {RANGES.map((item) => (
              <button
                key={item.days}
                type="button"
                aria-pressed={days === item.days}
                onClick={() => setDays(item.days)}
                className={`rounded-md px-3 py-1.5 text-xs font-medium ${
                  days === item.days ? 'bg-slate-700 text-white' : 'text-slate-300 hover:text-white'
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      <p id={summaryId} className="mt-2 text-sm text-slate-400">{summary}</p>

      {known.length > 0 && (
        <figure aria-describedby={summaryId} className="mt-4 h-64">
          <Later waiting={null} problem={<ChartProblem />}>
            <ScoreChart series={series} title={`Security score over the last ${range.label}`} summary={summary} />
          </Later>
        </figure>
      )}

      {changes.length > 0 && (
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer font-medium text-cyan-300 hover:underline">
            Show score changes as a table
          </summary>
          <div
            // Scrolls when long, so keyboard users need to be able to focus it.
            tabIndex={0}
            role="region"
            aria-label="Score changes"
            className="mt-3 max-h-64 overflow-auto rounded-lg border border-slate-800"
          >
            <table className="w-full text-left">
              <caption className="sr-only">Security score changes, last {range.label}</caption>
              <thead className="sticky top-0 bg-slate-900 text-xs uppercase tracking-wide text-slate-400">
                <tr>
                  <th scope="col" className="px-3 py-2 font-semibold">When</th>
                  <th scope="col" className="px-3 py-2 text-right font-semibold">Score</th>
                  <th scope="col" className="px-3 py-2 text-right font-semibold">Change</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 tabular-nums">
                {[...changes].reverse().map((point) => (
                  <tr key={point.recorded_at}>
                    <td className="px-3 py-2 text-slate-300">{dateTime(point.recorded_at)}</td>
                    <td className="px-3 py-2 text-right text-white">{point.score}</td>
                    <td className="px-3 py-2 text-right text-slate-300">
                      {point.change === null ? '—' : point.change > 0 ? `+${point.change}` : point.change}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </section>
  )
}

// -----------------------------------------
// What to do next, and overdue actions
// -----------------------------------------

function NextSteps({ report, onNavigate }: { report: Report; onNavigate: (page: Page) => void }) {
  const { profile } = useWorkspace()
  const today = report.today
  const { total, assessed, unanswered } = report.controls

  return (
    <section aria-labelledby="next-heading" className={card}>
      <div className="flex items-center justify-between gap-3">
        <h2 id="next-heading" className="flex items-center gap-2 font-semibold text-white">
          <ListChecks size={18} className="text-cyan-400" aria-hidden="true" />
          What to do next
        </h2>
        <button
          type="button"
          onClick={() => onNavigate('Remediation')}
          className="inline-flex items-center gap-1 text-sm text-cyan-300 hover:underline"
        >
          {pageName('Remediation', profile)} <ArrowRight size={14} aria-hidden="true" />
        </button>
      </div>

      {report.nextActions.length === 0 && unanswered > 0 ? (
        <div className="mt-4 text-sm text-slate-300">
          <p className="flex items-start gap-2">
            <Circle size={16} className="mt-0.5 shrink-0 text-slate-500" aria-hidden="true" />
            {assessed ? 'Finish' : 'Start with'} the checklist: {unanswered} of {total} items have no answer yet, so we
            can't tell what needs doing.
          </p>
          <button
            type="button"
            onClick={() => onNavigate('Security Assessments')}
            className="mt-2 inline-flex items-center gap-1 pl-6 font-medium text-cyan-300 hover:underline"
          >
            Open the checklist <ArrowRight size={14} aria-hidden="true" />
          </button>
        </div>
      ) : report.nextActions.length === 0 ? (
        <p className="mt-4 flex items-center gap-2 text-sm text-slate-300">
          <CheckCircle2 size={16} className="text-emerald-400" aria-hidden="true" />
          Nothing urgent. Keep your assessments up to date.
        </p>
      ) : (
        <ol className="mt-4 space-y-3">
          {report.nextActions.map((item, index) => (
            <li key={`${item.title}-${index}`} className="flex gap-3 rounded-lg border border-slate-800 p-3">
              <span
                aria-hidden="true"
                className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-slate-800 text-xs font-semibold text-slate-200"
              >
                {index + 1}
              </span>
              <div className="min-w-0">
                <p className="break-words text-sm font-medium text-white">{item.title}</p>
                <p className="mt-0.5 break-words text-xs text-slate-400">{item.reason}</p>
                <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-300">
                  {item.overdue && item.dueDate && (
                    <span className="inline-flex items-center gap-1 font-medium text-red-300">
                      <AlertTriangle size={13} aria-hidden="true" />
                      Overdue since {formatDate(item.dueDate)}
                    </span>
                  )}
                  {!item.overdue && item.dueDate && <span>Due {formatDate(item.dueDate)}</span>}
                  {item.owner && <span>Owner: {item.owner}</span>}
                  {!item.planned && <span className="text-amber-200">Not planned yet</span>}
                </p>
              </div>
            </li>
          ))}
        </ol>
      )}
      <p className="mt-3 text-xs text-slate-400">
        Ranked the same way as the Reports page, as of {formatDate(today)}.
      </p>
    </section>
  )
}

const OVERDUE_SHOWN = 5

function OverdueActions({ report, onNavigate }: { report: Report; onNavigate: (page: Page) => void }) {
  const { profile } = useWorkspace()
  const overdue = report.actions.open.filter(
    (action) => action.due_date && action.due_date < report.today,
  )
  const nothingPlanned = report.actions.open.length + report.actions.done === 0

  return (
    <section aria-labelledby="overdue-heading" className={card}>
      <div className="flex items-center justify-between gap-3">
        <h2 id="overdue-heading" className="flex items-center gap-2 font-semibold text-white">
          <CalendarClock size={18} className="text-amber-400" aria-hidden="true" />
          Overdue actions
          {overdue.length > 0 && (
            <span className="rounded-full bg-red-500/15 px-2 py-0.5 text-xs font-semibold text-red-200">
              {overdue.length}
            </span>
          )}
        </h2>
        {overdue.length > 0 && (
          <button
            type="button"
            onClick={() => onNavigate('Remediation')}
            className="inline-flex items-center gap-1 text-sm text-cyan-300 hover:underline"
          >
            {pageName('Remediation', profile)} <ArrowRight size={14} aria-hidden="true" />
          </button>
        )}
      </div>

      {nothingPlanned ? (
        <p className="mt-4 text-sm text-slate-300">No actions planned yet.</p>
      ) : overdue.length === 0 ? (
        <p className="mt-4 flex items-center gap-2 text-sm text-slate-300">
          <CheckCircle2 size={16} className="text-emerald-400" aria-hidden="true" />
          Nothing overdue.
        </p>
      ) : (
        <>
          <ul className="mt-4 divide-y divide-slate-800 rounded-lg border border-slate-800">
            {overdue.slice(0, OVERDUE_SHOWN).map((action) => {
              const late = daysBetween(action.due_date!, report.today)
              return (
                <li key={action.id} className="flex flex-col gap-1 p-3 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0">
                    <p className="break-words text-sm font-medium text-white">{action.title}</p>
                    <p className="text-xs text-slate-400">
                      {action.owner ? `Owner: ${action.owner} · ` : 'No owner · '}
                      Due {formatDate(action.due_date!)}
                    </p>
                  </div>
                  <span className="shrink-0 text-xs font-medium text-red-300">
                    {plural(late, 'day')} overdue
                  </span>
                </li>
              )
            })}
          </ul>
          {overdue.length > OVERDUE_SHOWN && (
            <p className="mt-3 text-xs text-slate-400">
              And {overdue.length - OVERDUE_SHOWN} more on the {pageName('Remediation', profile)} page.
            </p>
          )}
        </>
      )}
    </section>
  )
}

// -----------------------------------------
// Overview insights
// -----------------------------------------

// -----------------------------------------
// Getting started
// -----------------------------------------

// Sent at most once per account per page load; the server counts each once per workspace.
const guideEventsSent = new Set<string>()

function recordGuideOnce(email: string, event: 'guide_started' | 'guide_finished') {
  const key = `${email}:${event}`
  if (guideEventsSent.has(key)) return
  guideEventsSent.add(key)
  recordUsage(event)
}

/** Whether each of the three first steps is done. */
const started = (report: Report) => [
  report.assets.total > 0,
  report.controls.total > 0 && report.controls.assessed >= report.controls.total,
  report.controls.assessed > 0 && report.controls.unplanned === 0,
]

/** Usage counts for the admin, also while "Getting started" is folded away (once per workspace; the server ignores repeats). */
function GuideCounts({ report, email }: { report: Report; email: string }) {
  const remaining = started(report).filter((done) => !done).length
  useEffect(() => {
    if (remaining < 3) recordGuideOnce(email, 'guide_started')
    if (remaining === 0) recordGuideOnce(email, 'guide_finished')
  }, [email, remaining])
  return null
}

function GettingStarted({
  report,
  onNavigate,
}: {
  report: Report
  onNavigate: (page: Page) => void
}) {
  const { profile } = useWorkspace()
  const personal = profile === 'personal'
  const { total, assessed, attention, unplanned } = report.controls
  const [listed, answered, plannedAll] = started(report)

  const steps = [
    {
      title: personal ? 'List your phones, computers and tablets' : 'List your devices and systems',
      detail: report.assets.total
        ? `${plural(report.assets.total, personal ? 'device' : 'asset')} listed`
        : personal
          ? 'So you know what needs updates, a screen lock and a backup.'
          : 'So you know what needs protecting and who looks after it.',
      done: listed,
      action: `Open ${pageName('Asset Inventory', profile)}`,
      page: 'Asset Inventory' as const,
    },
    {
      title: 'Go through the checklist',
      detail: `${assessed} of ${total} answered. Each answer updates your score.`,
      done: answered,
      action: assessed ? 'Continue the checklist' : 'Start the checklist',
      page: 'Security Assessments' as const,
    },
    {
      title: 'Plan fixes for the gaps',
      detail: attention
        ? unplanned
          ? `${unplanned} of the ${plural(attention, 'item')} that need${attention === 1 ? 's' : ''} attention ${unplanned === 1 ? 'has' : 'have'} no plan yet. Add an action for each, with a due date.`
          : `${plural(attention, 'item')} need${attention === 1 ? 's' : ''} attention, and ${attention === 1 ? 'it has' : 'all have'} a plan.`
        : 'Anything marked "not in place" or "needs improvement" shows up here to plan.',
      done: plannedAll,
      action: `Open ${pageName('Remediation', profile)}`,
      page: 'Remediation' as const,
    },
  ]

  const remaining = steps.filter((step) => !step.done).length
  if (remaining === 0) return null

  return (
    <section aria-labelledby="start-heading" className={card}>
      <h2 id="start-heading" className="font-semibold text-white">Getting started</h2>
      <p className="mt-1 text-sm text-slate-400">
        {3 - remaining} of 3 steps done. This disappears once they're all done.
      </p>
      <ol className="mt-4 grid gap-3 lg:grid-cols-3">
        {steps.map((step, index) => (
          <li
            key={step.title}
            className={`flex flex-col rounded-lg border p-4 ${
              step.done ? 'border-emerald-400/30 bg-emerald-500/5' : 'border-slate-700'
            }`}
          >
            <p className="flex items-start gap-2 text-sm font-medium text-white">
              {step.done ? (
                <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-emerald-400" aria-hidden="true" />
              ) : (
                <Circle size={18} className="mt-0.5 shrink-0 text-slate-500" aria-hidden="true" />
              )}
              <span>
                <span className="sr-only">Step {index + 1}, {step.done ? 'done' : 'to do'}: </span>
                {step.title}
              </span>
            </p>
            <p className="mt-1.5 flex-1 pl-[26px] text-xs leading-5 text-slate-400">{step.detail}</p>
            {!step.done && (
              <button
                type="button"
                onClick={() => onNavigate(step.page)}
                className="mt-3 inline-flex items-center gap-1 self-start pl-[26px] text-sm font-medium text-cyan-300 hover:underline"
              >
                {step.action} <ArrowRight size={14} aria-hidden="true" />
              </button>
            )}
          </li>
        ))}
      </ol>
    </section>
  )
}

// Folded until someone asks for it, and then it stays that way on this browser.
const OPEN_KEY = 'securityHub.overview.open'

function readOpen() {
  try {
    return window.localStorage.getItem(OPEN_KEY) === 'yes'
  } catch {
    return false
  }
}

export default function OverviewInsights({
  refreshKey,
  onNavigate,
  user,
  onChanged,
  onOpenWrapped,
  onOpenStep,
  onCheck,
  onHacked,
  children,
}: {
  refreshKey: number
  onNavigate: (page: Page) => void
  user: Pick<User, 'name' | 'email' | 'role'>
  /** Called after a change made here (marking a task done), to reload. */
  onChanged: () => void
  /** Opens Security Wrapped, the look back at a month. */
  onOpenWrapped?: () => void
  /** Opens what the next step is about. */
  onOpenStep: (page: ReminderPage) => void
  /** Straight into checking a first device. */
  onCheck: (start: DeviceStart) => void
  onHacked: () => void
  /** What else belongs on the Overview, folded away with the rest. */
  children?: ReactNode
}) {
  const { result, loading, refreshing } = useOverviewData(refreshKey)
  const [open, setOpen] = useState(readOpen)
  const restId = useId()
  const { profile, say } = useWorkspace()
  const report = useMemo(
    () => (result ? buildReport({ ...result.data, today: todayISO(), profile }) : null),
    [result, profile],
  )

  // Only now: any earlier, on a slow connection, they'd hold up what this page is waiting for.
  const ready = result !== null
  useEffect(() => {
    if (ready) void fetchPagesAhead()
  }, [ready])

  function toggle() {
    setOpen(!open)
    try {
      window.localStorage.setItem(OPEN_KEY, open ? 'no' : 'yes')
    } catch {
      // Storage can be unavailable (private mode); the button still works.
    }
  }

  const score = result?.overview.score
  return (
    <div className="space-y-5">
      <NextStep refreshKey={refreshKey} owner={user.role === 'owner'} onOpen={onOpenStep} onCheck={onCheck} onHacked={onHacked} onChanged={onChanged} />
      <LoadError loading={loading} />
      {!result && !loading.error && <p role="status" className="text-sm text-slate-400">Loading your security score…</p>}

      {(result || loading.error) && (
        <button
          type="button"
          aria-expanded={open}
          aria-controls={restId}
          onClick={toggle}
          className="group flex min-h-14 w-full items-center justify-between gap-3 rounded-xl border border-slate-800 bg-[#0d1524] px-5 py-3 text-left"
        >
          <span className="text-sm text-slate-200">
            {result && (score
              ? <>Security score <strong className="ml-1 text-lg text-white">{score.score}</strong> of 100, {SCORE_BAND_LABELS[scoreBand(score.score)].toLowerCase()}.{result.overview.up && result.overview.up.things.length > 0
                && <span className="text-slate-400"> {result.overview.up.things.length === 1 ? 'One thing' : `${result.overview.up.things.length} things`} would bring it to {result.overview.up.score}.</span>}</>
              : `No security score yet. ${say('Assess one control', 'Answer one question on the checklist')} to get one.`)}
            {!result && 'Your security score couldn’t be loaded'}
          </span>
          <span className="flex shrink-0 items-center gap-1.5 text-sm font-medium text-cyan-300 group-hover:underline">
            {open ? 'Show less' : 'Show everything'}
            <ChevronDown size={18} className={`transition-transform motion-reduce:transition-none ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
          </span>
        </button>
      )}

      {report && <GuideCounts report={report} email={user.email} />}
      <div id={restId} hidden={!open} className="space-y-5">
        {open && report && result && (
          <div className={`space-y-5 transition-opacity ${refreshing ? 'opacity-60' : ''}`} aria-busy={refreshing}>
            <GettingStarted report={report} onNavigate={onNavigate} />

            {onOpenWrapped && (
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={onOpenWrapped}
                  className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-4 py-2 text-sm font-medium text-slate-100 hover:bg-slate-800"
                >
                  <Sparkles size={16} className="text-cyan-300" aria-hidden="true" /> Your month in security
                </button>
              </div>
            )}

            <div className="grid gap-5 xl:grid-cols-3">
              <ScoreTile score={result.overview.score} up={result.overview.up} history={result.overview.history} onNavigate={onNavigate} />
              <div className="xl:col-span-2">
                <ScoreViews overview={result.overview} viewer={user.email} onNavigate={onNavigate} />
              </div>
            </div>

            <div className="grid gap-5 xl:grid-cols-2">
              <MyTasks
                report={report}
                user={user}
                onChanged={onChanged}
                onOpenRemediation={() => onNavigate('Remediation')}
              />
              <NextSteps report={report} onNavigate={onNavigate} />
            </div>
            {/* Empty charts say nothing, so they come with the first risk. */}
            {result.data.risks.length > 0 && (
              <div className="grid gap-5 xl:grid-cols-2">
                <RiskMatrix risks={result.data.risks} onOpenRegister={() => onNavigate('Risk Register')} />
                <RiskAging risks={result.data.risks} onOpenRegister={() => onNavigate('Risk Register')} />
              </div>
            )}
            <div className="grid gap-5 xl:grid-cols-2">
              <OverdueActions report={report} onNavigate={onNavigate} />
            </div>
          </div>
        )}
        {open && children}
      </div>
    </div>
  )
}
