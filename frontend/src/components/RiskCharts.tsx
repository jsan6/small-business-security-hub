import { useId, useMemo, useState } from 'react'
import { ArrowRight, CheckCircle2, Grid3x3, Hourglass } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, Tooltip, XAxis, YAxis } from 'recharts'

import type { Risk } from '../services/api'
import {
  RISK_LEVELS,
  RISK_LEVEL_COLORS,
  RISK_LEVEL_INK,
  RISK_LEVEL_LABELS,
  daysSinceUpdate,
  isOpenRisk,
  levelForScore,
  riskLevel,
  riskScore,
  type RiskLevel,
  type RiskRating,
} from '../utils/risks'

const card = 'rounded-xl border border-slate-800 bg-[#0d1524] p-5'
const SURFACE = '#0d1524'
const GRID_COLOR = '#1e293b'
const AXIS_TEXT = '#94a3b8'

const RATING_LABELS: Record<RiskRating, string> = { low: 'Low', medium: 'Medium', high: 'High' }
const LIKELIHOOD_ROWS: RiskRating[] = ['high', 'medium', 'low'] // most likely at the top
const IMPACT_COLUMNS: RiskRating[] = ['low', 'medium', 'high']

function plural(count: number, word: string) {
  return `${count} ${word}${count === 1 ? '' : 's'}`
}

function levelCounts(risks: Risk[]) {
  const counts: Record<RiskLevel, number> = { critical: 0, high: 0, medium: 0, low: 0 }
  for (const risk of risks) counts[riskLevel(risk)] += 1
  return counts
}

function countsSentence(counts: Record<RiskLevel, number>) {
  return RISK_LEVELS.filter((level) => counts[level])
    .map((level) => `${counts[level]} ${RISK_LEVEL_LABELS[level].toLowerCase()}`)
    .join(', ')
}

function Swatch({ level }: { level: RiskLevel }) {
  return (
    <span
      aria-hidden="true"
      className="inline-block h-3 w-3 shrink-0 rounded-sm"
      style={{ backgroundColor: RISK_LEVEL_COLORS[level] }}
    />
  )
}

function Legend({ counts }: { counts?: Record<RiskLevel, number> }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-slate-300" aria-label="Risk levels">
      {RISK_LEVELS.map((level) => (
        <li key={level} className="inline-flex items-center gap-1.5">
          <Swatch level={level} />
          {RISK_LEVEL_LABELS[level]}
          {counts && <span className="tabular-nums text-slate-400">{counts[level]}</span>}
        </li>
      ))}
    </ul>
  )
}

function OpenRiskLink({ onOpen }: { onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="inline-flex items-center gap-1 text-sm text-cyan-300 hover:underline"
    >
      Risk Register <ArrowRight size={14} aria-hidden="true" />
    </button>
  )
}

// -----------------------------------------
// Risk matrix
// -----------------------------------------

export function RiskMatrix({ risks, onOpenRegister }: { risks: Risk[]; onOpenRegister: () => void }) {
  const open = useMemo(() => risks.filter(isOpenRisk), [risks])
  const [selected, setSelected] = useState<{ likelihood: RiskRating; impact: RiskRating } | null>(null)
  const summaryId = useId()

  const cell = (likelihood: RiskRating, impact: RiskRating) =>
    open.filter((risk) => risk.likelihood === likelihood && risk.impact === impact)

  const counts = levelCounts(open)
  const summary = open.length
    ? `${plural(open.length, 'open risk')}: ${countsSentence(counts)}.`
    : 'No open risks.'

  const selectedRisks = selected ? cell(selected.likelihood, selected.impact) : []

  return (
    <section aria-labelledby="matrix-heading" className={card}>
      <div className="flex items-center justify-between gap-3">
        <h2 id="matrix-heading" className="flex items-center gap-2 font-semibold text-white">
          <Grid3x3 size={18} className="text-cyan-400" aria-hidden="true" />
          Risk matrix
        </h2>
        <OpenRiskLink onOpen={onOpenRegister} />
      </div>
      <p id={summaryId} className="mt-1 text-sm text-slate-400">
        {summary} Open and in-progress risks by likelihood and impact.
      </p>

      <div className="mt-4 flex gap-2">
        {/* Vertical axis title */}
        <div className="flex w-5 shrink-0 items-center justify-center" aria-hidden="true">
          <span className="-rotate-90 whitespace-nowrap text-xs font-medium uppercase tracking-wide text-slate-400">
            Likelihood
          </span>
        </div>

        <table className="w-full table-fixed border-separate" style={{ borderSpacing: 4 }} aria-describedby={summaryId}>
          <caption className="sr-only">
            Open risks by likelihood (rows) and impact (columns). Select a cell to list its risks.
          </caption>
          <thead className="sr-only">
            <tr>
              <td />
              {IMPACT_COLUMNS.map((impact) => (
                <th key={impact} scope="col">{RATING_LABELS[impact]} impact</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {LIKELIHOOD_ROWS.map((likelihood) => (
              <tr key={likelihood}>
                <th scope="row" className="w-16 pr-1 text-right text-xs font-medium text-slate-300">
                  {RATING_LABELS[likelihood]}
                  <span className="sr-only"> likelihood</span>
                </th>
                {IMPACT_COLUMNS.map((impact) => {
                  const level = riskLevel({ likelihood, impact })
                  const count = cell(likelihood, impact).length
                  const isSelected = selected?.likelihood === likelihood && selected?.impact === impact
                  const color = RISK_LEVEL_COLORS[level]
                  const filled = count > 0
                  const label = `${RATING_LABELS[likelihood]} likelihood, ${RATING_LABELS[impact].toLowerCase()} impact: ${RISK_LEVEL_LABELS[level]}, ${plural(count, 'open risk')}`
                  const style = filled
                    ? { backgroundColor: color, color: RISK_LEVEL_INK[level] }
                    : { backgroundColor: `${color}1f`, boxShadow: `inset 0 0 0 1px ${color}66` }
                  return (
                    <td key={impact} className="p-0">
                      <button
                        type="button"
                        disabled={!filled}
                        aria-pressed={filled ? isSelected : undefined}
                        aria-label={label}
                        title={label}
                        onClick={() => setSelected(isSelected ? null : { likelihood, impact })}
                        style={style}
                        className={`flex h-16 w-full flex-col items-center justify-center rounded-md transition sm:h-20 ${
                          filled ? 'hover:brightness-110' : 'cursor-default text-slate-300'
                        } ${isSelected ? 'outline outline-2 outline-offset-2 outline-white' : ''}`}
                      >
                        <span className="text-xl font-bold tabular-nums leading-none sm:text-2xl">{count}</span>
                        <span className="mt-1 text-[11px] font-semibold uppercase tracking-wide">
                          {RISK_LEVEL_LABELS[level]}
                        </span>
                      </button>
                    </td>
                  )
                })}
              </tr>
            ))}
            <tr aria-hidden="true">
              <td />
              {IMPACT_COLUMNS.map((impact) => (
                <td key={impact} className="pt-1 text-center text-xs font-medium text-slate-300">
                  {RATING_LABELS[impact]}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
      <p className="mt-1 pl-[5.5rem] text-center text-xs font-medium uppercase tracking-wide text-slate-400" aria-hidden="true">
        Impact
      </p>

      <div className="mt-4">
        <Legend counts={counts} />
      </div>

      {selected && selectedRisks.length > 0 && (
        <div className="mt-4 rounded-lg border border-slate-800 p-3" aria-live="polite">
          <p className="text-xs font-medium text-slate-400">
            {RATING_LABELS[selected.likelihood]} likelihood × {RATING_LABELS[selected.impact].toLowerCase()} impact
          </p>
          <ul className="mt-2 space-y-1 text-sm text-slate-200">
            {selectedRisks.map((risk) => (
              <li key={risk.id} className="break-words">{risk.title}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

// -----------------------------------------
// Risk aging
// -----------------------------------------

const AGE_BUCKETS = [
  { label: '0–30 days', max: 30 },
  { label: '31–60 days', max: 60 },
  { label: '61–90 days', max: 90 },
  { label: 'Over 90 days', max: Infinity },
] as const

type BucketRow = { bucket: string; total: number; avgScore: number | null } & Record<RiskLevel, number>

function bucketFor(days: number) {
  return AGE_BUCKETS.findIndex((bucket) => days <= bucket.max)
}

function formatScore(value: number) {
  return value.toFixed(1).replace(/\.0$/, '')
}

interface AgingTooltipProps {
  active?: boolean
  payload?: ReadonlyArray<{ payload?: BucketRow }>
}

function AgingTooltip({ active, payload }: AgingTooltipProps) {
  const row = payload?.[0]?.payload
  if (!active || !row) return null
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm shadow-lg">
      <p className="font-semibold text-white">Last updated {row.bucket} ago</p>
      <ul className="mt-1 space-y-0.5 text-xs text-slate-300">
        {RISK_LEVELS.filter((level) => row[level]).map((level) => (
          <li key={level} className="flex items-center gap-1.5">
            <Swatch level={level} />
            {RISK_LEVEL_LABELS[level]}: {row[level]}
          </li>
        ))}
      </ul>
      <p className="mt-1 text-xs text-slate-400">
        {plural(row.total, 'risk')}
        {row.avgScore !== null && ` · avg. score ${formatScore(row.avgScore)} of 9`}
      </p>
    </div>
  )
}

export function RiskAging({ risks, onOpenRegister }: { risks: Risk[]; onOpenRegister: () => void }) {
  const summaryId = useId()

  const entries = useMemo(() => {
    const now = new Date()
    return risks
      .filter(isOpenRisk)
      .map((risk) => ({ risk, days: daysSinceUpdate(risk, now), score: riskScore(risk), level: riskLevel(risk) }))
      .sort((a, b) => b.days - a.days || b.score - a.score)
  }, [risks])

  const rows: BucketRow[] = AGE_BUCKETS.map((bucket, index) => {
    const inBucket = entries.filter((entry) => bucketFor(entry.days) === index)
    const row: BucketRow = {
      bucket: bucket.label,
      total: inBucket.length,
      avgScore: inBucket.length ? inBucket.reduce((sum, entry) => sum + entry.score, 0) / inBucket.length : null,
      critical: 0,
      high: 0,
      medium: 0,
      low: 0,
    }
    for (const entry of inBucket) row[entry.level] += 1
    return row
  })

  const count = entries.length
  const avgScore = count ? entries.reduce((sum, entry) => sum + entry.score, 0) / count : 0
  const avgDays = count ? Math.round(entries.reduce((sum, entry) => sum + entry.days, 0) / count) : 0
  const avgLevel = levelForScore(avgScore)
  const stale = entries.filter((entry) => entry.days > 90).length

  const summary = count
    ? `${plural(count, 'open risk')}, last updated ${plural(avgDays, 'day')} ago on average. ` +
      (stale ? `${plural(stale, 'risk')} not updated in over 90 days.` : 'None untouched for over 90 days.')
    : 'No open risks.'

  return (
    <section aria-labelledby="aging-heading" className={card}>
      <div className="flex items-center justify-between gap-3">
        <h2 id="aging-heading" className="flex items-center gap-2 font-semibold text-white">
          <Hourglass size={18} className="text-cyan-400" aria-hidden="true" />
          Risk aging
        </h2>
        <OpenRiskLink onOpen={onOpenRegister} />
      </div>
      <p id={summaryId} className="mt-1 text-sm text-slate-400">{summary}</p>

      {count === 0 ? (
        <p className="mt-4 flex items-center gap-2 text-sm text-slate-300">
          <CheckCircle2 size={16} className="text-emerald-400" aria-hidden="true" />
          Nothing to age. Open risks show up here by how long since they were updated.
        </p>
      ) : (
        <>
          <dl className="mt-4 grid grid-cols-2 gap-3">
            <div className="rounded-lg border border-slate-800 p-3">
              <dt className="text-xs font-medium text-slate-400">Avg. risk score</dt>
              <dd className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="text-2xl font-bold text-white">{formatScore(avgScore)}</span>
                <span className="text-sm text-slate-400">of 9</span>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 px-2 py-0.5 text-xs font-medium text-slate-200">
                  <Swatch level={avgLevel} />
                  {RISK_LEVEL_LABELS[avgLevel]}
                </span>
              </dd>
            </div>
            <div className="rounded-lg border border-slate-800 p-3">
              <dt className="text-xs font-medium text-slate-400">Avg. days since updated</dt>
              <dd className="mt-1 flex items-baseline gap-2">
                <span className="text-2xl font-bold text-white">{avgDays}</span>
                <span className="text-sm text-slate-400">{avgDays === 1 ? 'day' : 'days'}</span>
              </dd>
            </div>
          </dl>

          <figure aria-describedby={summaryId} className="mt-4 h-56">
            <BarChart
              responsive
              title="Open risks by days since last updated"
              desc={summary}
              data={rows}
              margin={{ top: 8, right: 8, bottom: 0, left: -20 }}
              style={{ width: '100%', height: '100%' }}
              barCategoryGap="22%"
            >
              <CartesianGrid vertical={false} stroke={GRID_COLOR} strokeWidth={1} />
              <XAxis
                dataKey="bucket"
                tick={{ fill: AXIS_TEXT, fontSize: 12 }}
                tickLine={false}
                axisLine={{ stroke: GRID_COLOR }}
                interval={0}
              />
              <YAxis
                allowDecimals={false}
                tick={{ fill: AXIS_TEXT, fontSize: 12 }}
                tickLine={false}
                axisLine={false}
                width={44}
              />
              <Tooltip
                content={(props) => <AgingTooltip active={props.active} payload={props.payload} />}
                cursor={{ fill: 'rgba(148, 163, 184, 0.08)' }}
                isAnimationActive={false}
              />
              {/* Most severe at the baseline; a surface stroke keeps a gap between segments. */}
              {RISK_LEVELS.map((level) => (
                <Bar
                  key={level}
                  dataKey={level}
                  name={RISK_LEVEL_LABELS[level]}
                  stackId="age"
                  fill={RISK_LEVEL_COLORS[level]}
                  stroke={SURFACE}
                  strokeWidth={2}
                  isAnimationActive={false}
                />
              ))}
            </BarChart>
          </figure>

          <div className="mt-3">
            <Legend />
          </div>

          <details className="mt-4 text-sm">
            <summary className="cursor-pointer font-medium text-cyan-300 hover:underline">
              Show open risks as a table
            </summary>
            <div
              tabIndex={0}
              role="region"
              aria-label="Open risks by days since updated"
              className="mt-3 max-h-64 overflow-auto rounded-lg border border-slate-800"
            >
              <table className="w-full text-left">
                <caption className="sr-only">Open risks, longest since updated first</caption>
                <thead className="sticky top-0 bg-slate-900 text-xs uppercase tracking-wide text-slate-400">
                  <tr>
                    <th scope="col" className="px-3 py-2 font-semibold">Risk</th>
                    <th scope="col" className="px-3 py-2 font-semibold">Level</th>
                    <th scope="col" className="px-3 py-2 text-right font-semibold">Score</th>
                    <th scope="col" className="px-3 py-2 text-right font-semibold">Days since updated</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800 tabular-nums">
                  {entries.map((entry) => (
                    <tr key={entry.risk.id}>
                      <td className="break-words px-3 py-2 text-slate-200">{entry.risk.title}</td>
                      <td className="px-3 py-2 text-slate-300">
                        <span className="inline-flex items-center gap-1.5">
                          <Swatch level={entry.level} />
                          {RISK_LEVEL_LABELS[entry.level]}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right text-white">{entry.score}</td>
                      <td className="px-3 py-2 text-right text-slate-300">{entry.days}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </section>
  )
}
