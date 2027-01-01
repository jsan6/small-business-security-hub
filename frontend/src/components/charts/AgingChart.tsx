import { Bar, BarChart, CartesianGrid, Tooltip, XAxis, YAxis } from 'recharts'

import { RISK_LEVELS, RISK_LEVEL_COLORS, RISK_LEVEL_LABELS, formatScore } from '../../utils/risks'
import { Swatch, type BucketRow } from '../RiskCharts'
import { AXIS_TEXT, GRID_COLOR, SURFACE } from './colors'

function plural(count: number, word: string) {
  return `${count} ${word}${count === 1 ? '' : 's'}`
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

export default function AgingChart({ rows, summary }: { rows: BucketRow[]; summary: string }) {
  return (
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
  )
}
