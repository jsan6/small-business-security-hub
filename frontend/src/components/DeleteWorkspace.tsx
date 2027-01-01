import { useState, type FormEvent } from 'react'
import { AlertTriangle, Download, LogOut, Trash2 } from 'lucide-react'

import {
  apiErrorMessage,
  deleteWorkspace,
  downloadAccountData,
  downloadWorkspaceData,
  endSession,
  getAuthStatus,
  getDeletionSummary,
  leaveWorkspace,
  PRIVACY_PATH,
  type DeletionSummary,
  type User,
} from '../services/api'
import { CodeField, FormError, PasswordField, TextField } from './auth/fields'
import PasswordToDownload from './PasswordToDownload'

const card = 'rounded-xl border border-red-500/30 bg-slate-900/70 p-5 sm:p-6'
const dangerButton =
  'inline-flex items-center justify-center gap-2 rounded-lg bg-red-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-50'
const secondaryButton =
  'inline-flex items-center justify-center gap-2 rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-200 hover:bg-slate-800'

function DownloadButton({ label, twoStep, download }: {
  label: string
  twoStep: boolean
  download: (password: string, code?: string) => Promise<void>
}) {
  const [open, setOpen] = useState(false)
  const [done, setDone] = useState(false)

  return (
    <div>
      {open ? (
        <PasswordToDownload
          name="your data"
          hint="So nobody else can take your data from a computer where you’re signed in."
          button="Download"
          failed="The download didn’t work. Try again."
          twoStep={twoStep}
          download={download}
          onDone={() => { setOpen(false); setDone(true) }}
          onCancel={() => setOpen(false)}
        />
      ) : (
        <button type="button" onClick={() => { setDone(false); setOpen(true) }} className={secondaryButton}>
          <Download size={16} aria-hidden="true" />
          {label}
        </button>
      )}
      <p role="status" className="mt-2 text-sm text-emerald-200 empty:hidden">{done && 'Downloaded.'}</p>
    </div>
  )
}

/** Owners: see what will go, download it, then type the name and password to delete. */
function DeleteForm({ summary, me, twoStep }: { summary: DeletionSummary; me: string; twoStep: boolean }) {
  const [typed, setTyped] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const others = summary.members.length - 1
  const matches = typed.trim() === summary.confirm_name

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!matches) {
      setError(`Type the workspace name exactly as shown: "${summary.confirm_name}".`)
      return
    }
    if (!password) {
      setError('Enter your password.')
      return
    }
    try {
      setBusy(true)
      setError('')
      await deleteWorkspace(typed.trim(), password, twoStep ? code.trim() : undefined)
      // On a personal copy this may have been the only workspace: then there's
      // no account left to sign in with, so reload into first-time setup.
      const status = await getAuthStatus().catch(() => null)
      if (status?.setup_required) {
        window.location.reload()
        return
      }
      endSession(`"${summary.confirm_name}" and everything in it has been deleted.`)
    } catch (err) {
      setError(apiErrorMessage(err, 'The workspace could not be deleted.'))
      setBusy(false)
    }
  }

  return (
    <div className="mt-5 space-y-5">
      <div>
        <h3 className="text-sm font-semibold text-white">This deletes, for good:</h3>
        <ul className="mt-2 grid gap-x-6 gap-y-1 text-sm text-slate-300 sm:grid-cols-2">
          <li>
            {summary.members.length} {summary.members.length === 1 ? 'account' : 'accounts'}, including yours
          </li>
          {summary.counts
            .filter((item) => item.count > 0)
            .map((item) => (
              <li key={item.key}>
                {item.count.toLocaleString()} {item.label.toLowerCase()}
              </li>
            ))}
          <li>Settings, reminders, score history, invites and email settings</li>
        </ul>
      </div>

      {others > 0 && (
        <div role="note" className="rounded-lg border border-amber-400/40 bg-amber-500/10 p-4 text-sm leading-6 text-amber-50">
          <p className="flex items-center gap-2 font-semibold">
            <AlertTriangle size={16} aria-hidden="true" />
            {others === 1 ? 'Someone else uses this workspace' : `${others} other people use this workspace`}
          </p>
          <p className="mt-1">
            Their accounts are deleted too, and they’re signed out straight away. An account belongs to one workspace,
            so there’s nowhere to move it. Let them know first, so they can download their own data:
          </p>
          <ul className="mt-2 list-disc pl-5">
            {summary.members
              .filter((member) => member.email !== me)
              .map((member) => (
                <li key={member.email}>
                  {member.name} ({member.email}){member.role === 'owner' ? ', owner' : ''}
                </li>
              ))}
          </ul>
        </div>
      )}

      {summary.you_are_admin && (
        <p role="note" className="rounded-lg border border-amber-400/40 bg-amber-500/10 p-4 text-sm leading-6 text-amber-50">
          You’re this server’s admin. Your admin access goes with your account, so someone will need to run{' '}
          <code className="rounded bg-slate-950 px-1">python -m app.manage make-admin</code> for another account.
        </p>
      )}

      <p className="text-sm leading-6 text-slate-400">
        Backups made before now still contain this workspace until they’re replaced.{' '}
        <a href={PRIVACY_PATH} className="text-cyan-300 underline underline-offset-2">
          How long that takes
        </a>
        . A record that a workspace was deleted, and when, is kept, with no names, emails or device details.
      </p>

      <div>
        <DownloadButton label="Download my data (JSON)" twoStep={twoStep} download={downloadWorkspaceData} />
        <p className="mt-2 text-xs text-slate-400">
          Anyone who opens this file can read it, including check results that are stored encrypted here. Your two-step
          secret is left out.
        </p>
      </div>

      <form onSubmit={submit} noValidate className="space-y-4 border-t border-slate-800 pt-5">
        <TextField
          label={`Type the workspace name to confirm: ${summary.confirm_name}`}
          autoComplete="off"
          spellCheck={false}
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
        />
        <PasswordField
          label="Your password"
          autoComplete="current-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        {twoStep && <CodeField value={code} onChange={(event) => setCode(event.target.value)} />}
        <FormError message={error} />
        <button type="submit" disabled={busy || !matches || !password || (twoStep && !code.trim())} className={dangerButton}>
          <Trash2 size={16} aria-hidden="true" />
          {busy ? 'Deleting…' : 'Delete this workspace for good'}
        </button>
      </form>
    </div>
  )
}

function OwnerSection({ me, twoStep }: { me: string; twoStep: boolean }) {
  const [summary, setSummary] = useState<DeletionSummary | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function review() {
    try {
      setLoading(true)
      setError('')
      setSummary(await getDeletionSummary())
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to load what would be deleted.'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <section aria-labelledby="delete-workspace-heading" className={card}>
      <h2 id="delete-workspace-heading" className="flex items-center gap-2 text-lg font-semibold text-white">
        <Trash2 size={19} className="text-red-300" aria-hidden="true" />
        Delete workspace
      </h2>
      <p className="mt-1 max-w-3xl text-sm leading-6 text-slate-400">
        Deletes the workspace and everything in it, including every account. This can’t be undone.
      </p>
      <FormError message={error} />
      {summary ? (
        <DeleteForm summary={summary} me={me} twoStep={twoStep} />
      ) : (
        <button type="button" onClick={() => void review()} disabled={loading} className={`${secondaryButton} mt-4`}>
          {loading ? 'Loading…' : 'See what would be deleted'}
        </button>
      )}
    </section>
  )
}

function MemberSection({ twoStep }: { twoStep: boolean }) {
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!password) {
      setError('Enter your password.')
      return
    }
    try {
      setBusy(true)
      setError('')
      await leaveWorkspace(password, twoStep ? code.trim() : undefined)
      endSession('You’ve left the workspace, and your account has been deleted.')
    } catch (err) {
      setError(apiErrorMessage(err, 'You could not leave the workspace.'))
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="leave-workspace-heading" className={card}>
      <h2 id="leave-workspace-heading" className="flex items-center gap-2 text-lg font-semibold text-white">
        <LogOut size={19} className="text-red-300" aria-hidden="true" />
        Leave workspace
      </h2>
      <p className="mt-1 max-w-3xl text-sm leading-6 text-slate-400">
        Deletes your account, your sign-in records, your feedback and your email settings. The workspace and its
        records stay, and its audit history still shows what you did, with your name. This can’t be undone.
      </p>
      <div className="mt-4">
        <DownloadButton label="Download my data (JSON)" twoStep={twoStep} download={downloadAccountData} />
        <p className="mt-2 text-xs text-slate-400">
          Anyone who opens this file can read it. Your two-step
          secret is left out.
        </p>
      </div>
      <form onSubmit={submit} noValidate className="mt-5 max-w-md space-y-4 border-t border-slate-800 pt-5">
        <PasswordField
          label="Your password"
          autoComplete="current-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        {twoStep && <CodeField value={code} onChange={(event) => setCode(event.target.value)} />}
        <FormError message={error} />
        <button type="submit" disabled={busy || !password || (twoStep && !code.trim())} className={dangerButton}>
          <LogOut size={16} aria-hidden="true" />
          {busy ? 'Leaving…' : 'Leave and delete my account'}
        </button>
      </form>
    </section>
  )
}

/** The end of the Account page: delete the workspace (owners) or leave it (members). */
export default function DeleteWorkspace({ user }: { user: User }) {
  const twoStep = Boolean(user.two_step_enabled_at)
  return user.role === 'owner' ? <OwnerSection me={user.email} twoStep={twoStep} /> : <MemberSection twoStep={twoStep} />
}
