import { useEffect, useRef, useState } from 'react'

import { apiErrorMessage, BAD_DAY_PATH, forgetBadDay, getBadDay, getWhoKnows, saveBadDay, type BadDayProgress, type User, type WhoKnows } from '../../services/api'
import type { Answers } from '../../data/badDay'
import { namesFor, toLookAt } from '../../data/onlineAccounts'
import { getOnlineAccounts, type OnlineAccount } from '../../services/onlineAccounts'
import { useLoading } from '../../utils/useLoading'
import { ChangePasswordForm } from '../auth/AuthScreens'
import LoadError from '../LoadError'
import { RecentSignIns } from '../SignIns'
import SignOutOthers from '../SignOutOthers'
import TwoStepSettings from '../TwoStepSettings'
import BadDay, { type Progress } from './BadDay'
import BadDaySummary from './BadDaySummary'
import EmergencySheet from './EmergencySheet'
import NoticedList from './NoticedList'
import ScamCheck from './ScamCheck'

interface Props {
  user: User
  onUserChange: (user: User) => void
}

function PasswordHere({ user, onUserChange }: Props) {
  const [changed, setChanged] = useState(false)
  if (changed) {
    return (
      <p role="status" className="text-emerald-200">
        Password changed. You’ve been signed out everywhere else.
      </p>
    )
  }
  return (
    <div className="rounded-xl border border-slate-700 bg-slate-900/70 p-5">
      <ChangePasswordForm
        user={user}
        onDone={(updated) => {
          setChanged(true)
          onUserChange(updated)
        }}
      />
    </div>
  )
}

function TwoStepHere({ user, onUserChange }: Props) {
  // As it was when this opened: turning it on shows recovery codes, which have to stay on the page.
  const [wasOn] = useState(Boolean(user.two_step_enabled_at))
  return wasOn ? (
    <p className="text-emerald-200">It’s on for your account.</p>
  ) : (
    <TwoStepSettings user={user} onUserChange={onUserChange} />
  )
}

/** "Alex", "Alex and Sam", or "Alex, Kim and Sam". */
function listed(names: string[]) {
  return names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`
}

/** Said, or asked, before anything starts. At home nothing is chosen in advance. */
function WhoWillKnow({ who, tell, onTell }: { who: WhoKnows; tell: boolean | null; onTell: (tell: boolean) => void }) {
  if (who.choice === 'nobody') return <p>Nobody else in Security Hub is told. If you can, ask someone you trust to sit with you.</p>
  if (who.choice === 'always') {
    return <p>{listed(who.names)} will see that you started this, when, and whether it’s finished, but not your answers.</p>
  }
  return (
    <fieldset className="rounded-xl border border-slate-600 p-4">
      <legend className="px-1 font-semibold text-white">Do you want {listed(who.names)} to know?</legend>
      <p className="text-sm text-slate-300">They’d see that you started this, when, and whether it’s finished. Never your answers. You decide.</p>
      <div className="mt-3 flex flex-wrap gap-x-6">
        {([[true, 'Yes, tell them'], [false, 'No, don’t tell anyone']] as const).map(([value, label]) => (
          <label key={label} className="flex min-h-11 cursor-pointer items-center gap-2">
            <input type="radio" name="tell-owner" checked={tell === value} onChange={() => onTell(value)} className="h-5 w-5" />
            {label}
          </label>
        ))}
      </div>
    </fieldset>
  )
}

/** From their Online accounts: which ones to go through, the most important first. */
function FromTheList({ accounts }: { accounts: OnlineAccount[] }) {
  const list = toLookAt(accounts)
  if (!list.length) return null
  return (
    <div className="rounded-xl border border-slate-700 bg-slate-900/70 p-5">
      <h2 className="font-semibold text-white">From your Online accounts</h2>
      <ul className="mt-2 list-disc space-y-1 pl-5 wrap-anywhere">
        {list.map((account) => (
          <li key={account.id}>{account.name}{account.two_step === 'no' && <span className="text-amber-200"> (no two-step sign-in)</span>}</li>
        ))}
      </ul>
      <p className="mt-2 text-sm text-slate-300">Only what you listed yourself. There may be others.</p>
    </div>
  )
}

const LINK = 'min-h-11 text-left text-cyan-300 underline-offset-2 hover:underline disabled:opacity-60'

function asProgress(saved: BadDayProgress | null): Progress | undefined {
  if (!saved?.answers) return undefined
  const { happened, accounts, can_sign_in, in_us, marks } = saved.answers
  return {
    answers: { happened, accounts, canSignIn: can_sign_in ?? undefined },
    inUS: in_us,
    marks: Object.fromEntries(Object.entries(marks).map(([step, mark]) => [step, mark.as])),
    finished: saved.finished_at !== null,
  }
}

/** Saves the newest progress, one request at a time. If one fails, it's sent again with the next. */
function useSaving(tellOwner: boolean | null, onSaved: (saved: BadDayProgress) => void) {
  const waiting = useRef<Progress | null>(null)
  const sending = useRef(false)
  const [state, setState] = useState<'idle' | 'saving' | 'failed'>('idle')

  async function send() {
    if (sending.current) return
    sending.current = true
    setState('saving')
    try {
      while (waiting.current) {
        const next: Progress = waiting.current
        const saved = await saveBadDay({
          happened: next.answers.happened,
          accounts: next.answers.accounts,
          can_sign_in: next.answers.canSignIn ?? null,
          in_us: next.inUS,
          marks: next.marks,
          finished: next.finished,
          tell_owner: tellOwner,
        })
        if (waiting.current === next) waiting.current = null
        onSaved(saved)
      }
      setState('idle')
    } catch {
      setState('failed')
    } finally {
      sending.current = false
    }
  }

  return {
    state,
    save(progress: Progress) {
      waiting.current = progress
      void send()
    },
    again: () => void send(),
    forget() {
      waiting.current = null
      setState('idle')
    },
  }
}

/** "I think I got hacked", signed in: progress is saved, and the Security Hub steps can be done right on the page. */
export default function BadDayInside({ user, onUserChange, startWith }: Props & { startWith?: Answers }) {
  const [who, setWho] = useState<WhoKnows>({ names: [], choice: 'nobody' })
  const [tell, setTell] = useState<boolean | null>(null)
  const [saved, setSaved] = useState<BadDayProgress | null>(null)
  const [summary, setSummary] = useState(false)
  const [helper, setHelper] = useState<'scam' | 'sheet' | null>(null)
  // Counts up to begin again from the first screen.
  const [round, setRound] = useState(0)
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState('')
  const [accounts, setAccounts] = useState<OnlineAccount[]>([])
  const saving = useSaving(tell, setSaved)
  const loading = useLoading('We couldn’t check whether you started this before.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let current = true
    Promise.all([getBadDay(), getWhoKnows()])
      .then(([value, owners]) => {
        if (!current) return
        setSaved(value)
        setWho(owners)
        loaded()
      })
      .catch((err) => current && failed(err))
    return () => {
      current = false
    }
  }, [attempt, loaded, failed])

  // A help, not a need: without it the questions and steps are the same.
  useEffect(() => {
    let current = true
    getOnlineAccounts().then((page) => {
      // An owner gets everyone's. This is about their own, and the ones that are nobody's in particular.
      if (current) setAccounts(page.accounts.filter((account) => account.user_id === user.id || account.user_id === null))
    }, () => {})
    return () => {
      current = false
    }
  }, [user.id])

  async function forget() {
    setError('')
    try {
      await forgetBadDay()
      saving.forget()
      setSaved(null)
      setAsking(false)
      setSummary(false)
      setTell(null)
      setRound((count) => count + 1)
    } catch (err) {
      setError(apiErrorMessage(err, 'That didn’t work, so nothing was deleted. Try again.'))
    }
  }

  function action(stepId: string) {
    switch (stepId) {
      case 'hub-signout':
      case 'device-hub':
        return <SignOutOthers />
      case 'hub-password':
        return <PasswordHere user={user} onUserChange={onUserChange} />
      case 'hub-signins':
        return <RecentSignIns />
      case 'hub-two-step':
        return <TwoStepHere user={user} onUserChange={onUserChange} />
      case 'email-others':
      case 'code-same':
        return <FromTheList accounts={accounts} />
      default:
        return null
    }
  }

  // These need nothing from the server, so they open even when it can't be reached.
  if (helper) {
    const Helper = helper === 'scam' ? ScamCheck : EmergencySheet
    return (
      <div className="mx-auto max-w-2xl print:max-w-none">
        <Helper onBack={() => setHelper(null)} />
      </div>
    )
  }
  const helpers = (
    <div className="flex flex-wrap gap-x-6 text-sm">
      <button type="button" onClick={() => setHelper('scam')} className={LINK}>
        Not sure if a message is real? Check it
      </button>
      <button type="button" onClick={() => setHelper('sheet')} className={LINK}>
        Print an emergency sheet
      </button>
    </div>
  )

  if (!loading.ready) {
    return (
      <div className="mx-auto max-w-2xl space-y-4 text-sm text-slate-200">
        <LoadError loading={loading} />
        {loading.error ? (
          <p>
            In a hurry?{' '}
            <a href={BAD_DAY_PATH} className="text-cyan-300 underline underline-offset-2">
              Open the steps without saving
            </a>
          </p>
        ) : (
          <p role="status">Loading…</p>
        )}
        {helpers}
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-2xl print:max-w-none">
      {saved?.unreadable && (
        <p role="alert" className="mb-6 rounded-lg border border-amber-300/40 bg-amber-400/10 p-4 text-sm text-amber-100">
          You started this before, but what you did can’t be read, because its data key isn’t here. You can start again below.
        </p>
      )}
      {summary && saved?.answers ? (
        <BadDaySummary name={user.name} progress={saved} onBack={() => setSummary(false)} />
      ) : (
        <BadDay key={round} here={{
            action,
            onList: (account) => namesFor(account, accounts),
            start: <NoticedList />,
            beforeStart: <WhoWillKnow who={who} tell={tell} onTell={setTell} />,
            canStart: who.choice !== 'ask' || tell !== null,
            startWith,
            saved: asProgress(saved),
            onProgress: saving.save,
          }} />
      )}

      <div className="mt-10 space-y-3 border-t border-slate-800 pt-4 text-sm leading-6 text-slate-300 print:hidden">
        {saving.state === 'failed' ? (
          <p role="alert" className="text-amber-100">
            Your last step isn’t saved yet. You can go on.{' '}
            <button type="button" onClick={saving.again} className={LINK}>
              Save again
            </button>
          </p>
        ) : saving.state === 'saving' ? (
          <p>Saving…</p>
        ) : saved ? (
          <p>Saved. You can stop, and carry on later or on another device. It’s deleted 30 days after your last change.
            {saved.owner_told
              ? ` ${listed(who.names) || 'An owner'} can see that you started this, when, and whether it’s finished, but not your answers.`
              : ' Nobody else in Security Hub is told.'}
          </p>
        ) : (
          <p>What you choose is saved, so you can stop and carry on later. Only you can see your answers here.</p>
        )}
        {error && <p role="alert" className="text-red-200">{error}</p>}
        {saved && (
          <div className="flex flex-wrap gap-x-6">
            {saved.answers && !summary && (
              <button type="button" onClick={() => setSummary(true)} className={LINK}>
                What I did and when
              </button>
            )}
            {asking ? (
              <span className="flex flex-wrap items-center gap-x-4">
                Delete your progress? This can’t be undone.
                <button type="button" onClick={() => void forget()} className="min-h-11 font-semibold text-red-300 hover:underline">
                  Yes, delete it
                </button>
                <button type="button" onClick={() => setAsking(false)} className={LINK}>
                  Cancel
                </button>
              </span>
            ) : (
              <button type="button" onClick={() => setAsking(true)} disabled={saving.state === 'saving'} className={LINK}>
                Delete my progress and start again
              </button>
            )}
          </div>
        )}
        {helpers}
      </div>
    </div>
  )
}
