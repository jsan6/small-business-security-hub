import { useEffect, useRef, useState } from 'react'

import { apiErrorMessage, BAD_DAY_PATH, forgetBadDay, getBadDay, saveBadDay, type BadDayProgress, type User } from '../../services/api'
import { useLoading } from '../../utils/useLoading'
import { ChangePasswordForm } from '../auth/AuthScreens'
import LoadError from '../LoadError'
import { RecentSignIns } from '../SignIns'
import SignOutOthers from '../SignOutOthers'
import TwoStepSettings from '../TwoStepSettings'
import BadDay, { type Progress } from './BadDay'
import BadDaySummary from './BadDaySummary'
import NoticedList from './NoticedList'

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
function useSaving(onSaved: (saved: BadDayProgress) => void) {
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
export default function BadDayInside({ user, onUserChange }: Props) {
  const [saved, setSaved] = useState<BadDayProgress | null>(null)
  const [summary, setSummary] = useState(false)
  // Counts up to begin again from the first screen.
  const [round, setRound] = useState(0)
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState('')
  const saving = useSaving(setSaved)
  const loading = useLoading('We couldn’t check whether you started this before.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let current = true
    getBadDay()
      .then((value) => {
        if (!current) return
        setSaved(value)
        loaded()
      })
      .catch((err) => current && failed(err))
    return () => {
      current = false
    }
  }, [attempt, loaded, failed])

  async function forget() {
    setError('')
    try {
      await forgetBadDay()
      saving.forget()
      setSaved(null)
      setAsking(false)
      setSummary(false)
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
      default:
        return null
    }
  }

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
      </div>
    )
  }

  const link = 'min-h-11 text-cyan-300 underline-offset-2 hover:underline disabled:opacity-60'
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
        <BadDay key={round} here={{ action, start: <NoticedList />, saved: asProgress(saved), onProgress: saving.save }} />
      )}

      <div className="mt-10 space-y-3 border-t border-slate-800 pt-4 text-sm leading-6 text-slate-300 print:hidden">
        {saving.state === 'failed' ? (
          <p role="alert" className="text-amber-100">
            Your last step isn’t saved yet. You can go on.{' '}
            <button type="button" onClick={saving.again} className={link}>
              Save again
            </button>
          </p>
        ) : saving.state === 'saving' ? (
          <p>Saving…</p>
        ) : saved ? (
          <p>Saved. You can stop, and carry on later or on another device. It’s deleted 30 days after your last change.</p>
        ) : (
          <p>What you choose is saved, so you can stop and carry on later. Only you can see it here.</p>
        )}
        {error && <p role="alert" className="text-red-200">{error}</p>}
        {saved && (
          <div className="flex flex-wrap gap-x-6">
            {saved.answers && !summary && (
              <button type="button" onClick={() => setSummary(true)} className={link}>
                What I did and when
              </button>
            )}
            {asking ? (
              <span className="flex flex-wrap items-center gap-x-4">
                Delete your progress? This can’t be undone.
                <button type="button" onClick={() => void forget()} className="min-h-11 font-semibold text-red-300 hover:underline">
                  Yes, delete it
                </button>
                <button type="button" onClick={() => setAsking(false)} className={link}>
                  Cancel
                </button>
              </span>
            ) : (
              <button type="button" onClick={() => setAsking(true)} disabled={saving.state === 'saving'} className={link}>
                Delete my progress and start again
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
