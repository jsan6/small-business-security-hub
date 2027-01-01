import { ArrowRight } from 'lucide-react'

import type { OverviewData, ScoreThing } from '../services/api'
import { useWorkspace } from '../workspace'

/** Under the security score: the things that would raise it most, and to what. Worked out by the real scoring. */
export default function ScoreUp({ now, up, onOpen }: {
  now: number
  up: NonNullable<OverviewData['up']>
  onOpen: (page: ScoreThing['page']) => void
}) {
  const { catalog, say } = useWorkspace()
  const list = say('assessment', 'checklist')

  function words({ kind, name, count, control }: ScoreThing) {
    const title = name ?? catalog.controls.find((item) => item.key === control)?.title ?? control
    if (kind === 'account') return `Turn on two-step sign-in for ${name}`
    if (kind === 'computer') return `Fix ${count === 1 ? 'the failed check' : `the ${count} failed checks`} on ${name}`
    if (kind === 'phone') return `Do ${count === 1 ? 'the last setting' : `the ${count} settings left`} on ${name}`
    if (kind === 'late') return `Finish what’s overdue: ${title}`
    if (kind === 'risk') return `Deal with the risk: ${title}`
    return kind === 'control' ? `Get this done: ${title}` : `Answer on the ${list}, if it’s done: ${title}`
  }

  return (
    <section aria-labelledby="score-up" className="mt-5 rounded-lg border border-slate-700 p-4">
      <h3 id="score-up" className="text-sm font-semibold text-white">
        {up.things.length === 0 ? 'Nothing here adds a point by itself' : `${up.things.length === 1 ? 'This' : 'These things'} would bring it from ${now} to ${up.score}`}
      </h3>
      {up.things.length === 0 ? (
        <p className="mt-1 text-sm leading-6 text-slate-300">The score only knows what you told us and what your devices reported. Keep things updated, and answer again when something changes.</p>
      ) : (
        <ol className="mt-2 divide-y divide-slate-800">
          {up.things.map((thing, index) => (
            <li key={index}>
              <button type="button" onClick={() => onOpen(thing.page)} className="flex min-h-11 w-full items-center gap-3 py-2 text-left text-sm text-slate-200 hover:text-white">
                <span className="min-w-0 flex-1 break-words">{words(thing)}</span>
                <span className="shrink-0 font-semibold text-emerald-300">+{thing.gain}</span>
                <ArrowRight size={15} className="shrink-0 text-slate-400" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
