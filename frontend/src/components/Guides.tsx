import { useEffect, useId, useState, type ReactNode } from 'react'
import { ChevronDown, ExternalLink } from 'lucide-react'

import { BUREAUS, GOOD_TO_KNOW, LIFTING, MORE } from '../data/creditFreeze'
import { MOMENTS, type MomentGuide } from '../data/momentGuides'
import { ABOUT, FIRST, HONEST, HOW, SITES } from '../data/footprint'
import { apiErrorMessage } from '../services/api'
import { forgetGuide, getGuides, saveGuide, type GuideKey, type GuideProgress } from '../services/guides'
import { daysAheadISO, shortDate, todayISO } from '../utils/dates'
import { useLoading } from '../utils/useLoading'
import { usAdvice } from '../utils/country'
import { useWorkspace } from '../workspace'
import ClientQuestionnaire from './ClientQuestionnaire'
import PageHeader from './PageHeader'
import EmergencyKit from './EmergencyKit'
import LeavingChecklist from './LeavingChecklist'
import LoadError from './LoadError'
import { LoadingState } from './States'
import SecurityCalendar from './SecurityCalendar'

const card = 'space-y-5 card p-5 text-sm leading-6 text-body sm:p-6'
const quiet = 'btn btn-quiet'

function Official({ url, children }: { url: string; children: ReactNode }) {
  return (
    <a href={url} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-1.5 font-medium text-link hover:underline">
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

/** One guide: its name, how far you are, and the rest once it's opened. The page stays short however many there are. */
function GuideCard({ id, title, about, status, remindOn, children }: { id: string; title: string; about: string; status: string; remindOn?: string | null; children: ReactNode }) {
  // The bell sends them here on the day they picked, so that guide is already open.
  const [open, setOpen] = useState(Boolean(remindOn && remindOn <= todayISO()))
  const rest = useId()
  return (
    <section aria-labelledby={id} className={card}>
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 max-w-3xl">
          <h2 id={id} className="text-lg font-semibold text-ink">{title}</h2>
          <p className="mt-1">{about}</p>
          <p role="status" className="mt-2 font-medium text-ink">{status}</p>
        </div>
        <button type="button" aria-label={`${open ? 'Close' : 'Open'} the guide: ${title}`} aria-expanded={open} aria-controls={rest} onClick={() => setOpen(!open)} className={quiet}>
          {open ? 'Close' : 'Open'} <ChevronDown size={16} className={`transition-transform motion-reduce:transition-none ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
        </button>
      </div>
      <div id={rest} hidden={!open} className="space-y-5">{open && children}</div>
    </section>
  )
}

const UNREADABLE = 'What you ticked before can’t be read, because its data key isn’t here. Ticking a step starts a new list.'

/** A moment in life, step by step: a new phone, a new home. */
function Moment({ moment, ...props }: GuideProps & { moment: MomentGuide }) {
  const { done, error, busy, tick, forget } = useProgress(moment.key, props)
  const count = moment.steps.filter((step) => done[step.key]).length
  return (
    <GuideCard id={`guide-${moment.key}`} title={moment.title} about={moment.about} status={count === moment.steps.length ? moment.finished : `${count} of ${moment.steps.length} done`}>
      {props.progress?.unreadable && <p role="alert" className="text-ink">{UNREADABLE}</p>}
      {error && <p role="alert" className="text-bad">{error}</p>}
      <ol className="divide-y divide-line rounded-lg border border-line">
        {moment.steps.map((step) => (
          <li key={step.key}>
            <label className="flex cursor-pointer items-start gap-3 p-4">
              <input type="checkbox" disabled={busy} checked={Boolean(done[step.key])} onChange={(event) => tick(step.key, event.target.checked)} className="mt-0.5 h-5 w-5 shrink-0" />
              <span className="min-w-0">
                <span className="block font-medium text-ink">{step.title}{done[step.key] && <span className="font-normal text-quiet"> · {shortDate(done[step.key])}</span>}</span>
                <span>{step.how}</span>
              </span>
            </label>
          </li>
        ))}
      </ol>
      {props.progress && <button type="button" disabled={busy} onClick={forget} className="min-h-11 text-quiet hover:underline">Clear these ticks</button>}
    </GuideCard>
  )
}

function CreditFreeze(props: GuideProps) {
  const { done, remindOn, error, busy, tick, remind, forget } = useProgress('credit_freeze', props)
  const [day, setDay] = useState('')
  const count = BUREAUS.filter((bureau) => done[bureau.key]).length

  return (
    <GuideCard remindOn={remindOn} id="freeze-heading" title="Freeze your credit (US)" about="Three companies keep credit reports about you. Freeze all three, so nobody can easily borrow money in your name. It’s free, and about 10 minutes each." status={count === 3 ? 'All three frozen.' : `${count} of 3 frozen`}>
      {props.progress?.unreadable && <p role="alert" className="text-ink">{UNREADABLE}</p>}
      {error && <p role="alert" className="text-bad">{error}</p>}
      <ul className="divide-y divide-line rounded-lg border border-line">
        {BUREAUS.map((bureau) => (
          <li key={bureau.key} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 p-4">
            <label className="flex min-h-11 cursor-pointer items-center gap-3 font-medium text-ink">
              <input type="checkbox" disabled={busy} checked={Boolean(done[bureau.key])} onChange={(event) => tick(bureau.key, event.target.checked)} className="h-5 w-5" />
              <span>{bureau.name} is frozen{done[bureau.key] && <span className="font-normal text-quiet"> · ticked {shortDate(done[bureau.key])}</span>}</span>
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
        {GOOD_TO_KNOW.map(([name, text]) => <div key={name}><dt className="font-semibold text-ink">{name}</dt><dd>{text}</dd></div>)}
      </dl>
      <div className="space-y-3 rounded-lg border border-line p-4">
        <h3 className="font-semibold text-ink">Going to apply for a loan, a card or an apartment?</h3>
        <p>{LIFTING}</p>
        {remindOn ? (
          <p className="flex flex-wrap items-center gap-x-4">We’ll remind you in the bell on {shortDate(remindOn)}, {remindOn.slice(0, 4)}.
            <button type="button" disabled={busy} onClick={() => remind(null)} className="min-h-11 font-medium text-link hover:underline">Don’t remind me</button>
          </p>
        ) : (
          <form className="flex flex-wrap items-end gap-3" aria-label="Remind me to lift the freeze" onSubmit={(event) => { event.preventDefault(); if (day) remind(day) }}>
            <label className="block"><span className="mb-1 block font-medium text-ink">Remind me to lift it on</span>
              <input type="date" required min={todayISO()} value={day} onChange={(event) => setDay(event.target.value)} className="min-h-11 field px-3 text-base text-ink" />
            </label>
            <button type="submit" disabled={busy || !day} className={quiet}>Remind me</button>
          </form>
        )}
      </div>
      <p className="flex flex-wrap gap-x-6">{MORE.map((page) => <Official key={page.url} url={page.url}>{page.name}</Official>)}</p>
      {props.progress && <button type="button" disabled={busy} onClick={forget} className="min-h-11 text-quiet hover:underline">Clear my ticks and reminder</button>}
    </GuideCard>
  )
}

function Footprint(props: GuideProps) {
  const { done, remindOn, error, busy, tick, remind, forget } = useProgress('footprint', props)
  const count = SITES.filter((one) => done[one.key]).length
  const box = (key: string, words: ReactNode) => (
    <label className="flex min-h-11 cursor-pointer items-center gap-3 font-medium text-ink">
      <input type="checkbox" disabled={busy} checked={Boolean(done[key])} onChange={(event) => tick(key, event.target.checked)} className="h-5 w-5 shrink-0" />
      <span>{words}{done[key] && <span className="font-normal text-quiet"> · {shortDate(done[key])}</span>}</span>
    </label>
  )

  return (
    <GuideCard remindOn={remindOn} id="footprint-heading" title="Make yourself harder to find (US)" about="People-search sites sell your address, phone number and relatives’ names. Scammers use them to sound like they know you. You can ask each site to stop, for free." status={`${count} of ${SITES.length} sites done`}>
      {props.progress?.unreadable && <p role="alert" className="text-ink">{UNREADABLE}</p>}
      {error && <p role="alert" className="text-bad">{error}</p>}
      <div>
        <h3 className="font-semibold text-ink">Start here</h3>
        <ul className="mt-2 divide-y divide-line rounded-lg border border-line">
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
        <h3 className="font-semibold text-ink">Then the sites themselves</h3>
        <ol className="mt-1 list-decimal space-y-1 pl-5">{HOW.map((line) => <li key={line}>{line}</li>)}</ol>
        <ul className="mt-2 grid gap-x-6 rounded-lg border border-line p-4 sm:grid-cols-2 xl:grid-cols-3">{SITES.map((one) => <li key={one.key}>{box(one.key, one.name)}</li>)}</ul>
      </div>
      <p>{HONEST}</p>
      <p className="flex flex-wrap items-center gap-x-6">
        {remindOn ? (
          <>
            <span>We’ll remind you in the bell on {shortDate(remindOn)}, {remindOn.slice(0, 4)}.</span>
            <button type="button" disabled={busy} onClick={() => remind(null)} className="min-h-11 font-medium text-link hover:underline">Don’t remind me to look again</button>
          </>
        ) : <button type="button" disabled={busy} onClick={() => remind(daysAheadISO(183))} className={quiet}>Remind me in six months</button>}
        <Official url={ABOUT.url}>{ABOUT.name}</Official>
      </p>
      {props.progress && <button type="button" disabled={busy} onClick={forget} className="min-h-11 text-quiet hover:underline">Clear these ticks and the reminder</button>}
    </GuideCard>
  )
}

/** Longer things to do once. What you tick is saved, and only you see it. */
export default function Guides({ owner, userId }: { owner: boolean; userId: number }) {
  const { profile, country } = useWorkspace()
  const [anyway, setAnyway] = useState(false)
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
    <div className="space-y-8 text-ink">
      <PageHeader title="Guides">Things worth doing once, step by step. Your ticks in a guide are saved, and only you can see them. Security Hub doesn’t contact anyone for you.</PageHeader>
      {owner && <SecurityCalendar />}
      {owner && profile === 'business' && (
        <section aria-labelledby="client-heading" className={card}>
          <div>
            <h2 id="client-heading" className="text-lg font-semibold text-ink">Answers for a client</h2>
            <p className="mt-1 max-w-3xl">A client sent you security questions? See honest answers to the usual ones, from what Security Hub knows. Copy, download or print them.</p>
          </div>
          <button type="button" onClick={() => setAnswers(true)} className={quiet}>See the answers</button>
        </section>
      )}
      {owner && profile === 'business' && <LeavingChecklist />}
      <section aria-labelledby="kit-heading" className={card}>
        <div>
          <h2 id="kit-heading" className="text-lg font-semibold text-ink">Emergency kit to print</h2>
          <p className="mt-1 max-w-3xl">One page that says where things are and who to call, for a day without your phone. Never the passwords themselves.</p>
        </div>
        <button type="button" onClick={() => setKit(true)} className={quiet}>Make the page</button>
      </section>
      <LoadError loading={loading} />
      {!ready && !loading.error && <LoadingState>Loading your guides…</LoadingState>}
      {ready && (
        <>
          {MOMENTS.map((moment) => <Moment key={moment.key} moment={moment} {...guide(moment.key)} />)}
          {/* Someone who started one before they moved keeps it. */}
          {usAdvice(country) || anyway || all.some((one) => one.guide === 'credit_freeze' || one.guide === 'footprint') ? (
            <>
              <CreditFreeze {...guide('credit_freeze')} />
              <Footprint {...guide('footprint')} />
            </>
          ) : (
            <p className="flex flex-wrap items-center gap-x-4 text-sm leading-6 text-quiet">
              Two more guides only work in the US, so they’re hidden: freezing your credit, and getting off people-search sites.
              <button type="button" onClick={() => setAnyway(true)} className="min-h-11 font-medium text-link hover:underline">Show them anyway</button>
            </p>
          )}
        </>
      )}
    </div>
  )
}
