import { useEffect, useState } from 'react'
import { BarChart3 } from 'lucide-react'

import { getUsage, type UsageEventTotals, type UsageSummary } from '../services/api'
import LoadError from './LoadError'
import { useLoading } from '../utils/useLoading'

/** In the order they're shown. Events the page doesn't know are left out. */
const LABELS: [string, string][] = [
  ['guide_started', 'Getting started guide started'],
  ['guide_finished', 'Getting started guide finished'],
  ['phone_check_started', 'Phone checks opened'],
  ['phone_check_finished', 'Phone checks finished'],
  ['asset_added', 'Assets added'],
  ['computer_paired', 'Computers paired'],
  ['phone_added', 'Phones and tablets added'],
  ['task_done', 'Remediation tasks done'],
  ['control_in_place', 'Controls moved to in place'],
]

const ONCE_PER_WORKSPACE = new Set(['guide_started', 'guide_finished'])

function shortDate(value: string) {
  return new Date(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

/** Eight thin bars, oldest week first. The numbers are in the text beside it for screen readers. */
function Trend({ item, weekStarts }: { item: UsageEventTotals; weekStarts: string[] }) {
  const highest = Math.max(1, ...item.weekly)
  const described = item.weekly
    .map((count, index) => `week of ${shortDate(weekStarts[index])}: ${count}`)
    .join(', ')

  return (
    <div className="flex items-center gap-3">
      <div className="flex h-8 items-end gap-0.5" aria-hidden="true">
        {item.weekly.map((count, index) => (
          <span
            key={index}
            className={`w-2 rounded-t-sm ${count ? 'bg-cyan-400' : 'bg-slate-700'}`}
            style={{ height: count ? `${Math.max(12, (count / highest) * 100)}%` : '2px' }}
          />
        ))}
      </div>
      <span className="sr-only">Weekly, oldest first: {described}</span>
    </div>
  )
}

/** Usage counts across every workspace, for the server's admin. Totals only. */
export default function UsageCounts() {
  const [usage, setUsage] = useState<UsageSummary | null>(null)
  const loading = useLoading('Unable to load usage counts.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let ignore = false

    getUsage()
      .then((data) => {
        if (ignore) return
        setUsage(data)
        loaded()
      })
      .catch((err) => {
        if (!ignore) failed(err)
      })

    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed])

  const byEvent = new Map(usage?.events.map((item) => [item.event, item]))
  const rows = LABELS.flatMap(([event, label]) => {
    const item = byEvent.get(event)
    return item ? [{ label, item }] : []
  })

  return (
    <section aria-labelledby="usage-heading" className="space-y-4">
      <div>
        <h2 id="usage-heading" className="flex items-center gap-2 text-lg font-semibold text-white">
          <BarChart3 size={19} aria-hidden="true" />
          Usage
        </h2>
        <p className="mt-1 max-w-3xl text-sm leading-6 text-slate-400">
          Counted in this server’s own database, with no outside trackers. Each count is only what happened and when,
          never who did it or what they entered. The Getting started guide counts once per workspace.
        </p>
      </div>

      <LoadError loading={loading} />

      {!usage && !loading.error && (
        <p role="status" className="text-sm text-slate-400">Loading…</p>
      )}

      {usage && (
        <div className="@container relative overflow-x-auto rounded-lg border border-slate-800">
          <table className="@max-2xl:stacked-table w-full text-left text-sm">
            <caption className="sr-only">Usage counts across all workspaces</caption>
            <thead className="bg-slate-900/70 text-xs text-slate-400">
              <tr>
                <th scope="col" className="px-4 py-3 font-medium">What</th>
                <th scope="col" className="px-4 py-3 text-right font-medium">Last 7 days</th>
                <th scope="col" className="px-4 py-3 text-right font-medium">Last 30 days</th>
                <th scope="col" className="px-4 py-3 text-right font-medium">All time</th>
                <th scope="col" className="px-4 py-3 text-right font-medium">Workspaces</th>
                <th scope="col" className="px-4 py-3 font-medium">
                  Last 8 weeks
                  {usage.week_starts.length > 0 && (
                    <span className="block font-normal">from {shortDate(usage.week_starts[0])}</span>
                  )}
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {rows.map(({ label, item }) => (
                <tr key={item.event}>
                  <th scope="row" className="px-4 py-3 font-medium text-white">
                    {label}
                    {ONCE_PER_WORKSPACE.has(item.event) && (
                      <span className="block text-xs font-normal text-slate-400">once per workspace</span>
                    )}
                  </th>
                  <td data-label="Last 7 days" className="px-4 py-3 text-right tabular-nums text-slate-200">{item.last_7_days.toLocaleString()}</td>
                  <td data-label="Last 30 days" className="px-4 py-3 text-right tabular-nums text-slate-200">{item.last_30_days.toLocaleString()}</td>
                  <td data-label="All time" className="px-4 py-3 text-right tabular-nums text-slate-200">{item.total.toLocaleString()}</td>
                  <td data-label="Workspaces" className="px-4 py-3 text-right tabular-nums text-slate-200">{item.workspaces.toLocaleString()}</td>
                  <td data-label="Last 8 weeks" className="px-4 py-3">
                    <Trend item={item} weekStarts={usage.week_starts} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
