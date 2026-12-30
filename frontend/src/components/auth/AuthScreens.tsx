import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { Info, Shield } from 'lucide-react'

import axios from 'axios'
import {
  acceptInvite,
  apiErrorMessage,
  changePassword,
  checkInvite,
  checkSignupLink,
  finishTwoStep,
  login,
  logout,
  needsTwoStep,
  PRIVACY_PATH,
  setupOwner,
  signUp,
  unsubscribeEmail,
  type InvitePreview,
  type User,
} from '../../services/api'
import { PROFILE_CHOICES, type WorkspaceProfile } from '../../workspace'

import { CodeField, FormError, PasswordField, TextField } from './fields'
import { PASSWORD_HINT, PASSWORD_MIN_LENGTH, newPasswordProblem } from '../../utils/passwords'

function AuthLayout({
  title,
  intro,
  children,
}: {
  title: string
  intro: ReactNode
  children: ReactNode
}) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[#080d18] px-4 py-10 text-slate-200">
      <main className="w-full max-w-md">
        <div className="mb-8 flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-300">
            <Shield size={24} aria-hidden="true" />
          </div>
          <p className="text-sm font-bold tracking-wide text-white">SECURITY HUB</p>
        </div>

        <div className="rounded-2xl border border-slate-700 bg-slate-900 p-6 shadow-2xl sm:p-8">
          <h1 className="text-2xl font-semibold tracking-tight text-white">{title}</h1>
          <div className="mt-2 text-sm leading-6 text-slate-300">{intro}</div>
          <div className="mt-6">{children}</div>
        </div>
        <p className="mt-6 text-center text-xs">
          <a href={PRIVACY_PATH} className="text-slate-400 underline-offset-2 hover:text-slate-200 hover:underline">
            Privacy
          </a>
        </p>
      </main>
    </div>
  )
}

function SubmitButton({ busy, label, busyLabel }: { busy: boolean; label: string; busyLabel: string }) {
  return (
    <button
      type="submit"
      disabled={busy}
      aria-disabled={busy}
      className="w-full rounded-lg bg-blue-600 px-5 py-3 text-base font-semibold text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
    >
      {busy ? busyLabel : label}
    </button>
  )
}

// -----------------------------------------
// First run
// -----------------------------------------

/** First-run setup, or (mode "signup") a new account with a workspace of its own. */
export function SetupScreen({
  onDone,
  mode = 'setup',
  onSignIn,
  signupToken,
}: {
  onDone: (user: User) => void
  mode?: 'setup' | 'signup'
  onSignIn?: () => void
  /** From the admin's sign-up link, when sign-up is invite-only. */
  signupToken?: string
}) {
  const [profile, setProfile] = useState<WorkspaceProfile | null>(null)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (!profile) {
      setError('Choose who Security Hub is for. You can change this later.')
      return
    }

    const problem = newPasswordProblem(password, confirm, email)
    if (problem) {
      setError(problem)
      return
    }

    try {
      setBusy(true)
      setError('')
      const details = { name: name.trim(), email: email.trim(), password, profile }
      onDone(await (mode === 'signup' ? signUp({ ...details, signup_token: signupToken }) : setupOwner(details)))
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to create the account.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthLayout
      title="Create your account"
      intro={
        mode === 'signup' ? (
          <>
            Your account comes with a workspace of its own. Only you, and
            people you add later, can see what's in it.
          </>
        ) : (
          <>
            This is the first time Security Hub has been opened. Create the
            account you'll use to sign in. You'll be its owner, and you can add
            other people later if you want to.
          </>
        )
      }
    >
      <form onSubmit={handleSubmit} className="space-y-5" noValidate>
        <FormError message={error} />

        <fieldset aria-describedby="profile-hint">
          <legend className="mb-1 text-sm font-medium text-slate-200">Who is Security Hub for?</legend>
          <p id="profile-hint" className="mb-3 text-sm text-slate-400">
            This picks your checklist and wording. You can change it later on the Account page.
          </p>
          <div className="grid gap-3">
            {PROFILE_CHOICES.map((choice) => {
              const selected = profile === choice.value
              return (
                <label
                  key={choice.value}
                  className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 ${
                    selected ? 'border-blue-500 bg-blue-500/10' : 'border-slate-600 hover:bg-slate-800/50'
                  }`}
                >
                  <input
                    type="radio"
                    name="profile"
                    value={choice.value}
                    checked={selected}
                    required
                    aria-invalid={!!error && !profile}
                    onChange={() => setProfile(choice.value)}
                    className="mt-1 h-4 w-4 shrink-0 accent-blue-500"
                  />
                  <span>
                    <span className="block text-sm font-medium text-white">{choice.title}</span>
                    <span className="block text-sm text-slate-400">{choice.description}</span>
                  </span>
                </label>
              )
            })}
          </div>
        </fieldset>

        <TextField
          label="Your name"
          required
          maxLength={120}
          autoComplete="name"
          value={name}
          onChange={(event) => setName(event.target.value)}
        />

        <TextField
          label="Email"
          type="email"
          required
          maxLength={254}
          autoComplete="email"
          hint="You'll use this to sign in. You can confirm it later with a code we email you."
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />

        <PasswordField
          label="Password"
          required
          autoComplete="new-password"
          hint={PASSWORD_HINT}
          invalid={!!error && password.length > 0 && password.length < PASSWORD_MIN_LENGTH}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />

        <PasswordField
          label="Confirm password"
          required
          autoComplete="new-password"
          invalid={!!error && confirm !== password}
          value={confirm}
          onChange={(event) => setConfirm(event.target.value)}
        />

        <p className="flex gap-2 rounded-lg bg-slate-800/60 p-3 text-sm leading-6 text-slate-300">
          <Info size={18} className="mt-1 shrink-0 text-cyan-300" aria-hidden="true" />
          <span>
            There's no email reset. If you forget this password, whoever runs
            the app can reset it with{' '}
            <code className="rounded bg-slate-950 px-1 py-0.5 text-xs">
              python -m app.manage reset-password
            </code>
            .
          </span>
        </p>

        <SubmitButton busy={busy} label="Create account" busyLabel="Creating account…" />

        {onSignIn && (
          <p className="text-sm text-slate-400">
            Already have an account?{' '}
            <button type="button" onClick={onSignIn} className="font-medium text-cyan-300 hover:underline">
              Sign in
            </button>
          </p>
        )}
      </form>
    </AuthLayout>
  )
}

// -----------------------------------------
// Sign in
// -----------------------------------------

export function LoginScreen({
  notice,
  onDone,
  onSignUp,
}: {
  notice?: string
  onDone: (user: User) => void
  onSignUp?: () => void
}) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [showForgot, setShowForgot] = useState(false)
  // After a right password, when two-step sign-in is on: the code step.
  const [codeStep, setCodeStep] = useState(false)
  const [code, setCode] = useState('')

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (!email.trim() || !password) {
      setError('Enter your email and password.')
      return
    }

    try {
      setBusy(true)
      setError('')
      const result = await login(email.trim(), password)
      setPassword('')
      if (needsTwoStep(result)) {
        setCodeStep(true)
      } else {
        onDone(result)
      }
    } catch (err) {
      setPassword('')
      setError(apiErrorMessage(err, 'Unable to sign in.'))
    } finally {
      setBusy(false)
    }
  }

  async function handleCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (!code.trim()) {
      setError('Enter the code from your authenticator app.')
      return
    }

    try {
      setBusy(true)
      setError('')
      onDone(await finishTwoStep(code.trim()))
    } catch (err) {
      setCode('')
      const message = apiErrorMessage(err, 'Unable to sign in.')
      // Timed out or too many wrong codes: back to the password.
      if (axios.isAxiosError(err) && err.response?.status === 401) {
        setCodeStep(false)
      }
      setError(message)
    } finally {
      setBusy(false)
    }
  }

  function startAgain() {
    setCodeStep(false)
    setCode('')
    setError('')
  }

  if (codeStep) {
    return (
      <AuthLayout title="Two-step sign-in" intro="Enter the 6-digit code from your authenticator app.">
        <form onSubmit={handleCode} className="space-y-5" noValidate>
          <FormError message={error} />

          <CodeField
            label="Code"
            hint="No phone? Enter one of your recovery codes instead, like 7KQ4-M2XD-9WPH. Each one works once."
            required
            autoFocus
            inputMode="text"
            invalid={!!error}
            value={code}
            onChange={(event) => setCode(event.target.value)}
          />

          <SubmitButton busy={busy} label="Sign in" busyLabel="Checking…" />

          <button type="button" onClick={startAgain} className="text-sm font-medium text-cyan-300 hover:underline">
            Start again with a different account
          </button>
        </form>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout title="Sign in" intro="Sign in to your Security Hub workspace.">
      <form onSubmit={handleSubmit} className="space-y-5" noValidate>
        {notice && !error && (
          <p role="status" className="rounded-lg border border-blue-400/30 bg-blue-500/10 p-3 text-sm text-blue-100">
            {notice}
          </p>
        )}

        <FormError message={error} />

        <TextField
          label="Email"
          type="email"
          required
          autoComplete="username"
          autoFocus
          invalid={!!error}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />

        <PasswordField
          label="Password"
          required
          autoComplete="current-password"
          invalid={!!error}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />

        <SubmitButton busy={busy} label="Sign in" busyLabel="Signing in…" />

        {onSignUp && (
          <p className="text-sm text-slate-400">
            New to Security Hub?{' '}
            <button type="button" onClick={onSignUp} className="font-medium text-cyan-300 hover:underline">
              Create an account
            </button>
          </p>
        )}

        <div className="text-sm leading-6 text-slate-400">
          {/* Only the link shows until it's clicked. A page that emails a
              one-time code comes later, once email is set up. */}
          <button
            type="button"
            aria-expanded={showForgot}
            aria-controls="forgot-password-help"
            onClick={() => setShowForgot((open) => !open)}
            className="font-medium text-cyan-300 underline-offset-2 hover:underline"
          >
            Forgot your password?
          </button>
          <p id="forgot-password-help" hidden={!showForgot} className="mt-2">
            Ask the workspace owner to reset it. If you run this copy
            yourself, use{' '}
            <code className="rounded bg-slate-950 px-1 py-0.5 text-xs text-slate-300">
              python -m app.manage reset-password
            </code>{' '}
            from the backend folder.
          </p>
        </div>
      </form>
    </AuthLayout>
  )
}

// -----------------------------------------
// Change password (form shared with the Account page)
// -----------------------------------------

export function ChangePasswordForm({
  user,
  submitLabel = 'Change password',
  onDone,
}: {
  user: User
  submitLabel?: string
  onDone: (user: User) => void
}) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const twoStep = Boolean(user.two_step_enabled_at)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    const problem = newPasswordProblem(next, confirm, user.email)
      || (twoStep && !code.trim() ? 'Enter the code from your authenticator app.' : '')
    if (problem) {
      setError(problem)
      return
    }

    try {
      setBusy(true)
      setError('')
      const updated = await changePassword(current, next, twoStep ? code.trim() : undefined)
      setCurrent('')
      setNext('')
      setConfirm('')
      setCode('')
      onDone(updated)
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to change the password.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-5" noValidate>
      <FormError message={error} />

      {/* Lets password managers save the new password to the right account. */}
      <input type="email" name="username" autoComplete="username" value={user.email} readOnly hidden />

      <PasswordField
        label={user.must_change_password ? 'Temporary password' : 'Current password'}
        required
        autoComplete="current-password"
        value={current}
        onChange={(event) => setCurrent(event.target.value)}
      />

      <PasswordField
        label="New password"
        required
        autoComplete="new-password"
        hint={PASSWORD_HINT}
        value={next}
        onChange={(event) => setNext(event.target.value)}
      />

      <PasswordField
        label="Confirm new password"
        required
        autoComplete="new-password"
        value={confirm}
        onChange={(event) => setConfirm(event.target.value)}
      />

      {twoStep && (
        <CodeField required value={code} onChange={(event) => setCode(event.target.value)} />
      )}

      <SubmitButton busy={busy} label={submitLabel} busyLabel="Saving…" />
    </form>
  )
}

export function ForcedPasswordChangeScreen({
  user,
  onDone,
  onSignOut,
}: {
  user: User
  onDone: (user: User) => void
  onSignOut: () => void
}) {
  async function handleSignOut() {
    try {
      await logout()
    } finally {
      onSignOut()
    }
  }

  return (
    <AuthLayout
      title="Choose a new password"
      intro={
        <>
          Welcome, {user.name}. You signed in with a temporary password. Choose
          your own password to continue.
        </>
      }
    >
      <ChangePasswordForm user={user} submitLabel="Save and continue" onDone={onDone} />

      <button
        type="button"
        onClick={() => void handleSignOut()}
        className="mt-4 w-full rounded-lg px-5 py-2.5 text-sm font-medium text-slate-300 hover:bg-slate-800 hover:text-white"
      >
        Sign out instead
      </button>
    </AuthLayout>
  )
}

// -----------------------------------------
// Accepting an invite link
// -----------------------------------------

type InviteCheck =
  | { status: 'checking' }
  | { status: 'invalid'; message: string }
  | { status: 'ready'; preview: InvitePreview }

/** Opened from an invite link: create an account in the workspace that sent it. */
export function InviteScreen({
  token,
  signedInAs,
  onDone,
  onLeave,
  onSignOut,
}: {
  token: string
  /** Someone is already signed in on this browser. */
  signedInAs?: User
  onDone: (user: User) => void
  onLeave: () => void
  onSignOut: () => void
}) {
  const [check, setCheck] = useState<InviteCheck>({ status: 'checking' })
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  // Checking a link changes nothing; it only says what the link is for.
  useEffect(() => {
    if (signedInAs) return
    let ignore = false

    checkInvite(token)
      .then((preview) => {
        if (!ignore) setCheck({ status: 'ready', preview })
      })
      .catch((err) => {
        if (!ignore) setCheck({ status: 'invalid', message: apiErrorMessage(err, 'Unable to check this invite link.') })
      })

    return () => {
      ignore = true
    }
  }, [token, signedInAs])

  async function handleSignOut() {
    try {
      await logout()
    } finally {
      onSignOut()
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    const problem = newPasswordProblem(password, confirm, email)
    if (problem) {
      setError(problem)
      return
    }

    try {
      setBusy(true)
      setError('')
      onDone(await acceptInvite({ token, name: name.trim(), email: email.trim(), password }))
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to accept the invite.'))
    } finally {
      setBusy(false)
    }
  }

  if (signedInAs) {
    return (
      <AuthLayout
        title="You're already signed in"
        intro={
          <>
            This browser is signed in as <strong className="text-white">{signedInAs.email}</strong>. An invite
            link creates a new account, so sign out first if it's meant for you.
          </>
        }
      >
        <div className="space-y-3">
          <button
            type="button"
            onClick={() => void handleSignOut()}
            className="w-full rounded-lg bg-blue-600 px-5 py-3 text-base font-semibold text-white hover:bg-blue-700"
          >
            Sign out and accept the invite
          </button>
          <button
            type="button"
            onClick={onLeave}
            className="w-full rounded-lg px-5 py-2.5 text-sm font-medium text-slate-300 hover:bg-slate-800 hover:text-white"
          >
            Go to Security Hub instead
          </button>
        </div>
      </AuthLayout>
    )
  }

  if (check.status === 'checking') {
    return (
      <div role="status" className="flex min-h-screen items-center justify-center bg-[#080d18] text-sm text-slate-300">
        Checking your invite…
      </div>
    )
  }

  if (check.status === 'invalid') {
    return (
      <AuthLayout title="This invite link doesn't work" intro={<span role="alert">{check.message}</span>}>
        <button
          type="button"
          onClick={onLeave}
          className="w-full rounded-lg bg-blue-600 px-5 py-3 text-base font-semibold text-white hover:bg-blue-700"
        >
          Go to sign in
        </button>
      </AuthLayout>
    )
  }

  const { preview } = check
  const workspace = preview.workspace_name || 'a Security Hub workspace'
  const expires = new Date(preview.expires_at).toLocaleDateString(undefined, { dateStyle: 'medium' })

  return (
    <AuthLayout
      title={`Join ${workspace}`}
      intro={
        <>
          {preview.invited_by ?? 'An owner'} invited you to join as {preview.role === 'owner' ? 'an owner' : 'a member'}.
          Create your account to accept. The link works once, until {expires}.
        </>
      }
    >
      <form onSubmit={handleSubmit} className="space-y-5" noValidate>
        <FormError message={error} />

        <TextField
          label="Your name"
          required
          maxLength={120}
          autoComplete="name"
          autoFocus
          value={name}
          onChange={(event) => setName(event.target.value)}
        />

        <TextField
          label="Email"
          type="email"
          required
          maxLength={254}
          autoComplete="email"
          hint="You'll use this to sign in. You can confirm it later with a code we email you."
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />

        <PasswordField
          label="Password"
          required
          autoComplete="new-password"
          hint={PASSWORD_HINT}
          invalid={!!error && password.length > 0 && password.length < PASSWORD_MIN_LENGTH}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />

        <PasswordField
          label="Confirm password"
          required
          autoComplete="new-password"
          invalid={!!error && confirm !== password}
          value={confirm}
          onChange={(event) => setConfirm(event.target.value)}
        />

        <SubmitButton busy={busy} label="Create account and join" busyLabel="Joining…" />

        <p className="text-sm text-slate-400">
          Already have an account?{' '}
          <button type="button" onClick={onLeave} className="font-medium text-cyan-300 hover:underline">
            Sign in
          </button>
        </p>
      </form>
    </AuthLayout>
  )
}

// -----------------------------------------
// Unsubscribe link from a weekly email
// -----------------------------------------

/**
 * Opened from an email's unsubscribe link (…#unsubscribe=token). Nothing
 * changes until the button is pressed, so a mail scanner that opens the link
 * can't unsubscribe anyone. No sign-in needed.
 */
export function UnsubscribeScreen({ token, onLeave }: { token: string; onLeave: () => void }) {
  const [status, setStatus] = useState<'ready' | 'busy' | 'done'>('ready')
  const [error, setError] = useState('')

  async function stop() {
    try {
      setStatus('busy')
      setError('')
      await unsubscribeEmail(token)
      setStatus('done')
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to turn off the weekly email.'))
      setStatus('ready')
    }
  }

  if (status === 'done') {
    return (
      <AuthLayout
        title="You’re unsubscribed"
        intro={
          <span role="status">
            You won’t get the weekly summary anymore. You can turn it back on any time from your Account page.
          </span>
        }
      >
        <button
          type="button"
          onClick={onLeave}
          className="w-full rounded-lg bg-blue-600 px-5 py-3 text-base font-semibold text-white hover:bg-blue-700"
        >
          Go to Security Hub
        </button>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout
      title="Stop the weekly email?"
      intro="You’ll stop getting the Monday summary of your security score and reminders. Nothing else changes."
    >
      <div className="space-y-3">
        <FormError message={error} />
        <button
          type="button"
          onClick={() => void stop()}
          disabled={status === 'busy'}
          aria-disabled={status === 'busy'}
          className="w-full rounded-lg bg-blue-600 px-5 py-3 text-base font-semibold text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {status === 'busy' ? 'Turning off…' : 'Stop weekly emails'}
        </button>
        <button
          type="button"
          onClick={onLeave}
          className="w-full rounded-lg px-5 py-2.5 text-sm font-medium text-slate-300 hover:bg-slate-800 hover:text-white"
        >
          Keep getting them
        </button>
      </div>
    </AuthLayout>
  )
}

// -----------------------------------------
// Sign-up link from the admin (SIGNUP_MODE=invite)
// -----------------------------------------

/**
 * Opened from a sign-up link (…#signup=token). Checks the link first, which
 * changes nothing, then shows the usual sign-up form with the token attached.
 * The account gets a new workspace of its own.
 */
export function SignupLinkScreen({
  token,
  signedInAs,
  onDone,
  onLeave,
  onSignOut,
}: {
  token: string
  signedInAs?: User
  onDone: (user: User) => void
  onLeave: () => void
  onSignOut: () => void
}) {
  const [check, setCheck] = useState<'checking' | 'ready' | string>('checking')

  useEffect(() => {
    if (signedInAs) return
    let ignore = false

    checkSignupLink(token)
      .then(() => {
        if (!ignore) setCheck('ready')
      })
      .catch((err) => {
        if (!ignore) setCheck(apiErrorMessage(err, 'Unable to check this sign-up link.'))
      })

    return () => {
      ignore = true
    }
  }, [token, signedInAs])

  async function handleSignOut() {
    try {
      await logout()
    } finally {
      onSignOut()
    }
  }

  if (signedInAs) {
    return (
      <AuthLayout
        title="You're already signed in"
        intro={
          <>
            This browser is signed in as <strong className="text-white">{signedInAs.email}</strong>. A sign-up link
            creates a new account, so sign out first if it's meant for you.
          </>
        }
      >
        <div className="space-y-3">
          <button
            type="button"
            onClick={() => void handleSignOut()}
            className="w-full rounded-lg bg-blue-600 px-5 py-3 text-base font-semibold text-white hover:bg-blue-700"
          >
            Sign out and create an account
          </button>
          <button
            type="button"
            onClick={onLeave}
            className="w-full rounded-lg px-5 py-2.5 text-sm font-medium text-slate-300 hover:bg-slate-800 hover:text-white"
          >
            Go to Security Hub instead
          </button>
        </div>
      </AuthLayout>
    )
  }

  if (check === 'checking') {
    return (
      <div role="status" className="flex min-h-screen items-center justify-center bg-[#080d18] text-sm text-slate-300">
        Checking your sign-up link…
      </div>
    )
  }

  if (check !== 'ready') {
    return (
      <AuthLayout title="This sign-up link doesn't work" intro={<span role="alert">{check}</span>}>
        <button
          type="button"
          onClick={onLeave}
          className="w-full rounded-lg bg-blue-600 px-5 py-3 text-base font-semibold text-white hover:bg-blue-700"
        >
          Go to sign in
        </button>
      </AuthLayout>
    )
  }

  return <SetupScreen mode="signup" signupToken={token} onDone={onDone} onSignIn={onLeave} />
}
