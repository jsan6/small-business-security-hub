import { CartesianGrid, Line, LineChart, Tooltip, XAxis, YAxis } from 'recharts'

import { shortDate } from '../../utils/dates'
import type { DailyScore } from '../../utils/score'
import { AXIS_TEXT, GRID_COLOR, LINE_COLOR, SURFACE } from './colors'

interface ChartTooltipProps {
  active?: boolean
  payload?: ReadonlyArray<{ value?: unknown }>
  label?: unknown
}

function ChartTooltip({ active, payload, label }: ChartTooltipProps) {
  const value = payload?.[0]?.value
  if (!active || typeof value !== 'number') return null

  return (
    <div className="rounded-lg border border-line bg-sunken px-3 py-2 text-sm shadow-lg">
      <p className="font-semibold text-ink">{value} / 100</p>
      <p className="text-xs text-quiet">{shortDate(String(label))}</p>
    </div>
  )
}

export default function ScoreChart({ series, title, summary }: { series: DailyScore[]; title: string; summary: string }) {
  return (
    <LineChart
      responsive
      title={title}
      desc={summary}
      data={series}
      margin={{ top: 12, right: 36, bottom: 0, left: -12 }}
      style={{ width: '100%', height: '100%' }}
    >
        <CartesianGrid vertical={false} stroke={GRID_COLOR} strokeWidth={1} />
        <XAxis
          dataKey="date"
          tickFormatter={shortDate}
          tick={{ fill: AXIS_TEXT, fontSize: 12 }}
          tickLine={false}
          axisLine={{ stroke: GRID_COLOR }}
          interval="preserveStartEnd"
          minTickGap={32}
        />
        <YAxis
          domain={[0, 100]}
          ticks={[0, 25, 50, 75, 100]}
          tick={{ fill: AXIS_TEXT, fontSize: 12 }}
          tickLine={false}
          axisLine={false}
          width={44}
        />
        <Tooltip
          content={(props) => (
            <ChartTooltip active={props.active} payload={props.payload} label={props.label} />
          )}
          cursor={{ stroke: 'var(--line-strong)', strokeWidth: 1 }}
          isAnimationActive={false}
        />
        <Line
          type="stepAfter"
          dataKey="score"
          name="Security score"
          stroke={LINE_COLOR}
          strokeWidth={2}
          strokeLinejoin="round"
          strokeLinecap="round"
          dot={false}
          activeDot={{ r: 5, fill: LINE_COLOR, stroke: SURFACE, strokeWidth: 2 }}
          connectNulls={false}
          isAnimationActive={false}
          label={({ x, y, index, value }) =>
            index === series.length - 1 && value !== null && value !== undefined ? (
              <text x={Number(x) + 8} y={Number(y)} dy={4} fill="var(--ink)" fontSize={13} fontWeight={600}>
                {value}
              </text>
            ) : null
          }
        />
    </LineChart>
  )
}
