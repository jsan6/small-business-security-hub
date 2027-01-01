import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { HeartHandshake } from 'lucide-react'

import { apiErrorMessage, type User } from '../services/api'
import {
  confirmHelper, endHelper, getHelpers, getHelping, lookAtHome, makeHelperCode, offerHelp, stopHelping,
  type Helper, type HelperCode, type Helpers, type Helping, type Look, type ScorePart,
} from '../services/helpers'
import { ago, shortDate } from '../utils/dates'
import { CodeField, FormError, PasswordField, TextField } from './auth/fields'

const card = 'rounded-xl border border-slate-800 bg-slate-900/70 p-5 text-sm leading-6 text-slate-300 sm:p-6'
const primary = 'min-h-11 rounded-lg bg-blue-600 px-5 py-2.5 font-semibold text-white hover:bg-blue-700 disabled:opacity-60'
const secondary = 'min-h-11 rounded-lg border border-slate-600 px-4 py-2.5 font-medium text-slate-100 hover:border-cyan-400 disabled:opacity-60'
const PARTS: Record<ScorePart, string> = {
  controls: 'Checklist', devices: 'Devices', network: 'Network', accounts: 'Online accounts', risks: 'Open risks', actions: 'Follow-through',
}

/** Loads once, and runs one change at a time. What went wrong, and what was done, are said. */
function useChanges<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [said, setSaid] = useState('')
  const loading = useRef(load)

  useEffect(() => {
    let current = true
    loading.current().then((answer) => current && setData(answer), (problem) => current && setError(apiErrorMessage(problem, 'Unable to load who helps whom.')))
    return () => {
      current = false
    }
  }, [])

  async function change(work: () => Promise<unknown>, done: string) {
    setBusy(true)
    setError('')
    setSaid('')
    try {
      await work()
      setData(await loading.current())
      setSaid(done)
    } catch (problem) {
      setError(apiErrorMessage(problem, 'That didn’t work. Try again.'))
    } finally {
      setBusy(false)
    }
  }
  return { data, busy, error, said, change }
}

function Outcome({ error, said }: { error: string; said: string }) {
  return (
    <>
      <FormError message={error} />
      <p role="status" className={said ? 'text-emerald-200' : 'sr-only'}>{said}</p>
    </>
  )
}

/** The password again, then the code, shown once. */
function NewCode({ twoStep, onMade, onCancel }: { twoStep: boolean; onMade: (code: HelperCode) => void; onCancel: () => void }) {
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      onMade(await makeHelperCode(password, twoStep ? code.trim() : undefined))
    } catch (problem) {
      setError(apiErrorMessage(problem, 'Unable to make a code. Try again.'))
      setCode('')
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} noValidate aria-label="Make a helper code" className="max-w-md space-y-4">
      <p className="rounded-lg border border-amber-300/40 bg-amber-400/10 p-3 text-amber-100">
        <strong>Did someone call, text or email you and ask for this?</strong> Then stop: it’s a scam. Security Hub never asks for a code.
      </p>
      <PasswordField label="Your password" hint="To be sure it’s you who decides." autoComplete="current-password" autoFocus value={password} onChange={(event) => setPassword(event.target.value)} />
      {twoStep && <CodeField value={code} onChange={(event) => setCode(event.target.value)} />}
      <FormError message={error} />
      <div className="flex flex-wrap gap-3">
        <button type="submit" disabled={busy || !password || (twoStep && !code.trim())} className={primary}>{busy ? 'Making…' : 'Make the code'}</button>
        <button type="button" disabled={busy} onClick={onCancel} className={secondary}>Cancel</button>
      </div>
    </form>
  )
}

function OneHelper({ helper, busy, onYes, onEnd }: { helper: Helper; busy: boolean; onYes: () => void; onEnd: (done: string) => void }) {
  const who = helper.name ?? 'this person'
  return (
    <li className="space-y-2 py-4">
      {helper.state === 'invited' ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p>A code nobody has used yet. It stops working {helper.code_expires_at && new Date(helper.code_expires_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}.</p>
          <button type="button" disabled={busy} onClick={() => onEnd('The code doesn’t work any more.')} className={secondary}>Take the code back</button>
        </div>
      ) : (
        <>
          <p><strong className="font-semibold text-white">{helper.name}</strong> <span className="break-all text-slate-400">{helper.email}</span></p>
          {helper.state === 'waiting' ? (
            <div className="space-y-3 rounded-lg border border-amber-300/40 bg-amber-400/10 p-4">
              <p className="text-amber-100"><strong>Is this the person you gave the code to?</strong> Anyone can type any name, so check the email address with them. They see nothing until you say yes.</p>
              <div className="flex flex-wrap gap-3">
                <button type="button" disabled={busy} onClick={onYes} className={primary}>Yes, let {who} look</button>
                <button type="button" disabled={busy} onClick={() => onEnd('Good. They saw nothing.')} className={secondary}>No, stop this</button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p>{helper.looked_at ? `Last looked ${ago(helper.looked_at)}.` : 'Hasn’t looked yet.'}</p>
              <button type="button" disabled={busy} onClick={() => onEnd(`${who} can’t see anything any more.`)} className={secondary}>Stop sharing with {who}</button>
            </div>
          )}
        </>
      )}
    </li>
  )
}

function WhoHelpsYou({ twoStep }: { twoStep: boolean }) {
  const { data, busy, error, said, change } = useChanges<Helpers>(getHelpers)
  const [asking, setAsking] = useState(false)
  const [made, setMade] = useState<HelperCode | null>(null)
  const notice = useRef<HTMLDivElement>(null)
  // The code is only worth showing while nobody has used it.
  const shown = made && data?.helpers.some((helper) => helper.id === made.id && helper.state === 'invited') ? made : null
  // The box comes once the list has loaded again, which is after the code was made.
  const shownId = shown?.id
  useLayoutEffect(() => {
    if (shownId) notice.current?.focus()
  }, [shownId])

  if (error && !data) return <section className={card}><FormError message={error} /></section>
  if (!data || (!data.available && data.helpers.length === 0)) return null

  return (
    <section aria-labelledby="helpers-heading" className={`${card} space-y-4`}>
      <div>
        <h2 id="helpers-heading" tabIndex={-1} className="flex scroll-mt-24 items-center gap-2 text-lg font-semibold text-white"><HeartHandshake size={18} className="text-cyan-300" aria-hidden="true" /> Let someone you trust help</h2>
        <p className="mt-1 max-w-3xl">Your grown-up child, or a friend who’s good with computers, can see how you’re doing from their own Security Hub account. They can look, and tell you what to do next. They can’t change anything.</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <h3 className="font-semibold text-white">They see</h3>
          <ul className="list-disc pl-5"><li>The name of your home</li><li>Your score and its parts</li><li>Your open to-dos: the title as you wrote it, the date and the priority</li></ul>
        </div>
        <div>
          <h3 className="font-semibold text-white">They never see</h3>
          <ul className="list-disc pl-5"><li>“I think I got hacked”</li><li>Which online accounts and devices you have</li><li>Passwords, settings, or who else is here</li></ul>
        </div>
      </div>
      <p>Each time they look, it’s written in your Audit Log. You can stop it here at any time, and it stops at once.</p>
      <Outcome error={error} said={said} />
      {shown && (
        <div ref={notice} tabIndex={-1} className="space-y-2 rounded-lg border border-emerald-400/30 bg-emerald-500/10 p-4 text-emerald-50">
          <p>Call them, or tell them in person. They type this on their own Account page. It works once, for 2 days, and won’t be shown again.</p>
          <p><code className="inline-block rounded-md bg-slate-950 px-3 py-2 font-mono text-lg tracking-wide text-white">{shown.code}</code></p>
          <p>Then the bell asks you if it’s really them.</p>
          <button type="button" onClick={() => setMade(null)} className={secondary}>Done</button>
        </div>
      )}
      {data.helpers.length > 0 && (
        <ul aria-label="Who helps you" className="divide-y divide-slate-800">
          {data.helpers.map((helper) => (
            <OneHelper key={helper.id} helper={helper} busy={busy}
              onYes={() => void change(() => confirmHelper(helper.id), `${helper.name} can see your score and to-dos now.`)}
              onEnd={(done) => void change(() => endHelper(helper.id), done)} />
          ))}
        </ul>
      )}
      {asking ? (
        <NewCode twoStep={twoStep} onCancel={() => setAsking(false)} onMade={(code) => {
          setAsking(false)
          setMade(code)
          void change(async () => {}, '')
        }} />
      ) : data.available && !shown && data.helpers.length < data.most && (
        <button type="button" onClick={() => setAsking(true)} className={secondary}>Make a code for someone</button>
      )}
    </section>
  )
}

function WhatYouSee({ look }: { look: Look }) {
  return (
    <div className="space-y-4 rounded-lg border border-slate-700 bg-slate-950/50 p-4">
      <p className="text-white">{look.score === null ? 'No score yet: they haven’t answered enough.' : <>Score: <strong className="text-lg">{look.score}</strong> of 100</>}</p>
      {look.parts.length > 0 && (
        <dl className="grid max-w-sm grid-cols-[1fr_auto] gap-x-6 gap-y-1">
          {look.parts.map((part) => <Row key={part.part} name={PARTS[part.part]}>{part.points} of {part.most}</Row>)}
        </dl>
      )}
      <div>
        <h4 className="font-semibold text-white">To do</h4>
        {look.tasks.length === 0 ? <p>Nothing open.</p> : (
          <ul className="list-disc space-y-1 pl-5">
            {look.tasks.map((task, index) => (
              <li key={index} className="break-words">
                {task.title}
                <span className="text-slate-400">{task.priority === 'high' && ' · High priority'}{task.due_date && ` · Due ${shortDate(task.due_date)}`}</span>
              </li>
            ))}
          </ul>
        )}
        {look.more_tasks > 0 && <p>And {look.more_tasks} more.</p>}
      </div>
      <p className="text-slate-400">You can only look. Call them and go through it together. Never ask for their password or a sign-in code: you don’t need it.</p>
    </div>
  )
}
const Row = ({ name, children }: { name: string; children: ReactNode }) => <><dt>{name}</dt><dd className="text-right text-white">{children}</dd></>

function WhomYouHelp() {
  const { data, busy, error, said, change } = useChanges<Helping>(getHelping)
  const [typing, setTyping] = useState(false)
  const [code, setCode] = useState('')
  const [open, setOpen] = useState<{ id: number; look: Look } | null>(null)

  if (!data || (!data.available && data.homes.length === 0)) return null
  return (
    <section aria-labelledby="helping-heading" className={`${card} space-y-4`}>
      <div>
        <h2 id="helping-heading" className="text-lg font-semibold text-white">People you help</h2>
        <p className="mt-1 max-w-3xl">Someone gave you a helper code? Type it here. They see your name and email address, and each time you look.</p>
      </div>
      <Outcome error={error} said={said} />
      {data.homes.length > 0 && (
        <ul aria-label="People you help" className="divide-y divide-slate-800">
          {data.homes.map((home) => (
            <li key={home.id} className="space-y-3 py-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h3 className="break-words font-semibold text-white">{home.name ?? 'Waiting for their yes'}</h3>
                <div className="flex flex-wrap gap-3">
                  {home.state === 'active' && (open?.id === home.id
                    ? <button type="button" onClick={() => setOpen(null)} className={secondary}>Close</button>
                    : <button type="button" disabled={busy} aria-label={`Look at ${home.name}`} className={secondary}
                        onClick={() => void change(async () => { setOpen(null); setOpen({ id: home.id, look: await lookAtHome(home.id) }) }, 'Here it is. They can see that you looked.')}>Look</button>)}
                  <button type="button" disabled={busy} aria-label={home.name ? `Stop helping ${home.name}` : 'Take your offer back'} className={secondary}
                    onClick={() => void change(async () => { await stopHelping(home.id); setOpen(null) }, 'Stopped. You can’t see anything of theirs any more.')}>{home.name ? 'Stop helping' : 'Take it back'}</button>
                </div>
              </div>
              {home.state === 'waiting' && <p>Ask them to open the bell in their Security Hub and say that it’s you.</p>}
              {open?.id === home.id && <WhatYouSee look={open.look} />}
            </li>
          ))}
        </ul>
      )}
      {data.available && (typing ? (
        <form aria-label="Type a helper code" className="max-w-md space-y-4" noValidate onSubmit={(event) => {
          event.preventDefault()
          void change(async () => {
            await offerHelp(code.trim())
            setCode('')
            setTyping(false)
          }, 'Good. Now they have to say yes.')
        }}>
          <TextField label="Helper code" hint="12 letters and numbers, like ABCD-EFGH-JKLM." maxLength={40} autoComplete="off" autoCapitalize="characters" autoCorrect="off" spellCheck={false} autoFocus value={code} onChange={(event) => setCode(event.target.value)} />
          <div className="flex flex-wrap gap-3">
            <button type="submit" disabled={busy || !code.trim()} className={primary}>Offer to help</button>
            <button type="button" onClick={() => setTyping(false)} className={secondary}>Cancel</button>
          </div>
        </form>
      ) : <button type="button" onClick={() => setTyping(true)} className={secondary}>I have a helper code</button>)}
    </section>
  )
}

/** On the Account page. Nothing shows in a copy of your own, where everyone you add already sees the score and to-dos. */
export default function FamilyHelper({ user }: { user: User }) {
  if (!user.server_hosted) return null
  return (
    <>
      {user.role === 'owner' && <WhoHelpsYou twoStep={Boolean(user.two_step_enabled_at)} />}
      <WhomYouHelp />
    </>
  )
}
