import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { AtSign } from 'lucide-react'
import {
  apiErrorMessage,
  askToChangeEmail,
  confirmEmail,
  finishChangingEmail,
  getEmailAddress,
  sendEmailCode,
  stopChangingEmail,
  type EmailAddressStatus,
  type User,
  type WaitingCode,
} from '../services/api'
import { CodeField, FormError, PasswordField, TextField } from './auth/fields'
import LoadError from './LoadError'
import { useLoading } from '../utils/useLoading'

const primary =
  'rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60'
const secondary =
  'inline-flex items-center gap-2 rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-60'

/** Which email to look for, and the box for the code in it. */
export function EmailedCode({ waiting, caught, where, label, busy, onCode, children }: {
  waiting: WaitingCode
  /** Email isn't set up: the code waits on the computer that runs this. */
  caught: boolean
  where?: string
  label: string
  busy: boolean
  onCode: (code: string) => void
  children: ReactNode
}) {
  const [code, setCode] = useState('')

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    onCode(code)
  }

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {waiting.not_sent ? (
        <p className="text-sm text-amber-200">
          The email with code {waiting.reference} couldn’t be sent. Try again in a few minutes.
        </p>
      ) : (
        <p className="break-words text-sm text-slate-300">
          {where && !caught && <>We sent an email to <strong className="text-white">{where}</strong>. </>}
          Look for the email marked <strong className="text-white">{waiting.reference}</strong>. The code in it works
          until {new Date(waiting.expires_at).toLocaleTimeString(undefined, { timeStyle: 'short' })}.
          {!caught && ' If it isn’t there in a minute or two, look in your junk or spam folder.'}
        </p>
      )}
      <CodeField
        label="Code from the email"
        hint="8 digits."
        required
        inputMode="numeric"
        value={code}
        onChange={(event) => setCode(event.target.value)}
      />
      <div className="flex flex-wrap gap-3">
        <button type="submit" className={primary} disabled={busy || !code.trim()}>
          {busy ? 'Checking…' : label}
        </button>
        {children}
      </div>
    </form>
  )
}

/** Your own email address on the Account page: is it confirmed, confirming it, and changing it. */
export default function EmailAddress({ user, onUserChange }: { user: User; onUserChange: (user: User) => void }) {
  const [state, setState] = useState<EmailAddressStatus | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState(false)
  const [newEmail, setNewEmail] = useState('')
  const [password, setPassword] = useState('')
  const [twoStepCode, setTwoStepCode] = useState('')
  const heading = useRef<HTMLHeadingElement>(null)
  const loading = useLoading('Unable to load your email address.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let current = true
    getEmailAddress()
      .then((value) => {
        if (!current) return
        setState(value)
        loaded()
      })
      .catch((err) => {
        if (!current) return
        setState(null)
        failed(err)
      })
    return () => {
      current = false
    }
  }, [user.email, attempt, loaded, failed])

  async function run(action: () => Promise<EmailAddressStatus>, done: string, fallback: string): Promise<boolean> {
    try {
      setBusy(true)
      setError('')
      setNotice('')
      const next = await action()
      setState(next)
      setNotice(done)
      if (next.email !== user.email) onUserChange({ ...user, email: next.email })
      return true
    } catch (err) {
      setError(apiErrorMessage(err, fallback))
      // How many tries are left, or that the code has run out.
      getEmailAddress().then(setState).catch(() => {})
      return false
    } finally {
      setBusy(false)
    }
  }

  function send() {
    void run(sendEmailCode, 'A new code is on its way. The one before it no longer works.', 'Unable to send a code.')
  }

  function closeForm() {
    setEditing(false)
    setPassword('')
    setTwoStepCode('')
    setError('')
    heading.current?.focus()
  }

  async function askToChange(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (user.two_step_enabled_at && !twoStepCode.trim()) {
      setError('Enter the code from your authenticator app.')
      return
    }
    const asked = await run(
      () => askToChangeEmail(newEmail.trim(), password, user.two_step_enabled_at ? twoStepCode.trim() : undefined),
      '', 'Unable to change your email address.')
    if (asked) {
      setNewEmail('')
      closeForm()
    }
  }

  async function finishChanging(code: string) {
    const changed = await run(
      () => finishChangingEmail(code),
      'Your email address is changed. Sign in with the new one from now on. You’ve been signed out everywhere else.',
      'Unable to check that code.')
    if (changed) heading.current?.focus()
  }

  const waiting = state?.waiting
  const changing = state?.changing

  return (
    <section aria-labelledby="email-address-heading" className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
      <h2 id="email-address-heading" ref={heading} tabIndex={-1} className="scroll-mt-24 flex items-center gap-2 text-lg font-semibold text-white">
        <AtSign size={20} className="text-cyan-400" aria-hidden="true" />
        Your email address
      </h2>
      <p className="mt-1 break-words text-sm text-slate-400">
        You sign in with {user.email}. Once it’s confirmed, we can email you a code if you ever
        forget your password.
      </p>

      <div className="mt-5 space-y-4">
        {notice && (
          <p role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-500/10 p-3 text-sm text-emerald-100">
            {notice}
          </p>
        )}
        <FormError message={error} />
        <LoadError loading={loading} showsOlderData={false} />
        {!state && !loading.error && <p role="status" className="text-sm text-slate-400">Loading…</p>}

        {/* Only what the server said: never a guess about whether it's confirmed. */}
        {state && (
          <p className="text-sm text-slate-200">
            {state.confirmed ? (
              <span className="font-semibold text-emerald-300">Confirmed.</span>
            ) : (
              <><span className="font-semibold text-amber-300">Not confirmed.</span> You can use everything meanwhile.</>
            )}
          </p>
        )}

        {state?.delivery === 'caught' && (
          <p className="rounded-lg border border-slate-700 bg-slate-950/60 p-3 text-sm text-slate-300">
            Email isn’t set up on this Security Hub yet, so nothing is really sent. Codes are kept on the computer that
            runs it, where <code className="text-slate-100">python -m app.manage show-emails</code> shows them. Once email
            is set up, you’ll confirm your address again.
          </p>
        )}
        {state?.delivery === 'unavailable' && (
          <p className="text-sm text-slate-400">
            This Security Hub can’t send email to your address, so it can’t be confirmed or changed here. Whoever runs
            this Security Hub can change it for you.
          </p>
        )}

        {state && !state.confirmed && !changing && !editing && state.delivery !== 'unavailable' && (
          waiting ? (
            <EmailedCode
              key={waiting.reference}
              waiting={waiting}
              caught={state.delivery === 'caught'}
              label="Confirm"
              busy={busy}
              onCode={(code) => void run(() => confirmEmail(code), 'Your email address is confirmed.', 'Unable to check that code.')}
            >
              <button type="button" className={secondary} disabled={busy} onClick={send}>Send a new code</button>
            </EmailedCode>
          ) : (
            <button type="button" className={primary} disabled={busy} onClick={send}>
              {busy ? 'Sending…' : 'Email me a code'}
            </button>
          )
        )}

        {changing && (
          <EmailedCode
            key={changing.reference}
            waiting={changing}
            caught={state?.delivery === 'caught'}
            where={changing.new_email}
            label="Change my address"
            busy={busy}
            onCode={(code) => void finishChanging(code)}
          >
            <button
              type="button"
              className={secondary}
              disabled={busy}
              onClick={() => void run(stopChangingEmail, 'Stopped. Your address is still the same.', 'Unable to stop the change.')}
            >
              Keep my address
            </button>
          </EmailedCode>
        )}

        {state && !changing && state.delivery !== 'unavailable' && (
          editing ? (
            <form onSubmit={askToChange} aria-label="Change your email address" className="space-y-5 border-t border-slate-800 pt-5" noValidate>
              <p className="text-sm text-slate-300">
                We’ll email a code to the new address. Nothing changes until you type it in here.
              </p>
              <TextField
                label="New email address"
                type="email"
                autoComplete="email"
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
                autoFocus
                required
                maxLength={254}
                value={newEmail}
                onChange={(event) => setNewEmail(event.target.value)}
              />
              <PasswordField
                label="Your current password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
              {user.two_step_enabled_at && (
                <CodeField required value={twoStepCode} onChange={(event) => setTwoStepCode(event.target.value)} />
              )}
              <div className="flex flex-wrap gap-3">
                <button type="submit" className={primary} disabled={busy || !newEmail.trim() || !password}>
                  {busy ? 'Sending…' : 'Send the code'}
                </button>
                <button type="button" className={secondary} disabled={busy} onClick={closeForm}>Cancel</button>
              </div>
            </form>
          ) : (
            <button type="button" className={secondary} disabled={busy} onClick={() => { setEditing(true); setNotice(''); setError('') }}>
              Change email address
            </button>
          )
        )}
      </div>
    </section>
  )
}
