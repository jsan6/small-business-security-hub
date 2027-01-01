import { useEffect, useState } from 'react'
import { ArrowLeft, Printer } from 'lucide-react'

import { ACCOUNTS, HAPPENED, stepsFor } from '../../data/badDay'
import { getNoticed, type BadDayProgress } from '../../services/api'
import { noticedFacts } from '../../utils/noticed'
import { useLoading } from '../../utils/useLoading'
import LoadError from '../LoadError'

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

/** "What I did and when", to print or save for a bank, the police or an IT person. */
export default function BadDaySummary({ name, progress, onBack }: { name: string; progress: BadDayProgress; onBack: () => void }) {
  const [noticed, setNoticed] = useState<string[] | null>(null)
  const loading = useLoading('We couldn’t load what Security Hub noticed, so it’s missing below.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let current = true
    getNoticed()
      .then((value) => {
        if (!current) return
        setNoticed(noticedFacts(value))
        loaded()
      })
      .catch((err) => current && failed(err))
    return () => {
      current = false
    }
  }, [attempt, loaded, failed])

  const answers = progress.answers
  if (!answers) return null
  const steps = stepsFor({ happened: answers.happened, accounts: answers.accounts, canSignIn: answers.can_sign_in ?? undefined }, true)

  return (
    <div className="space-y-6">
      <div className="space-y-4 print:hidden">
        <div className="flex flex-wrap gap-3">
          <button type="button" onClick={onBack} className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-600 px-5 py-2.5 text-slate-100 hover:bg-slate-800">
            <ArrowLeft size={16} aria-hidden="true" />
            Back to the steps
          </button>
          <button type="button" onClick={() => window.print()} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-blue-600 px-5 py-2.5 font-semibold text-white hover:bg-blue-700">
            <Printer size={16} aria-hidden="true" />
            Print or save as PDF
          </button>
        </div>
        <LoadError loading={loading} />
      </div>

      <article className="space-y-5 rounded-xl bg-white p-6 text-sm leading-6 text-slate-800 sm:p-8 print:rounded-none print:p-0">
        <header>
          <h1 className="text-2xl font-semibold text-slate-950">What I did and when</h1>
          <p className="mt-1">
            {name}. Started {when(progress.started_at)}, last changed {when(progress.changed_at)}.
          </p>
          <p className="mt-2 border-l-4 border-slate-400 pl-3">
            Written by the person named here. Security Hub didn’t investigate or confirm it.
          </p>
        </header>

        <section>
          <h2 className="text-base font-semibold text-slate-950">What happened</h2>
          <ul className="mt-1 list-disc pl-5">
            {answers.happened.map((what) => <li key={what}>{HAPPENED[what]}</li>)}
          </ul>
          {answers.accounts.length > 0 && <p className="mt-1">Accounts: {answers.accounts.map((account) => ACCOUNTS[account]).join(', ')}</p>}
        </section>

        <section>
          <h2 className="text-base font-semibold text-slate-950">Steps</h2>
          <ul className="mt-1 divide-y divide-slate-300">
            {steps.map((step) => {
              const mark = answers.marks[step.id]
              return (
                <li key={step.id} className="flex justify-between gap-4 py-2 break-inside-avoid">
                  <span>{step.title}</span>
                  <span className="shrink-0 text-right font-medium">
                    {!mark ? 'Not yet' : `${mark.as === 'done' ? 'Done' : 'Skipped'}, ${when(mark.at)}`}
                  </span>
                </li>
              )
            })}
          </ul>
        </section>

        {noticed && (
          <section>
            <h2 className="text-base font-semibold text-slate-950">What Security Hub noticed in the last 30 days</h2>
            {noticed.length > 0 ? (
              <ul className="mt-1 list-disc pl-5">
                {noticed.map((line, index) => <li key={index}>{line}</li>)}
              </ul>
            ) : (
              <p className="mt-1">Nothing unusual in Security Hub. It can’t see email, bank or other accounts.</p>
            )}
          </section>
        )}

        <section>
          <h2 className="text-base font-semibold text-slate-950">Notes, by hand</h2>
          <p>Report numbers, names and amounts. Never write a password or code here.</p>
          <div aria-hidden="true">
            {[1, 2, 3, 4].map((line) => <div key={line} className="h-9 border-b border-slate-400" />)}
          </div>
        </section>
      </article>
    </div>
  )
}
