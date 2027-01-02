import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { Shield } from 'lucide-react'

import axios from 'axios'
import {
  acceptInvite,
  apiErrorMessage,
  BAD_DAY_PATH,
  CHECK_PATH,
  DEMO_PATH,
  changePassword,
  checkInvite,
  checkSignupLink,
  finishTwoStep,
  login,
  logout,
  needsTwoStep,
  TRUST_PATH,
  setupOwner,
  signUp,
  unsubscribeEmail,
  type User,
} from '../../services/api'
import { A_ROLE, PROFILE_CHOICES, type WorkspaceProfile } from '../../workspace'
import type { Carried } from '../../data/freeCheck'
import { guessCountry } from '../../utils/country'
import CountryField from '../CountryField'

import { CodeField, FormError, PasswordField, TextField } from './fields'
import { wasRefused } from '../../utils/apiError'
import { useLoading } from '../../utils/useLoading'
import LoadError from '../LoadError'
import SiteLinks from '../SiteLinks'
import { PASSWORD_HINT, PASSWORD_MIN_LENGTH, newPasswordProblem } from '../../utils/passwords'

export function AuthLayout({
  title,
  intro,
  children,
}: {
  title: string
  intro: ReactNode
  children: ReactNode
}) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-page px-4 py-10 text-ink">
      <main className="w-full max-w-md">
        <div className="mb-8 flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-accent-soft text-link">
            <Shield size={24} aria-hidden="true" />
          </div>
          <p className="text-sm font-bold tracking-wide text-ink">SECURITY HUB</p>
        </div>

        <div className="rounded-2xl border border-line bg-card p-6 shadow-2xl sm:p-8">
          <h1 tabIndex={-1} className="text-2xl font-semibold tracking-tight text-ink focus:outline-none">{title}</h1>
          <div className="mt-2 text-sm leading-6 text-body">{intro}</div>
          <div className="mt-6">{children}</div>
        </div>
        <p className="mt-6 text-center text-xs">
          <SiteLinks />
        </p>
      </main>
    </div>
  )
}

export function SubmitButton({ busy, label, busyLabel, quiet = false }: { busy: boolean; label: string; busyLabel: string; quiet?: boolean }) {
  return (
    <button
      type="submit"
      disabled={busy}
      aria-disabled={busy}
      className={`btn w-full ${quiet ? 'btn-quiet' : 'btn-main'}`}
    >
      {busy ? busyLabel : label}
    </button>
  )
}

// -----------------------------------------
// First run
// -----------------------------------------

/** Only promise an email where one can be sent. */
const emailHint = (emails: boolean) => `You'll use this to sign in.${emails ? ' You can confirm it later with a code we email you.' : ''}`

/** First-run setup, or (mode "signup") a new account with a workspace of its own. */
export function SetupScreen({
  emails,
  onDone,
  mode = 'setup',
  onSignIn,
  signupToken,
  carried = null,
}: {
  /** This server can send email. */
  emails: boolean
  onDone: (user: User, profile: WorkspaceProfile) => void
  mode?: 'setup' | 'signup'
  onSignIn?: () => void
  /** From the admin's sign-up link, when sign-up is invite-only. */
  signupToken?: string
  /** Answers from the free check, to go on the new checklist. */
  carried?: Carried | null
}) {
  const [profile, setProfile] = useState<WorkspaceProfile | null>(carried?.about ?? null)
  const [name, setName] = useState('')
  const [country, setCountry] = useState(() => guessCountry(navigator.languages))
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
      const details = { name: name.trim(), email: email.trim(), password, profile, country }
      onDone(await (mode === 'signup' ? signUp({ ...details, signup_token: signupToken }) : setupOwner(details)), profile)
    } catch (err) {
      setError(apiErrorMessage(err, 'We couldn’t create the account.'))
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
          <legend className="mb-1 text-sm font-medium text-ink">Who is Security Hub for?</legend>
          <p id="profile-hint" className="mb-3 text-sm text-quiet">
            This picks your checklist and wording. You can change it later on the Account page.
          </p>
          <div className="grid gap-3">
            {PROFILE_CHOICES.map((choice) => {
              const selected = profile === choice.value
              return (
                <label
                  key={choice.value}
                  className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 ${
                    selected ? 'border-accent-line bg-accent-soft' : 'border-line-strong hover:bg-raised'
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
                    className="mt-1 h-4 w-4 shrink-0 accent-accent"
                  />
                  <span>
                    <span className="block text-sm font-medium text-ink">{choice.title}</span>
                    <span className="block text-sm text-quiet">{choice.description}</span>
                  </span>
                </label>
              )
            })}
          </div>
        </fieldset>

        {carried && (
          <p role="status" className="text-sm leading-6 text-body">
            {profile === carried.about
              ? 'Your answers from the check go on your checklist once your account is there.'
              : 'Your answers from the check were about something else, so they won’t come along.'}
          </p>
        )}

        <CountryField value={country} onChange={setCountry} />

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
          hint={emailHint(emails)}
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

        <details className="text-sm leading-6 text-body">
          <summary className="cursor-pointer font-medium text-link hover:underline">What if I forget this password?</summary>
          <p className="mt-2">
            We can email you a code to choose a new one, once you've confirmed your email address. If that doesn't
            work, ask whoever runs this Security Hub for help.
          </p>
        </details>

        <p className="text-sm text-body">
          <a href={TRUST_PATH} target="_blank" rel="noreferrer" className="font-medium text-link underline-offset-2 hover:underline">What Security Hub can and can’t see<span className="sr-only"> (opens a new tab)</span></a>
        </p>

        <SubmitButton busy={busy} label="Create account" busyLabel="Creating account…" />

        {onSignIn && (
          <p className="text-sm text-quiet">
            Already have an account?{' '}
            <button type="button" onClick={onSignIn} className="font-medium text-link hover:underline">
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
  demo = false,
  onDone,
  onSignUp,
  onForgot,
}: {
  notice?: string
  /** This server shows the demo. */
  demo?: boolean
  onDone: (user: User) => void
  onSignUp?: () => void
  /** With what's in the email box so far. */
  onForgot: (email: string) => void
}) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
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
      setError(apiErrorMessage(err, 'We couldn’t sign in.'))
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
      const message = apiErrorMessage(err, 'We couldn’t sign in.')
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

          <button type="button" onClick={startAgain} className="text-sm font-medium text-link hover:underline">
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
          <p role="status" className="rounded-lg border border-accent-line bg-accent-soft p-3 text-sm text-link">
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
          <p className="text-sm text-quiet">
            New to Security Hub?{' '}
            <button type="button" onClick={onSignUp} className="font-medium text-link hover:underline">
              Create an account
            </button>
          </p>
        )}

        <button
          type="button"
          onClick={() => onForgot(email.trim())}
          className="text-sm font-medium text-link underline-offset-2 hover:underline"
        >
          Forgot your password?
        </button>

        <p className="border-t border-line pt-4 text-sm text-body">
          Just curious how you’re doing?{' '}
          <a href={CHECK_PATH} className="font-medium text-link underline-offset-2 hover:underline">Take the 2-minute check</a>
          <br />
          {demo && <>Want to look around first?{' '}<a href={DEMO_PATH} className="font-medium text-link underline-offset-2 hover:underline">See the demo</a><br /></>}
          Think you’ve been hacked?{' '}
          <a href={BAD_DAY_PATH} className="font-medium text-link underline-offset-2 hover:underline">
            Start here
          </a>
        </p>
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
  quiet = false,
  onDone,
}: {
  user: User
  submitLabel?: string
  /** Not the main thing on its page. */
  quiet?: boolean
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
      setError(apiErrorMessage(err, 'We couldn’t change the password.'))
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

      <SubmitButton busy={busy} label={submitLabel} busyLabel="Saving…" quiet={quiet} />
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
        className="mt-4 w-full rounded-lg px-5 py-2.5 text-sm font-medium text-body hover:bg-raised hover:text-ink"
      >
        Sign out instead
      </button>
    </AuthLayout>
  )
}

// -----------------------------------------
// Checking a link
// -----------------------------------------

/**
 * Checks an invite or sign-up link. `refused` says why the link doesn't work.
 * If the check itself failed, nothing is known about the link: `loading` has
 * the reason, and tries again.
 */
function useLinkCheck<T>(check: (token: string) => Promise<T>, token: string, skip: boolean, fallback: string) {
  const [found, setFound] = useState<T | null>(null)
  const [refused, setRefused] = useState('')
  const loading = useLoading(fallback)
  const { attempt, loaded, failed } = loading

  // Checking a link changes nothing; it only says what the link is for.
  useEffect(() => {
    if (skip) return
    let ignore = false

    check(token)
      .then((result) => {
        if (ignore) return
        setFound(result)
        loaded()
      })
      .catch((err) => {
        if (ignore) return
        if (wasRefused(err)) setRefused(apiErrorMessage(err, fallback))
        else failed(err)
      })

    return () => {
      ignore = true
    }
  }, [check, token, skip, fallback, attempt, loaded, failed])

  return { found, refused, loading }
}

/** While a link is checked, and when it doesn't work or couldn't be checked. */
function LinkProblem({
  link,
  refused,
  loading,
  onLeave,
}: {
  link: 'invite' | 'sign-up link'
  refused: string
  loading: ReturnType<typeof useLoading>
  onLeave: () => void
}) {
  if (!refused && !loading.error) {
    return (
      <div role="status" className="flex min-h-screen items-center justify-center bg-page text-sm text-body">
        Checking your {link}…
      </div>
    )
  }
  return (
    <AuthLayout
      title={refused ? `This ${link === 'invite' ? 'invite link' : link} doesn't work` : `We couldn't check your ${link} yet`}
      intro={refused ? <span role="alert">{refused}</span> : 'Your link may be fine. Keep this page open and try again.'}
    >
      <LoadError loading={loading} />
      {refused && (
        <button
          type="button"
          onClick={onLeave}
          className="btn btn-main w-full"
        >
          Go to sign in
        </button>
      )}
    </AuthLayout>
  )
}

// -----------------------------------------
// Accepting an invite link
// -----------------------------------------

/** Opened from an invite link: create an account in the workspace that sent it. */
export function InviteScreen({
  token,
  emails,
  signedInAs,
  onDone,
  onLeave,
  onSignOut,
}: {
  token: string
  emails: boolean
  /** Someone is already signed in on this browser. */
  signedInAs?: User
  onDone: (user: User) => void
  onLeave: () => void
  onSignOut: () => void
}) {
  const { found: preview, refused, loading } = useLinkCheck(checkInvite, token, !!signedInAs, 'We couldn’t check this invite link.')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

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
      setError(apiErrorMessage(err, 'We couldn’t accept the invite.'))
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
            This browser is signed in as <strong className="text-ink">{signedInAs.email}</strong>. An invite
            link creates a new account, so sign out first if it's meant for you.
          </>
        }
      >
        <div className="space-y-3">
          <button
            type="button"
            onClick={() => void handleSignOut()}
            className="btn btn-main w-full"
          >
            Sign out and accept the invite
          </button>
          <button
            type="button"
            onClick={onLeave}
            className="w-full rounded-lg px-5 py-2.5 text-sm font-medium text-body hover:bg-raised hover:text-ink"
          >
            Go to Security Hub instead
          </button>
        </div>
      </AuthLayout>
    )
  }

  if (!preview) return <LinkProblem link="invite" refused={refused} loading={loading} onLeave={onLeave} />

  const workspace = preview.workspace_name || 'a Security Hub workspace'
  const expires = new Date(preview.expires_at).toLocaleDateString(undefined, { dateStyle: 'medium' })

  return (
    <AuthLayout
      title={`Join ${workspace}`}
      intro={
        <>
          {preview.invited_by ?? 'An owner'} invited you to join as {A_ROLE[preview.role]}.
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
          hint={emailHint(emails)}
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

        <p className="text-sm text-quiet">
          Already have an account?{' '}
          <button type="button" onClick={onLeave} className="font-medium text-link hover:underline">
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
      setError(apiErrorMessage(err, 'We couldn’t turn off the weekly email.'))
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
          className="btn btn-main w-full"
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
          className="btn btn-main w-full"
        >
          {status === 'busy' ? 'Turning off…' : 'Stop weekly emails'}
        </button>
        <button
          type="button"
          onClick={onLeave}
          className="w-full rounded-lg px-5 py-2.5 text-sm font-medium text-body hover:bg-raised hover:text-ink"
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
  emails,
  signedInAs,
  onDone,
  onLeave,
  onSignOut,
}: {
  token: string
  emails: boolean
  signedInAs?: User
  onDone: (user: User, profile: WorkspaceProfile) => void
  onLeave: () => void
  onSignOut: () => void
}) {
  const { found, refused, loading } = useLinkCheck(checkSignupLink, token, !!signedInAs, 'We couldn’t check this sign-up link.')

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
            This browser is signed in as <strong className="text-ink">{signedInAs.email}</strong>. A sign-up link
            creates a new account, so sign out first if it's meant for you.
          </>
        }
      >
        <div className="space-y-3">
          <button
            type="button"
            onClick={() => void handleSignOut()}
            className="btn btn-main w-full"
          >
            Sign out and create an account
          </button>
          <button
            type="button"
            onClick={onLeave}
            className="w-full rounded-lg px-5 py-2.5 text-sm font-medium text-body hover:bg-raised hover:text-ink"
          >
            Go to Security Hub instead
          </button>
        </div>
      </AuthLayout>
    )
  }

  if (!found) return <LinkProblem link="sign-up link" refused={refused} loading={loading} onLeave={onLeave} />

  return <SetupScreen emails={emails} mode="signup" signupToken={token} onDone={onDone} onSignIn={onLeave} />
}
