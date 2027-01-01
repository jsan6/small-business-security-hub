import { useEffect, useState, type ReactNode } from 'react'
import { ExternalLink } from 'lucide-react'

import { BUREAUS, GOOD_TO_KNOW, LIFTING, MORE } from '../data/creditFreeze'
import { ABOUT, FIRST, HONEST, HOW, SITES } from '../data/footprint'
import { apiErrorMessage } from '../services/api'
import { forgetGuide, getGuides, saveGuide, type GuideKey, type GuideProgress } from '../services/guides'
import { daysAheadISO, shortDate, todayISO } from '../utils/dates'
import { useLoading } from '../utils/useLoading'
import { useWorkspace } from '../workspace'
import ClientQuestionnaire from './ClientQuestionnaire'
import EmergencyKit from './EmergencyKit'
import LeavingChecklist from './LeavingChecklist'
import LoadError from './LoadError'
import SecurityCalendar from './SecurityCalendar'

const card = 'space-y-5 rounded-xl border border-slate-800 bg-slate-900/70 p-5 text-sm leading-6 text-slate-300 sm:p-6'
const quiet = 'min-h-11 rounded-lg border border-slate-600 px-4 py-2.5 font-medium text-slate-100 hover:border-cyan-400 disabled:opacity-60'

function Official({ url, children }: { url: string; children: ReactNode }) {
  return (
    <a href={url} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-1.5 font-medium text-cyan-300 hover:underline">
      {children} <ExternalLink size={14} aria-hidden="true" /><span className="sr-only">(opens a new tab)</span>
    </a>
  )
}

interface GuideProps { progress: GuideProgress | undefined; onChange: (next: GuideProgress | null) => void }

/** Saves each tick at once, and takes it back when that fails. */
function useProgress(guide: GuideKey, { progress, onChange }: GuideProps) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const done = progress?.done ?? {}
  const remindOn = progress?.remind_on ?? null

  async function attempt(work: () => Promise<GuideProgress | null>) {
    setBusy(true)
    setError('')
    try {
      onChange(await work())
    } catch (problem) {
      setError(apiErrorMessage(problem, 'That isn’t saved. Try again.'))
    } finally {
      setBusy(false)
    }
  }
  return {
    done, remindOn, error, busy,
    tick: (step: string, on: boolean) => void attempt(() => saveGuide(guide, on ? [...Object.keys(done), step] : Object.keys(done).filter((one) => one !== step), remindOn)),
    remind: (day: string | null) => void attempt(() => saveGuide(guide, Object.keys(done), day)),
    forget: () => void attempt(async () => {
      await forgetGuide(guide)
      return null
    }),
  }
}

function CreditFreeze(props: GuideProps) {
  const { done, remindOn, error, busy, tick, remind, forget } = useProgress('credit_freeze', props)
  const [day, setDay] = useState('')
  const count = BUREAUS.filter((bureau) => done[bureau.key]).length

  return (
    <section aria-labelledby="freeze-heading" className={card}>
      <div>
        <h2 id="freeze-heading" className="text-lg font-semibold text-white">Freeze your credit (US)</h2>
        <p className="mt-1 max-w-3xl">Three companies keep credit reports about you. Freeze all three, so nobody can easily borrow money in your name. It’s free, and about 10 minutes each.</p>
      </div>
      {props.progress?.unreadable && <p role="alert" className="text-amber-100">What you ticked before can’t be read, because its data key isn’t here. Ticking a step starts a new list.</p>}
      {error && <p role="alert" className="text-red-200">{error}</p>}
      <p role="status" className="font-medium text-white">{count === 3 ? 'All three frozen. Well done.' : `${count} of 3 frozen`}</p>
      <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800">
        {BUREAUS.map((bureau) => (
          <li key={bureau.key} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 p-4">
            <label className="flex min-h-11 cursor-pointer items-center gap-3 font-medium text-white">
              <input type="checkbox" disabled={busy} checked={Boolean(done[bureau.key])} onChange={(event) => tick(bureau.key, event.target.checked)} className="h-5 w-5" />
              <span>{bureau.name} is frozen{done[bureau.key] && <span className="font-normal text-slate-400"> · ticked {shortDate(done[bureau.key])}</span>}</span>
            </label>
            <span className="flex flex-wrap items-center gap-x-4">
              <Official url={bureau.url}>Open {bureau.name}’s freeze page</Official>
              {bureau.phone && <span>or call {bureau.phone}</span>}
            </span>
          </li>
        ))}
      </ul>
      <p>They’ll ask for things like your Social Security number. Type it only on their own pages, never here. Keep the password for each in your password manager: you need it to lift the freeze.</p>
      <dl className="grid gap-4 sm:grid-cols-2">
        {GOOD_TO_KNOW.map(([name, text]) => <div key={name}><dt className="font-semibold text-white">{name}</dt><dd>{text}</dd></div>)}
      </dl>
      <div className="space-y-3 rounded-lg border border-slate-800 p-4">
        <h3 className="font-semibold text-white">Going to apply for a loan, a card or an apartment?</h3>
        <p>{LIFTING}</p>
        {remindOn ? (
          <p className="flex flex-wrap items-center gap-x-4">We’ll remind you in the bell on {shortDate(remindOn)}, {remindOn.slice(0, 4)}.
            <button type="button" disabled={busy} onClick={() => remind(null)} className="min-h-11 font-medium text-cyan-300 hover:underline">Don’t remind me</button>
          </p>
        ) : (
          <form className="flex flex-wrap items-end gap-3" aria-label="Remind me to lift the freeze" onSubmit={(event) => { event.preventDefault(); if (day) remind(day) }}>
            <label className="block"><span className="mb-1 block font-medium text-slate-200">Remind me to lift it on</span>
              <input type="date" required min={todayISO()} value={day} onChange={(event) => setDay(event.target.value)} className="min-h-11 rounded-lg border border-slate-600 bg-slate-950 px-3 text-base text-slate-100" />
            </label>
            <button type="submit" disabled={busy || !day} className={quiet}>Remind me</button>
          </form>
        )}
      </div>
      <p className="flex flex-wrap gap-x-6">{MORE.map((page) => <Official key={page.url} url={page.url}>{page.name}</Official>)}</p>
      {props.progress && <button type="button" disabled={busy} onClick={forget} className="min-h-11 text-slate-400 hover:underline">Clear my ticks and reminder</button>}
    </section>
  )
}

function Footprint(props: GuideProps) {
  const { done, remindOn, error, busy, tick, remind, forget } = useProgress('footprint', props)
  const count = SITES.filter((one) => done[one.key]).length
  const box = (key: string, words: ReactNode) => (
    <label className="flex min-h-11 cursor-pointer items-center gap-3 font-medium text-white">
      <input type="checkbox" disabled={busy} checked={Boolean(done[key])} onChange={(event) => tick(key, event.target.checked)} className="h-5 w-5 shrink-0" />
      <span>{words}{done[key] && <span className="font-normal text-slate-400"> · {shortDate(done[key])}</span>}</span>
    </label>
  )

  return (
    <section aria-labelledby="footprint-heading" className={card}>
      <div>
        <h2 id="footprint-heading" className="text-lg font-semibold text-white">Make yourself harder to find (US)</h2>
        <p className="mt-1 max-w-3xl">People-search sites sell your address, phone number and relatives’ names. Scammers use them to sound like they know you. You can ask each site to stop, for free.</p>
      </div>
      {props.progress?.unreadable && <p role="alert" className="text-amber-100">What you ticked before can’t be read, because its data key isn’t here. Ticking a step starts a new list.</p>}
      {error && <p role="alert" className="text-red-200">{error}</p>}
      <div>
        <h3 className="font-semibold text-white">Start here</h3>
        <ul className="mt-2 divide-y divide-slate-800 rounded-lg border border-slate-800">
          {FIRST.map((step) => (
            <li key={step.key} className="p-4">
              {box(step.key, step.name)}
              <p>{step.what}</p>
              <Official url={step.url!}>{step.link}</Official>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <h3 className="font-semibold text-white">Then the sites themselves</h3>
        <ol className="mt-1 list-decimal space-y-1 pl-5">{HOW.map((line) => <li key={line}>{line}</li>)}</ol>
        <p role="status" className="mt-3 font-medium text-white">{count} of {SITES.length} sites done</p>
        <ul className="mt-2 grid gap-x-6 rounded-lg border border-slate-800 p-4 sm:grid-cols-2 xl:grid-cols-3">{SITES.map((one) => <li key={one.key}>{box(one.key, one.name)}</li>)}</ul>
      </div>
      <p>{HONEST}</p>
      <p className="flex flex-wrap items-center gap-x-6">
        {remindOn ? (
          <>
            <span>We’ll remind you in the bell on {shortDate(remindOn)}, {remindOn.slice(0, 4)}.</span>
            <button type="button" disabled={busy} onClick={() => remind(null)} className="min-h-11 font-medium text-cyan-300 hover:underline">Don’t remind me to look again</button>
          </>
        ) : <button type="button" disabled={busy} onClick={() => remind(daysAheadISO(183))} className={quiet}>Remind me in six months</button>}
        <Official url={ABOUT.url}>{ABOUT.name}</Official>
      </p>
      {props.progress && <button type="button" disabled={busy} onClick={forget} className="min-h-11 text-slate-400 hover:underline">Clear these ticks and the reminder</button>}
    </section>
  )
}

/** Longer things to do once. What you tick is saved, and only you see it. */
export default function Guides({ owner, userId }: { owner: boolean; userId: number }) {
  const { profile } = useWorkspace()
  const [kit, setKit] = useState(false)
  const [answers, setAnswers] = useState(false)
  const [all, setAll] = useState<GuideProgress[]>([])
  const loading = useLoading('We couldn’t load how far you got.')
  const { attempt, ready, loaded, failed } = loading

  useEffect(() => {
    let current = true
    getGuides().then((answer) => {
      if (!current) return
      setAll(answer)
      loaded()
    }, (problem) => current && failed(problem))
    return () => {
      current = false
    }
  }, [attempt, loaded, failed])

  const guide = (key: GuideKey): GuideProps => ({
    progress: all.find((one) => one.guide === key),
    onChange: (next) => setAll((now) => [...now.filter((one) => one.guide !== key), ...(next ? [next] : [])]),
  })

  if (answers) return <ClientQuestionnaire onBack={() => setAnswers(false)} />
  if (kit) return <EmergencyKit userId={userId} onBack={() => setKit(false)} />
  return (
    <div className="space-y-8 text-slate-100">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight text-white">Guides</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">Things worth doing once, step by step. Your ticks in a guide are saved, and only you can see them. Security Hub doesn’t contact anyone for you.</p>
      </div>
      {owner && <SecurityCalendar />}
      {owner && profile === 'business' && (
        <section aria-labelledby="client-heading" className={card}>
          <div>
            <h2 id="client-heading" className="text-lg font-semibold text-white">Answers for a client</h2>
            <p className="mt-1 max-w-3xl">A client sent you security questions? See honest answers to the usual ones, from what Security Hub knows. Copy, download or print them.</p>
          </div>
          <button type="button" onClick={() => setAnswers(true)} className={quiet}>See the answers</button>
        </section>
      )}
      {owner && profile === 'business' && <LeavingChecklist />}
      <section aria-labelledby="kit-heading" className={card}>
        <div>
          <h2 id="kit-heading" className="text-lg font-semibold text-white">Emergency kit to print</h2>
          <p className="mt-1 max-w-3xl">One page that says where things are and who to call, for a day without your phone. Never the passwords themselves.</p>
        </div>
        <button type="button" onClick={() => setKit(true)} className={quiet}>Make the page</button>
      </section>
      <LoadError loading={loading} />
      {ready && (
        <>
          <CreditFreeze {...guide('credit_freeze')} />
          <Footprint {...guide('footprint')} />
        </>
      )}
    </div>
  )
}
