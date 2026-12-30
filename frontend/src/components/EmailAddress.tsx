import { useEffect, useState, type FormEvent } from 'react'
import { AtSign } from 'lucide-react'
import { apiErrorMessage, confirmEmail, getEmailAddress, sendEmailCode, type EmailAddressStatus, type User } from '../services/api'
import { CodeField, FormError } from './auth/fields'
import LoadError from './LoadError'
import { useLoading } from '../utils/useLoading'

const primary =
  'rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60'
const secondary =
  'inline-flex items-center gap-2 rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-60'

/** Your own email address on the Account page: is it confirmed, and confirming it with an emailed code. */
export default function EmailAddress({ user }: { user: Pick<User, 'email'> }) {
  const [state, setState] = useState<EmailAddressStatus | null>(null)
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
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

  async function run(action: () => Promise<EmailAddressStatus>, done: string, fallback: string) {
    try {
      setBusy(true)
      setError('')
      setNotice('')
      setState(await action())
      setCode('')
      setNotice(done)
    } catch (err) {
      setError(apiErrorMessage(err, fallback))
      // How many tries are left, or that the code has run out.
      getEmailAddress().then(setState).catch(() => {})
    } finally {
      setBusy(false)
    }
  }

  function send() {
    void run(sendEmailCode, 'A new code is on its way. The one before it no longer works.', 'Unable to send a code.')
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void run(() => confirmEmail(code), 'Your email address is confirmed.', 'Unable to check that code.')
  }

  const waiting = state?.waiting

  return (
    <section aria-labelledby="email-address-heading" className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
      <h2 id="email-address-heading" tabIndex={-1} className="scroll-mt-24 flex items-center gap-2 text-lg font-semibold text-white">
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
        {state && !state.confirmed && state.delivery === 'unavailable' && (
          <p className="text-sm text-slate-400">This Security Hub can’t send email to your address, so there’s nothing to do here.</p>
        )}

        {state && !state.confirmed && state.delivery !== 'unavailable' && (
          waiting ? (
            <form onSubmit={submit} className="space-y-4" noValidate>
              {waiting.not_sent ? (
                <p className="text-sm text-amber-200">
                  The email with code {waiting.reference} couldn’t be sent. Try again in a few minutes.
                </p>
              ) : (
                <p className="text-sm text-slate-300">
                  Look for the email marked <strong className="text-white">{waiting.reference}</strong>. The code in it works
                  until {new Date(waiting.expires_at).toLocaleTimeString(undefined, { timeStyle: 'short' })}. If it isn’t
                  there in a minute or two, look in your junk or spam folder.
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
                  {busy ? 'Checking…' : 'Confirm'}
                </button>
                <button type="button" className={secondary} disabled={busy} onClick={send}>Send a new code</button>
              </div>
            </form>
          ) : (
            <button type="button" className={primary} disabled={busy} onClick={send}>
              {busy ? 'Sending…' : 'Email me a code'}
            </button>
          )
        )}
      </div>
    </section>
  )
}
