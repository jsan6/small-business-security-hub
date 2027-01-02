import { useEffect, useRef, useState } from 'react'
import { ArrowRight } from 'lucide-react'

import { apiErrorMessage, createAssessment, getOverview, getWorkspace, type User } from '../services/api'
import { forChecklist, type Carried } from '../data/freeCheck'
import { CATALOGS, type WorkspaceProfile } from '../data/controls'
import type { DeviceStart } from '../utils/thisDevice'
import { AuthLayout } from './auth/AuthScreens'
import { FormError } from './auth/fields'
import { FirstDevice } from './NextStep'
import { LoadingState } from './States'

/** The first question, about what opens everything else: a real answer on the checklist, so it gives a real score. */
const QUESTION: Record<WorkspaceProfile, { key: string; ask: string; why: string; yes: string; no: string }> = {
  personal: {
    key: 'PA-01', ask: 'Does your main email ask for a second step when you sign in somewhere new?',
    why: 'Such as a code, or a tap on your phone. Whoever gets into your email can reset your other passwords.',
    yes: 'Yes, it does', no: 'No, only my password',
  },
  business: {
    key: 'AC-02', ask: 'Does everyone’s work email ask for a second step at sign-in?',
    why: 'Such as a code, or a tap on a phone. Whoever gets into one mailbox can write to your customers as you.',
    yes: 'Yes, for everyone', no: 'No, or not for everyone',
  },
}

/** After creating an account: three short screens at most, each with a way out. Shown once. */
export default function Welcome({ user, chose, carried = null, onDone }: {
  user: User
  /** What they just picked while signing up. Waiting to hear it from the server would let a quick “Next” leave their answers behind. */
  chose?: WorkspaceProfile
  carried?: Carried | null
  onDone: (start?: DeviceStart) => void
}) {
  // Someone who was invited joins a workspace that's already going: the question is for whoever starts one.
  const owner = user.role === 'owner'
  const viewer = user.role === 'viewer'
  const [screen, setScreen] = useState<'hello' | 'question' | 'step'>('hello')
  const [profile, setProfile] = useState<WorkspaceProfile | null>(chose ?? null)
  const [score, setScore] = useState<number | null>(null)
  const [answered, setAnswered] = useState(0)
  // So that trying again after a problem doesn't write the first ones twice.
  const saved = useRef(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const content = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (chose) return
    let current = true
    // Without it there's no question to ask, and the rest still works.
    getWorkspace().then((workspace) => current && setProfile(workspace.profile), () => current && setScreen((now) => (now === 'question' ? 'step' : now)))
    return () => {
      current = false
    }
  }, [chose])

  const first = useRef(true)
  useEffect(() => {
    if (first.current) first.current = false
    else content.current?.closest('main')?.querySelector('h1')?.focus()
  }, [screen])

  // What they said in the free check, when it's about the same: then there's nothing left to ask here.
  const along = owner && carried && carried.about === profile ? forChecklist(carried) : []

  async function save(answers: { control: string; status: 'in_place' | 'needs_improvement' | 'not_in_place' }[]) {
    if (!profile) return
    setBusy(true)
    setError('')
    try {
      for (const { control: key, status } of answers.slice(saved.current)) {
        await createAssessment({ control_key: key, title: CATALOGS[profile].controls.find((control) => control.key === key)!.title, status, evidence_status: 'customer_reported' })
        saved.current += 1
      }
    } catch (problem) {
      setError(apiErrorMessage(problem, 'We couldn’t save that. Try again, or skip it.'))
      setBusy(false)
      return
    }
    setAnswered(answers.length)
    // The score is nice to have: without it, the answer still counts.
    setScore(await getOverview(30).then((overview) => overview.score?.score ?? null, () => null))
    setBusy(false)
    setScreen('step')
  }

  const skip = <button type="button" disabled={busy} onClick={() => onDone()} className="min-h-11 text-sm font-medium text-link hover:underline">Skip, and look around</button>

  if (screen === 'hello') {
    return (
      <AuthLayout title={`Welcome, ${user.name}`} intro="Security Hub helps you look after your accounts and devices, one step at a time.">
        <div ref={content}>
          <ul className="list-disc space-y-2 pl-5 text-sm leading-6 text-body">
            {viewer ? <li>You’re a viewer here: you can look at everything that’s shared, and can’t change it by accident.</li> : <>
              <li>You answer simple questions, or let it check a device.</li>
              <li>You get a score, and always one next step.</li>
            </>}
            <li>It never asks for your passwords to other sites, and never changes anything on your devices.</li>
          </ul>
          {along.length > 0 && <p className="mt-4 text-sm leading-6 text-ink">Next puts {along.length === 1 ? 'your answer' : `your ${along.length} answers`} from the check on your checklist.</p>}
          <FormError message={error} />
          <div className="mt-6 flex flex-wrap items-center gap-x-6 gap-y-2">
            {viewer ? <button type="button" onClick={() => onDone()} className="btn btn-main">Look around <ArrowRight size={16} aria-hidden="true" /></button> : <><button type="button" disabled={busy} onClick={() => (along.length ? void save(along) : setScreen(owner ? 'question' : 'step'))} className="btn btn-main">{busy ? 'Saving…' : 'Next'} <ArrowRight size={16} aria-hidden="true" /></button>
            {skip}</>}
          </div>
        </div>
      </AuthLayout>
    )
  }

  if (screen === 'question') {
    const question = profile && QUESTION[profile]
    return (
      <AuthLayout title="One question to start" intro={question ? question.why : ''}>
        <div ref={content}>
          <FormError message={error} />
          {!question ? <LoadingState>Getting your question…</LoadingState> : (
            <>
              <p id="first-question" className="text-base font-medium text-ink">{question.ask}</p>
              <div role="group" aria-labelledby="first-question" className="mt-4 grid gap-3">
                <button type="button" disabled={busy} onClick={() => void save([{ control: question.key, status: 'in_place' }])} className="btn btn-quiet">{question.yes}</button>
                <button type="button" disabled={busy} onClick={() => void save([{ control: question.key, status: 'not_in_place' }])} className="btn btn-quiet">{question.no}</button>
                <button type="button" disabled={busy} onClick={() => setScreen('step')} className="btn btn-quiet">I’m not sure</button>
              </div>
            </>
          )}
          <div className="mt-4">{skip}</div>
        </div>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout title="Your first next step" intro={
      score !== null ? <>Your score starts at <strong className="text-ink">{score} of 100</strong>. {answered === 1 ? 'One answer says' : 'A few answers say'} little, so it changes a lot in the beginning.</>
        : answered ? 'Your answer is saved.' : 'This tells you more than any question.'
    }>
      <div ref={content}>
        <p className="text-lg font-semibold text-ink">Check your first device</p>
        <p className="mt-1 text-sm leading-6 text-body">{owner ? 'Your computer with one command, or your phone by answering a few questions.' : 'Your phone, by answering a few questions with it in your hand.'} About 5 minutes.</p>
        <div className="mt-4 flex flex-wrap gap-3"><FirstDevice owner={owner} onCheck={onDone} /></div>
        <div className="mt-4">
          <button type="button" onClick={() => onDone()} className="min-h-11 text-sm font-medium text-link hover:underline">Later: show me the Overview</button>
        </div>
      </div>
    </AuthLayout>
  )
}
