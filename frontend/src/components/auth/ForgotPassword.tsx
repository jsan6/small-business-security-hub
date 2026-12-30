import { useEffect, useState, type FormEvent } from 'react'
import {
  apiErrorMessage,
  askForReset,
  chooseNewPassword,
  getReset,
  sendResetCode,
  type EmailDelivery,
  type ResetProgress,
} from '../../services/api'
import { PASSWORD_HINT, newPasswordProblem } from '../../utils/passwords'
import { AuthLayout, SubmitButton } from './AuthScreens'
import { CodeField, FormError, PasswordField, TextField } from './fields'

const link = 'text-left text-sm font-medium text-cyan-300 underline-offset-2 hover:underline'

/** What to do without an email: the only way when this copy can't send any. */
function WithoutEmail() {
  return (
    <>
      Ask the workspace owner to reset it. If you run this copy yourself, use{' '}
      <code className="rounded bg-slate-950 px-1 py-0.5 text-xs text-slate-300">
        python -m app.manage reset-password
      </code>{' '}
      from the backend folder.
    </>
  )
}

/**
 * Email, then the emailed code, then a new password (backend/app/password_reset_api.py).
 * The server never says whether an account exists, so neither does this.
 */
export default function ForgotPassword({ delivery, startWith, onDone, onCancel }: {
  delivery: EmailDelivery
  /** What was already typed on the sign-in page. */
  startWith: string
  onDone: () => void
  onCancel: () => void
}) {
  const [progress, setProgress] = useState<ResetProgress>({ step: 'email', reference: null, expires_at: null })
  const [email, setEmail] = useState(startWith)
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  // Someone may have reloaded the page, or gone to look at their email in this tab.
  useEffect(() => {
    let ignore = false
    if (delivery !== 'unavailable') {
      getReset()
        .then((found) => {
          if (!ignore && found.step !== 'email') setProgress(found)
        })
        .catch(() => {}) // then it starts from the beginning
    }
    return () => {
      ignore = true
    }
  }, [delivery])

  async function run(action: () => Promise<void>, fallback: string) {
    try {
      setBusy(true)
      setError('')
      await action()
    } catch (err) {
      setError(apiErrorMessage(err, fallback))
    } finally {
      setBusy(false)
    }
  }

  function submitEmail(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!email.trim()) {
      setError('Enter the email you sign in with.')
      return
    }
    void run(async () => {
      setProgress(await askForReset(email.trim()))
      setCode('')
    }, 'Unable to ask for a code.')
  }

  function submitCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!code.trim()) {
      setError('Enter the 8-digit code from the email.')
      return
    }
    void run(async () => {
      setProgress(await sendResetCode(code.trim()))
      setCode('')
    }, 'Unable to check that code.')
  }

  function submitPassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const problem = newPasswordProblem(password, confirm, email)
    if (problem) {
      setError(problem)
      return
    }
    void run(async () => {
      await chooseNewPassword(password)
      onDone()
    }, 'Unable to change the password.')
  }

  function startAgain() {
    setProgress({ step: 'email', reference: null, expires_at: null })
    setCode('')
    setPassword('')
    setConfirm('')
    setError('')
  }

  const back = <button type="button" onClick={onCancel} className={link}>Back to sign in</button>

  if (delivery === 'unavailable') {
    return (
      <AuthLayout title="Forgot your password?" intro="This Security Hub can’t send email, so it can’t send you a code.">
        <p className="mb-5 text-sm leading-6 text-slate-300"><WithoutEmail /></p>
        {back}
      </AuthLayout>
    )
  }

  if (progress.step === 'password') {
    return (
      <AuthLayout title="Choose a new password" intro="That code was right. You’ll be signed out everywhere, and then sign in with your new password.">
        <form onSubmit={submitPassword} className="space-y-5" noValidate>
          <FormError message={error} />
          {/* Lets password managers save the new password to the right account. */}
          <input type="email" name="username" autoComplete="username" value={email} readOnly hidden />
          <PasswordField
            label="New password" required autoFocus autoComplete="new-password" hint={PASSWORD_HINT}
            value={password} onChange={(event) => setPassword(event.target.value)}
          />
          <PasswordField
            label="Confirm new password" required autoComplete="new-password"
            value={confirm} onChange={(event) => setConfirm(event.target.value)}
          />
          <SubmitButton busy={busy} label="Change password" busyLabel="Saving…" />
          <button type="button" onClick={startAgain} className={link}>Start again</button>
        </form>
      </AuthLayout>
    )
  }

  if (progress.step === 'code') {
    return (
      <AuthLayout
        title="Check your email"
        intro={progress.reference ? (
          <>
            If there’s an account with that email, and the address was confirmed, a code is on its way. Look for the email
            marked <strong className="text-white">{progress.reference}</strong>. The code works for 15 minutes, only in this browser.
          </>
        ) : 'Type the code from the email here.'}
      >
        <form onSubmit={submitCode} className="space-y-5" noValidate>
          <FormError message={error} />
          {delivery === 'caught' && (
            <p className="rounded-lg border border-slate-700 bg-slate-950/60 p-3 text-sm text-slate-300">
              Email isn’t set up on this Security Hub yet, so nothing is really sent. Whoever runs it can see the code
              with <code className="text-slate-100">python -m app.manage show-emails</code> on that computer.
            </p>
          )}
          <CodeField
            label="Code from the email" hint="8 digits." required autoFocus inputMode="numeric" invalid={!!error}
            value={code} onChange={(event) => setCode(event.target.value)}
          />
          <SubmitButton busy={busy} label="Continue" busyLabel="Checking…" />
          <details className="text-sm leading-6 text-slate-400">
            <summary className="cursor-pointer font-medium text-cyan-300">Nothing arrived?</summary>
            <p className="mt-2">
              Look in your junk or spam folder, and check that you typed the right address. If your address was never
              confirmed in Security Hub, no code is sent. Then: <WithoutEmail />
            </p>
          </details>
          <div className="flex flex-wrap gap-x-6 gap-y-3">
            <button type="button" onClick={startAgain} className={link}>Ask for a new code</button>
            {back}
          </div>
        </form>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout title="Forgot your password?" intro="We’ll email you a code. With it, you can choose a new password.">
      <form onSubmit={submitEmail} className="space-y-5" noValidate>
        <FormError message={error} />
        <TextField
          label="Email" type="email" required autoFocus autoComplete="username" invalid={!!error}
          value={email} onChange={(event) => setEmail(event.target.value)}
        />
        <SubmitButton busy={busy} label="Email me a code" busyLabel="Sending…" />
        <p className="text-sm leading-6 text-slate-400">
          If you use two-step sign-in, it stays on. You’ll still need a code from your app, or a recovery code, to sign in.
        </p>
        <div className="flex flex-wrap gap-x-6 gap-y-3">
          <button
            type="button" className={link}
            onClick={() => {
              setError('')
              setProgress({ step: 'code', reference: null, expires_at: null })
            }}
          >
            I already have a code
          </button>
          {back}
        </div>
      </form>
    </AuthLayout>
  )
}
