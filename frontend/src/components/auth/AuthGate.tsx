import { useEffect, useState, type ReactNode } from 'react'
import { RefreshCw } from 'lucide-react'

import { App, PrivacyPage, Welcome } from '../../utils/parts'
import type { DeviceStart } from '../../utils/thisDevice'
import Later, { PageProblem } from '../Later'
import {
  AUTH_EXPIRED_EVENT,
  apiErrorMessage,
  clearInviteFromLocation,
  getAuthStatus,
  inviteTokenFromLocation,
  PRIVACY_PATH,
  signupTokenFromLocation,
  unsubscribeTokenFromLocation,
  type EmailDelivery,
  type User,
} from '../../services/api'

import {
  ForcedPasswordChangeScreen,
  InviteScreen,
  LoginScreen,
  SetupScreen,
  SignupLinkScreen,
  UnsubscribeScreen,
} from './AuthScreens'
import ForgotPassword from './ForgotPassword'
import type { Carried } from '../../data/freeCheck'
import type { WorkspaceProfile } from '../../workspace'
import { useStartAtTop } from '../../utils/useStartAtTop'

type State =
  | { phase: 'loading' }
  | { phase: 'unreachable'; message: string }
  | { phase: 'setup' }
  | { phase: 'signup' }
  | { phase: 'login'; notice?: string }
  | { phase: 'forgot'; email: string }
  | { phase: 'signed-in'; user: User }

function Starting() {
  return (
    <div
      role="status"
      className="flex min-h-screen items-center justify-center bg-page text-sm text-body"
    >
      Loading Security Hub…
    </div>
  )
}

/** For what fills the window, so the wait and any problem do too. */
export function WholePage({ children }: { children: ReactNode }) {
  const problem = (
    <main className="flex min-h-screen items-center justify-center bg-page px-4">
      <PageProblem />
    </main>
  )
  return <Later waiting={<Starting />} problem={problem}>{children}</Later>
}

/** Shows first-run setup, sign-in, or the app, depending on the session. */
export default function AuthGate({ joining = false, carried = null }: {
  /** Came to create an account, from the free check. */
  joining?: boolean
  /** Their answers from it, if they said to bring them. */
  carried?: Carried | null
}) {
  const [state, setState] = useState<State>({ phase: 'loading' })
  useStartAtTop(state.phase)
  const [attempt, setAttempt] = useState(0)
  const [welcome, setWelcome] = useState(false)
  const [chose, setChose] = useState<WorkspaceProfile>()
  // From its last screen straight into checking a device.
  const [firstDevice, setFirstDevice] = useState<DeviceStart>()
  // A shared server lets anyone create their own workspace.
  const [signupOpen, setSignupOpen] = useState(false)
  const [demo, setDemo] = useState(false)
  const [resetByEmail, setResetByEmail] = useState<EmailDelivery>('unavailable')
  // Opened from an invite link (…#invite=token).
  const [inviteToken, setInviteToken] = useState(() => inviteTokenFromLocation())
  // Opened from the admin's sign-up link (…#signup=token).
  const [signupToken, setSignupToken] = useState(() => signupTokenFromLocation())
  // Opened from a weekly email's unsubscribe link (…#unsubscribe=token).
  const [unsubscribeToken, setUnsubscribeToken] = useState(() => unsubscribeTokenFromLocation())

  // An invite link pasted into a tab that's already open.
  useEffect(() => {
    function handleHashChange() {
      const token = inviteTokenFromLocation()
      if (token) setInviteToken(token)
      const signup = signupTokenFromLocation()
      if (signup) setSignupToken(signup)
      const unsubscribe = unsubscribeTokenFromLocation()
      if (unsubscribe) setUnsubscribeToken(unsubscribe)
    }

    window.addEventListener('hashchange', handleHashChange)
    return () => window.removeEventListener('hashchange', handleHashChange)
  }, [])

  // Load the session status (again after "Try again"). State is only set in
  // promise callbacks, and late responses are ignored.
  useEffect(() => {
    let ignore = false
    // Most visits are signed in already, so don't wait for the answer to start fetching the app.
    App.fetch().catch(() => {})

    getAuthStatus()
      .then((status) => {
        if (ignore) return
        setSignupOpen(status.signup_open)
        setDemo(Boolean(status.demo))
        setResetByEmail(status.reset_by_email)
        if (status.setup_required) setState({ phase: 'setup' })
        else if (status.user) setState({ phase: 'signed-in', user: status.user })
        else if (joining && status.signup_open) setState({ phase: 'signup' })
        else setState({ phase: 'login', notice: joining ? 'This Security Hub isn’t open for new accounts. Ask whoever runs it for a link.' : undefined })
      })
      .catch((err) => {
        if (ignore) return
        setState({
          phase: 'unreachable',
          message: apiErrorMessage(err, 'Security Hub couldn’t load. Try again.'),
        })
      })

    return () => {
      ignore = true
    }
  }, [attempt, joining])

  // Any API call that comes back 401 means the session ended elsewhere.
  useEffect(() => {
    function handleExpired(event: Event) {
      // A sender can explain why, e.g. after restoring a backup.
      const detail = event instanceof CustomEvent ? event.detail : undefined
      const notice =
        typeof detail === 'string' && detail ? detail : 'Your session ended. Sign in again to continue.'

      setState((current) => (current.phase === 'signed-in' ? { phase: 'login', notice } : current))
    }

    window.addEventListener(AUTH_EXPIRED_EVENT, handleExpired)
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, handleExpired)
  }, [])

  /** A new account: the welcome comes first, once. */
  function joined(user: User, profile?: WorkspaceProfile) {
    setChose(profile)
    setWelcome(true)
    signedIn(user)
  }

  function signedIn(user: User) {
    setState({ phase: 'signed-in', user })
  }

  function signedOut() {
    setWelcome(false)
    setFirstDevice(undefined)
    setState({ phase: 'login', notice: 'You have signed out.' })
  }

  function leaveInvite() {
    clearInviteFromLocation()
    setInviteToken(null)
  }

  const emails = resetByEmail === 'sent'

  // Public: shows the same to everyone, signed in or not.
  if (window.location.pathname === PRIVACY_PATH) return <WholePage><PrivacyPage /></WholePage>

  // Needs no session, so it shows whatever the sign-in state is.
  if (unsubscribeToken) {
    return (
      <UnsubscribeScreen
        token={unsubscribeToken}
        onLeave={() => {
          clearInviteFromLocation() // clears any #… token from the address
          setUnsubscribeToken(null)
        }}
      />
    )
  }

  if (signupToken && state.phase !== 'loading' && state.phase !== 'unreachable') {
    function leaveSignup() {
      clearInviteFromLocation() // clears any #… token from the address
      setSignupToken(null)
    }

    return (
      <SignupLinkScreen
        token={signupToken}
        emails={emails}
        signedInAs={state.phase === 'signed-in' ? state.user : undefined}
        onDone={(user, profile) => {
          leaveSignup()
          joined(user, profile)
        }}
        onLeave={() => {
          leaveSignup()
          setState((current) => (current.phase === 'signed-in' ? current : { phase: 'login' }))
        }}
        onSignOut={() => setState({ phase: 'login' })}
      />
    )
  }

  if (inviteToken && state.phase !== 'loading' && state.phase !== 'unreachable') {
    return (
      <InviteScreen
        token={inviteToken}
        emails={emails}
        signedInAs={state.phase === 'signed-in' ? state.user : undefined}
        onDone={(user) => {
          leaveInvite()
          joined(user)
        }}
        onLeave={leaveInvite}
        onSignOut={() => setState({ phase: 'login' })}
      />
    )
  }

  switch (state.phase) {
    case 'loading':
      return <Starting />

    case 'unreachable':
      return (
        <main className="flex min-h-screen items-center justify-center bg-page px-4 text-ink">
          <div className="max-w-md text-center">
            <h1 className="text-xl font-semibold text-ink">Can't reach Security Hub</h1>
            <p role="alert" className="mt-3 text-sm leading-6 text-body">
              {state.message}
            </p>
            <button
              type="button"
              onClick={() => {
                setState({ phase: 'loading' })
                setAttempt((count) => count + 1)
              }}
              className="btn btn-main mt-6"
            >
              <RefreshCw size={16} aria-hidden="true" />
              Try again
            </button>
          </div>
        </main>
      )

    case 'setup':
      return <SetupScreen emails={emails} carried={carried} onDone={joined} />

    case 'signup':
      return <SetupScreen emails={emails} mode="signup" carried={carried} onDone={joined} onSignIn={() => setState({ phase: 'login' })} />

    case 'login':
      return (
        <LoginScreen
          notice={state.notice}
          onDone={signedIn}
          demo={demo}
          onSignUp={signupOpen ? () => setState({ phase: 'signup' }) : undefined}
          onForgot={(email) => setState({ phase: 'forgot', email })}
        />
      )

    case 'forgot':
      return (
        <ForgotPassword
          delivery={resetByEmail}
          startWith={state.email}
          onDone={() => setState({
            phase: 'login',
            notice: 'Your password is changed. Sign in with the new one. If you use two-step sign-in, you’ll need your code as usual.',
          })}
          onCancel={() => setState({ phase: 'login' })}
        />
      )

    case 'signed-in':
      if (state.user.must_change_password) {
        return (
          <ForcedPasswordChangeScreen
            user={state.user}
            onDone={signedIn}
            onSignOut={signedOut}
          />
        )
      }

      if (welcome) {
        return (
          <WholePage><Welcome user={state.user} chose={chose} carried={carried} onDone={(start) => {
            setFirstDevice(start)
            setWelcome(false)
          }} /></WholePage>
        )
      }

      return <WholePage><App user={state.user} firstDevice={firstDevice} onUserChange={signedIn} onSignedOut={signedOut} /></WholePage>
  }
}
