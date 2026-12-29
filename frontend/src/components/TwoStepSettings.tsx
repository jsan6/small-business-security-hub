import { useEffect, useState, type FormEvent } from 'react'
import { Copy, Download, Printer, ShieldCheck } from 'lucide-react'
import {
  apiErrorMessage,
  disableTwoStep,
  enableTwoStep,
  getAuthStatus,
  getTwoStep,
  newRecoveryCodes,
  startTwoStep,
  type TwoStepSetup,
  type TwoStepStatus,
  type User,
} from '../services/api'
import { CodeField, FormError, PasswordField } from './auth/fields'

const primary =
  'rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60'
const secondary =
  'inline-flex items-center gap-2 rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-60'

type Stage =
  | { name: 'idle' }
  | { name: 'password' }                       // turning on: confirm the password
  | { name: 'scan'; setup: TwoStepSetup }      // scan the QR code, type a code
  | { name: 'codes'; codes: string[]; fresh: boolean } // recovery codes, shown once
  | { name: 'turn-off' }
  | { name: 'new-codes' }

/**
 * Two-step sign-in on the Account page (backend/app/two_step_api.py).
 *
 * Turning on: password, then scan the QR code (or open the link on this
 * phone, or type the key), then a working code switches it on and shows the
 * recovery codes once. The QR code, key and codes live only in this
 * component's state: never stored, and gone when you leave the page.
 */
export default function TwoStepSettings({ user, onUserChange }: { user: User; onUserChange: (user: User) => void }) {
  const [status, setStatus] = useState<TwoStepStatus | null>(null)
  const [stage, setStage] = useState<Stage>({ name: 'idle' })
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState(false)
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let current = true
    getTwoStep()
      .then((value) => {
        if (current) setStatus(value)
      })
      .catch((err) => {
        if (current) setError(apiErrorMessage(err, 'Unable to load two-step sign-in.'))
      })
    return () => {
      current = false
    }
  }, [user.two_step_enabled_at])

  function reset(next: Stage = { name: 'idle' }) {
    setStage(next)
    setPassword('')
    setCode('')
    setError('')
    setSaved(false)
  }

  async function refreshUser() {
    const { user: updated } = await getAuthStatus()
    if (updated) onUserChange(updated)
  }

  async function run(action: () => Promise<void>, fallback: string) {
    try {
      setBusy(true)
      setError('')
      setNotice('')
      await action()
    } catch (err) {
      setCode('')
      setError(apiErrorMessage(err, fallback))
    } finally {
      setBusy(false)
    }
  }

  function submitPassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void run(async () => {
      const setup = await startTwoStep(password)
      setPassword('')
      setStage({ name: 'scan', setup })
    }, 'Unable to start two-step sign-in.')
  }

  function submitFirstCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void run(async () => {
      const codes = await enableTwoStep(code.trim())
      setCode('')
      setStage({ name: 'codes', codes, fresh: true })
    }, 'Unable to turn on two-step sign-in.')
  }

  function submitTurnOff(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void run(async () => {
      await disableTwoStep(password, code.trim())
      reset()
      setNotice('Two-step sign-in is off. You can turn it on again at any time.')
      await refreshUser()
    }, 'Unable to turn off two-step sign-in.')
  }

  function submitNewCodes(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void run(async () => {
      const codes = await newRecoveryCodes(password, code.trim())
      setPassword('')
      setCode('')
      setStage({ name: 'codes', codes, fresh: false })
    }, 'Unable to make new recovery codes.')
  }

  async function finishCodes() {
    const fresh = stage.name === 'codes' && stage.fresh
    reset()
    setNotice(
      fresh
        ? 'Two-step sign-in is on. Other devices were signed out; sign in there again with a code.'
        : 'New recovery codes saved. The old ones no longer work.',
    )
    await refreshUser()
    setStatus(await getTwoStep())
  }

  const on = status?.enabled ?? Boolean(user.two_step_enabled_at)

  return (
    <section aria-labelledby="two-step-heading" className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
      <h2 id="two-step-heading" tabIndex={-1} className="scroll-mt-24 flex items-center gap-2 text-lg font-semibold text-white">
        <ShieldCheck size={20} className="text-cyan-400" aria-hidden="true" />
        Two-step sign-in
      </h2>
      <p className="mt-1 text-sm text-slate-400">
        A code from an app on your phone as well as your password, so someone who learns your password still can’t sign in.
      </p>

      <div className="mt-5 space-y-4">
        {notice && (
          <p role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-500/10 p-3 text-sm text-emerald-100">
            {notice}
          </p>
        )}
        <FormError message={error} />

        {stage.name === 'idle' && (
          on ? (
            <>
              <p className="text-sm text-slate-200">
                <span className="font-semibold text-emerald-300">On</span>
                {status?.enabled_at && <> since {new Date(status.enabled_at).toLocaleDateString()}</>}.{' '}
                {status && (
                  <>
                    {status.recovery_codes_left} of 10 recovery codes left
                    {status.recovery_codes_left <= 3 && ': make new ones soon'}.
                  </>
                )}
              </p>
              <div className="flex flex-wrap gap-3">
                <button type="button" className={secondary} onClick={() => reset({ name: 'new-codes' })}>
                  Get new recovery codes
                </button>
                <button type="button" className={secondary} onClick={() => reset({ name: 'turn-off' })}>
                  Turn off
                </button>
              </div>
            </>
          ) : (
            <>
              <p className="text-sm text-slate-200">
                <span className="font-semibold text-amber-300">Off.</span> You’ll need an authenticator app, such as
                Apple Passwords, Google Authenticator, Microsoft Authenticator, 1Password or Authy.
              </p>
              <button type="button" className={primary} onClick={() => reset({ name: 'password' })}>
                Turn on
              </button>
            </>
          )
        )}

        {stage.name === 'password' && (
          <form onSubmit={submitPassword} className="space-y-4" noValidate>
            <input type="email" name="username" autoComplete="username" value={user.email} readOnly hidden />
            <PasswordField
              label="Your password"
              required
              autoFocus
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
            <div className="flex flex-wrap gap-3">
              <button type="submit" className={primary} disabled={busy || !password}>
                {busy ? 'Checking…' : 'Continue'}
              </button>
              <button type="button" className={secondary} onClick={() => reset()}>Cancel</button>
            </div>
          </form>
        )}

        {stage.name === 'scan' && (
          <form onSubmit={submitFirstCode} className="space-y-4" noValidate>
            <ol className="list-decimal space-y-3 pl-5 text-sm text-slate-200">
              <li>
                Scan this QR code with your authenticator app.
                <img
                  src={stage.setup.qr_image}
                  alt="QR code for setting up two-step sign-in in an authenticator app"
                  className="mt-3 h-48 w-48 rounded-lg bg-white p-1"
                />
                <p className="mt-3 text-slate-400">
                  On this phone?{' '}
                  <a href={stage.setup.setup_link} className="font-medium text-cyan-300 underline">
                    Open it in your authenticator app
                  </a>
                  . Or type this key into the app:
                </p>
                <p className="mt-2 flex flex-wrap items-center gap-3">
                  <code className="select-all rounded bg-slate-950 px-2 py-1 font-mono text-sm tracking-wider text-white">
                    {stage.setup.key}
                  </code>
                  <button
                    type="button"
                    className={secondary}
                    onClick={() => void navigator.clipboard?.writeText(stage.setup.key.replace(/ /g, ''))}
                  >
                    <Copy size={16} aria-hidden="true" /> Copy key
                  </button>
                </p>
              </li>
              <li>Type the 6-digit code the app shows for Security Hub.</li>
            </ol>
            <CodeField
              label="Code from the app"
              hint="It changes every 30 seconds. Two-step sign-in turns on only once a code works."
              required
              inputMode="numeric"
              value={code}
              onChange={(event) => setCode(event.target.value)}
            />
            <div className="flex flex-wrap gap-3">
              <button type="submit" className={primary} disabled={busy || !code.trim()}>
                {busy ? 'Checking…' : 'Turn on'}
              </button>
              <button type="button" className={secondary} onClick={() => reset()}>Cancel</button>
            </div>
          </form>
        )}

        {stage.name === 'codes' && (
          <RecoveryCodeList
            codes={stage.codes}
            email={user.email}
            saved={saved}
            onSavedChange={setSaved}
            onDone={() => void finishCodes()}
          />
        )}

        {(stage.name === 'turn-off' || stage.name === 'new-codes') && (
          <form onSubmit={stage.name === 'turn-off' ? submitTurnOff : submitNewCodes} className="space-y-4" noValidate>
            <p className="text-sm text-slate-300">
              {stage.name === 'turn-off'
                ? 'To turn it off, enter your password and a code.'
                : 'New codes replace your old ones, which stop working. Enter your password and a code.'}
            </p>
            <input type="email" name="username" autoComplete="username" value={user.email} readOnly hidden />
            <PasswordField
              label="Your password"
              required
              autoFocus
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
            <CodeField required value={code} onChange={(event) => setCode(event.target.value)} />
            <div className="flex flex-wrap gap-3">
              <button type="submit" className={primary} disabled={busy || !password || !code.trim()}>
                {busy ? 'Checking…' : stage.name === 'turn-off' ? 'Turn off two-step sign-in' : 'Make new codes'}
              </button>
              <button type="button" className={secondary} onClick={() => reset()}>Cancel</button>
            </div>
          </form>
        )}
      </div>
    </section>
  )
}

function RecoveryCodeList({
  codes,
  email,
  saved,
  onSavedChange,
  onDone,
}: {
  codes: string[]
  email: string
  saved: boolean
  onSavedChange: (saved: boolean) => void
  onDone: () => void
}) {
  const [copied, setCopied] = useState(false)
  const text = `Security Hub recovery codes for ${email}\nEach code works once.\n\n${codes.join('\n')}\n`

  function download() {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }))
    const link = document.createElement('a')
    link.href = url
    link.download = 'security-hub-recovery-codes.txt'
    link.click()
    URL.revokeObjectURL(url)
  }

  function print() {
    const page = window.open('', '_blank', 'width=480,height=640')
    if (!page) return
    page.document.title = 'Security Hub recovery codes'
    const pre = page.document.createElement('pre')
    pre.style.font = '16px/1.6 ui-monospace, monospace'
    pre.textContent = text
    page.document.body.appendChild(pre)
    page.print()
  }

  return (
    <div className="space-y-4">
      <div role="alert" className="rounded-lg border border-amber-400/40 bg-amber-500/10 p-3 text-sm text-amber-50">
        Save these recovery codes now, for example in your password manager. They’re shown only once. Each one signs
        you in once if you lose your phone.
      </div>
      <ul aria-label="Recovery codes" className="grid grid-cols-1 gap-2 rounded-lg bg-slate-950 p-4 font-mono text-base tracking-wider text-white sm:grid-cols-2">
        {codes.map((code) => (
          <li key={code} className="select-all">{code}</li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          className={secondary}
          onClick={() => {
            void navigator.clipboard?.writeText(codes.join('\n')).then(() => setCopied(true))
          }}
        >
          <Copy size={16} aria-hidden="true" /> {copied ? 'Copied' : 'Copy all'}
        </button>
        <button type="button" className={secondary} onClick={download}>
          <Download size={16} aria-hidden="true" /> Download
        </button>
        <button type="button" className={secondary} onClick={print}>
          <Printer size={16} aria-hidden="true" /> Print
        </button>
      </div>
      <label className="flex items-start gap-3 text-sm text-slate-200">
        <input
          type="checkbox"
          checked={saved}
          onChange={(event) => onSavedChange(event.target.checked)}
          className="mt-1 h-4 w-4"
        />
        I’ve saved these codes somewhere safe.
      </label>
      <button type="button" className={primary} disabled={!saved} onClick={onDone}>
        Done
      </button>
    </div>
  )
}
