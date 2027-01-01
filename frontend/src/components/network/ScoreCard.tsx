import { ArrowRight, TrendingDown, TrendingUp } from 'lucide-react'

import type { NetworkFix, NetworkScore } from '../../services/network'
import { CHECKS, NO_MODELS, PARTS } from '../../data/networkScore'
import { SCORE_BAND_LABELS, scoreBand } from '../../utils/score'
import { card, heading, linkButton, plural, primaryButton } from './ui'

const points = (value: number) => (Number.isInteger(value) ? String(value) : value.toFixed(1))

function Trend({ trend }: { trend: NonNullable<NetworkScore['trend']> }) {
  const { change, same_checks: same } = trend
  const Icon = change < 0 ? TrendingDown : TrendingUp
  return (
    <p className={`mt-1 flex items-center gap-1.5 text-sm ${change > 0 ? 'text-emerald-300' : 'text-slate-300'}`}>
      {change !== 0 && <Icon size={16} className="shrink-0" aria-hidden="true" />}
      {change === 0 ? 'The same as last week' : `${change > 0 ? 'Up' : 'Down'} ${Math.abs(change)} since last week`}
      {!same && ', with a different number of checks'}
    </p>
  )
}

/** The network score, the three things that help most, and how it's worked out. */
export default function ScoreCard({ score, onFix, onAnswer }: {
  score: NetworkScore
  onFix: (fix: NetworkFix) => void
  /** Go to a question about the router. */
  onAnswer: (key: string) => void
}) {
  const setup = score.parts.find((part) => part.key === 'setup')
  const open = setup?.checks.find((check) => check.points === null)

  if (score.score === null) {
    return (
      <section aria-labelledby="network-score" className={card}>
        <h2 id="network-score" tabIndex={-1} className={heading}>Your network score</h2>
        <p className="mt-1 max-w-2xl text-sm leading-6 text-slate-300">
          Answer {plural(score.needed, 'more question')} about your router to see it. One or two answers say too little.
        </p>
        {open && <button type="button" onClick={() => onAnswer(open.key)} className={`mt-3 ${primaryButton}`}>Answer the next one</button>}
      </section>
    )
  }

  return (
    <section aria-labelledby="network-score" className={card}>
      <div className="grid gap-6 md:grid-cols-[15rem_1fr]">
        <div>
          <h2 id="network-score" tabIndex={-1} className={heading}>Your network score</h2>
          <p className="mt-2 text-slate-300">
            <span className="text-4xl font-bold text-white">{score.score}</span> <span className="text-sm">out of 100 · {SCORE_BAND_LABELS[scoreBand(score.score)]}</span>
          </p>
          {score.trend && <Trend trend={score.trend} />}
          <p className="mt-1 text-sm text-slate-400">Based on {score.checked} of {score.of} checks</p>
        </div>
        <div>
          <h3 className="text-sm font-semibold text-white">{score.fixes.length ? 'What helps most' : 'Nothing left to do from these checks'}</h3>
          {score.fixes.length > 0 && score.after !== null && (
            <p className="mt-1 text-sm text-slate-300">
              {score.fixes.length === 1 ? 'This' : 'Together these'} would bring it from {score.score} to {/* A device you call yours can bring steps of its own. */}
              {score.fixes.some((fix) => fix.key === 'looked') && 'about '}<strong className="text-white">{score.after}</strong>.
            </p>
          )}
          {score.fixes.length ? (
            <ol className="mt-2 space-y-2">
              {score.fixes.map((fix) => (
                <li key={fix.key}>
                  <button
                    type="button"
                    onClick={() => onFix(fix)}
                    className="flex w-full items-center gap-3 rounded-lg border border-slate-700 px-3 py-2.5 text-left text-sm text-slate-100 hover:border-cyan-400"
                  >
                    <span className="min-w-0 flex-1 break-words">{CHECKS[fix.key].fix}{fix.device && ` ${fix.device.name}`}</span>
                    <span className="shrink-0 font-semibold text-emerald-300">+{fix.gain}</span>
                    <ArrowRight size={16} className="shrink-0 text-slate-400" aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ol>
          ) : (
            <p className="mt-1 text-sm leading-6 text-slate-300">
              That doesn’t mean nothing can happen. Keep things updated, and look at new devices when they show up.
            </p>
          )}
        </div>
      </div>

      <details className="mt-5 border-t border-slate-800 pt-4">
        <summary className="cursor-pointer text-sm font-medium text-cyan-300">How this is worked out</summary>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-300">
          Four parts. What isn’t checked yet is left out, so it counts neither for nor against you. It’s a guide to what to
          do next, not a promise that nothing can happen.
        </p>
        <div className="mt-4 grid gap-5 lg:grid-cols-2">
          {score.parts.map((part) => (
            <section key={part.key} aria-label={PARTS[part.key].title}>
              <h3 className="flex justify-between gap-3 text-sm font-semibold text-white">
                {PARTS[part.key].title}
                <span className="font-normal text-slate-300">{part.points === null ? 'Not checked yet' : `${part.points} of ${part.of} points`}</span>
              </h3>
              {part.points !== null && part.of < part.most && (
                <p className="mt-0.5 text-xs text-slate-400">{part.most} points when everything here is checked</p>
              )}
              {part.points === null && part.key !== 'setup' ? (
                <p className="mt-1 text-sm text-slate-400">{part.key === 'weaknesses' && score.weakness_list ? NO_MODELS : PARTS[part.key].none}.</p>
              ) : (
                <ul className="mt-2 space-y-2 text-sm">
                  {part.checks.map((check) => (
                    <li key={check.key} className="flex justify-between gap-3">
                      <span className="text-slate-200">
                        {CHECKS[check.key].title}{check.of !== null && `: ${check.done} of ${check.of}`}
                        <span className="block text-slate-400">{CHECKS[check.key].why}</span>
                      </span>
                      <span className="shrink-0 text-slate-300">
                        {check.points === null
                          ? <button type="button" onClick={() => onAnswer(check.key)} aria-label={`Answer: ${CHECKS[check.key].title}`} className={linkButton}>Not checked yet</button>
                          : `${points(check.points)} of ${check.worth}`}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ))}
        </div>
      </details>
    </section>
  )
}
