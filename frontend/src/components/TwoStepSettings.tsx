import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Download, Printer, ShieldCheck } from 'lucide-react'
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
import CopyButton from './CopyButton'
import LoadError from './LoadError'
import { useLoading } from '../utils/useLoading'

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
  const loading = useLoading('Unable to load two-step sign-in.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let current = true
    getTwoStep()
      .then((value) => {
        if (!current) return
        setStatus(value)
        loaded()
      })
      .catch((err) => {
        if (!current) return
        // Forget the last answer too: On or Off may have changed since.
        setStatus(null)
        failed(err)
      })
    return () => {
      current = false
    }
  }, [user.two_step_enabled_at, attempt, loaded, failed])

  function reset(next: Stage = { name: 'idle' }) {
    setStage(next)
    setPassword('')
    setCode('')
    setError('')
    setSaved(false)
  }

  /** After switching it on or off: ask again, rather than show what it was before. */
  async function refresh() {
    setStatus(null)
    loading.reload()
    try {
      const { user: updated } = await getAuthStatus()
      if (updated) onUserChange(updated)
    } catch {
      // The change itself worked. This section shows its own error if it can't load.
    }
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
      await refresh()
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
    await refresh()
  }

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

        {stage.name === 'idle' && <LoadError loading={loading} showsOlderData={false} />}
        {stage.name === 'idle' && !status && !loading.error && (
          <p role="status" className="text-sm text-slate-400">Loading…</p>
        )}

        {/* Only what the server said: never a guess about whether it's on. */}
        {stage.name === 'idle' && status && (
          status.enabled ? (
            <>
              <p className="text-sm text-slate-200">
                <span className="font-semibold text-emerald-300">On</span>
                {status.enabled_at && <> since {new Date(status.enabled_at).toLocaleDateString()}</>}.{' '}
                {status.recovery_codes_left} of 10 recovery codes left
                {status.recovery_codes_left <= 3 && ': make new ones soon'}.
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
          ) : status.setup_pending ? (
            <>
              <p className="text-sm text-slate-200">
                <span className="font-semibold text-amber-300">Setup in progress:</span> finish turning on two-step
                sign-in. You’ll see the same key as before, so the entry already in your authenticator app still works.
              </p>
              <button type="button" className={primary} onClick={() => reset({ name: 'password' })}>
                Continue
              </button>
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
                Add Security Hub to your authenticator app.
                <div className="mt-3 flex flex-col gap-4">
                  {/* On a phone you can't scan your own screen, so the link and key come first there. */}
                  <div className="order-1 space-y-3 sm:order-2">
                    <p>
                      <a
                        href={stage.setup.setup_link}
                        className="inline-flex items-center rounded-lg border border-cyan-400/50 px-4 py-3 font-medium text-cyan-200 underline-offset-2 hover:bg-cyan-500/10"
                      >
                        On this phone? Open in authenticator app
                      </a>
                    </p>
                    <p className="text-slate-400">Or type or paste this key into the app (tap it to select it all):</p>
                    <SelectableText
                      text={stage.setup.key}
                      label="Setup key"
                      className="block w-full max-w-sm select-all rounded-lg bg-slate-950 px-4 py-3 text-left font-mono text-base tracking-wider text-white"
                    />
                    <CopyButton text={stage.setup.key.replace(/ /g, '')} label="Copy key" className={secondary} iconSize={16} />
                    <p className="text-slate-400">
                      Came back and the page reloaded? Choose Continue and enter your password. You’ll get the same
                      key for 15 minutes.
                    </p>
                  </div>
                  <div className="order-2 sm:order-1">
                    <p className="text-slate-400">On a computer: scan this QR code with the app on your phone.</p>
                    <img
                      src={stage.setup.qr_image}
                      alt="QR code for setting up two-step sign-in in an authenticator app"
                      className="mt-3 h-48 w-48 rounded-lg bg-white p-1"
                    />
                  </div>
                </div>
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
  const made = new Date().toLocaleDateString()
  const text = `Security Hub recovery codes for ${email} (${made})\nEach code works once.\n\n${codes.join('\n')}\n`

  function download() {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }))
    const link = document.createElement('a')
    link.href = url
    link.download = 'security-hub-recovery-codes.txt'
    document.body.appendChild(link)
    link.click()
    link.remove()
    // Safari needs the file a moment longer before it's released.
    window.setTimeout(() => URL.revokeObjectURL(url), 30_000)
  }

  // Printed on this page, not a new window (iPhone Safari can block those).
  // While printing, index.css hides the whole app and shows only the sheet
  // below: the codes, the account's email and the date. Never the key or QR.
  function print() {
    const root = document.documentElement
    const done = () => root.classList.remove('printing-recovery-codes')
    root.classList.add('printing-recovery-codes')
    window.addEventListener('afterprint', done, { once: true })
    window.print()
    window.setTimeout(done, 60_000)
  }

  return (
    <div className="space-y-4">
      <div role="alert" className="rounded-lg border border-amber-400/40 bg-amber-500/10 p-3 text-sm text-amber-50">
        Save these recovery codes now, for example in your password manager. They’re shown only once. Each one signs
        you in once if you lose your phone.
      </div>
      <p className="text-sm text-slate-400">Tap the list to select all the codes.</p>
      <SelectableText
        text={codes.join('\n')}
        label="Recovery codes"
        className="grid w-full grid-cols-1 gap-2 rounded-lg bg-slate-950 p-4 text-left font-mono text-lg tracking-wider text-white select-all sm:grid-cols-2"
      >
        {codes.map((code) => (
          <span key={code} className="block">{code}</span>
        ))}
      </SelectableText>
      <div className="flex flex-wrap items-start gap-3">
        <CopyButton text={codes.join('\n')} label="Copy all" className={secondary} iconSize={16} />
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
          className="mt-1 h-5 w-5"
        />
        I’ve saved these codes somewhere safe.
      </label>
      <button type="button" className={primary} disabled={!saved} onClick={onDone}>
        Done
      </button>
      {createPortal(
        <div className="print-codes-sheet" aria-hidden="true">
          <h1>Security Hub recovery codes</h1>
          <p>{email}</p>
          <p>Made {made}. Each code works once.</p>
          <ol>
            {codes.map((code) => (
              <li key={code}>{code}</li>
            ))}
          </ol>
        </div>,
        document.body,
      )}
    </div>
  )
}

/**
 * Text that a tap selects completely, so it's easy to copy by hand on a phone.
 * A big target, and readable by screen readers as one piece of text.
 */
function SelectableText({
  text,
  label,
  className,
  children,
}: {
  text: string
  label: string
  className: string
  children?: ReactNode
}) {
  function selectAll(element: HTMLElement) {
    const range = document.createRange()
    range.selectNodeContents(element)
    const selection = document.getSelection()
    selection?.removeAllRanges()
    selection?.addRange(range)
  }

  return (
    <div
      role="textbox"
      aria-readonly="true"
      aria-label={label}
      tabIndex={0}
      onClick={(event) => selectAll(event.currentTarget)}
      onFocus={(event) => selectAll(event.currentTarget)}
      className={className}
    >
      {children ?? text}
    </div>
  )
}
