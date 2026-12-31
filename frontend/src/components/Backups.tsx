import { useEffect, useId, useState, type FormEvent } from 'react'
import { AlertTriangle, CheckCircle2, DatabaseBackup, Download, RotateCcw } from 'lucide-react'
import axios from 'axios'

import {
  allowRestore,
  apiErrorMessage,
  createBackup,
  downloadBackup,
  endSession,
  getBackups,
  restoreBackup,
  type BackupKind,
  type BackupStatus,
} from '../services/api'
import { CodeField, FormError, PasswordField } from './auth/fields'
import LoadError from './LoadError'

const KIND_LABELS: Record<BackupKind, string> = {
  auto: 'Automatic',
  manual: 'Made by hand',
  'pre-upgrade': 'Before an update',
  'pre-restore': 'Before a restore',
}

/** After this long without a backup, the Overview page shows a warning. */
const STALE_AFTER_DAYS = 2

const SHOWN_AT_FIRST = 5

function formatDateTime(value: string) {
  return new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function formatSize(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function daysSince(value: string) {
  return (Date.now() - new Date(value).getTime()) / (24 * 60 * 60 * 1000)
}

function useBackupStatus(reload: number) {
  const [result, setResult] = useState<{
    reload: number
    status: BackupStatus | null
    error: string
    unavailable?: boolean
  } | null>(null)

  useEffect(() => {
    let ignore = false
    getBackups()
      .then((status) => {
        if (!ignore) setResult({ reload, status, error: '' })
      })
      .catch((err) => {
        if (ignore) return
        // On a shared server, backups are run by whoever runs it, not in the app.
        const unavailable = axios.isAxiosError(err) && err.response?.status === 404
        setResult({ reload, status: null, error: apiErrorMessage(err, 'Unable to load backups.'), unavailable })
      })
    return () => {
      ignore = true
    }
  }, [reload])

  return {
    loading: result?.reload !== reload,
    status: result?.status ?? null,
    error: result?.error ?? '',
    unavailable: result?.unavailable ?? false,
  }
}

// -----------------------------------------
// On a shared server (no in-app backups)
// -----------------------------------------

/** Shown instead of Backups on a shared server, which doesn't offer them (GET /backups is 404 there). */
export function HostedBackupsNote() {
  return (
    <section aria-labelledby="backups-heading" className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
      <h2 id="backups-heading" tabIndex={-1} className="scroll-mt-24 flex items-center gap-2 text-lg font-semibold text-white">
        <DatabaseBackup size={19} aria-hidden="true" />
        Backups
      </h2>
      <p className="mt-1 max-w-2xl text-sm text-slate-400">
        This Security Hub is run for you, and whoever runs it backs up everything on it. To keep a copy of your
        own, use <strong className="font-medium text-slate-200">Download my data</strong> at the bottom of this page.
      </p>
    </section>
  )
}

// -----------------------------------------
// Overview reminder (owners)
// -----------------------------------------

export function BackupReminder({ onOpenBackups }: { onOpenBackups: () => void }) {
  const { status } = useBackupStatus(0)

  if (!status?.supported) return null

  const last = status.last_backup_at
  const stale = !last || daysSince(last) > STALE_AFTER_DAYS

  if (!stale && last) {
    return (
      <p className="flex items-center gap-2 text-sm text-slate-400">
        <CheckCircle2 size={16} className="text-emerald-400" aria-hidden="true" />
        Last backup: {formatDateTime(last)}
        {status.automatic ? ' · automatic backups are on' : ''}
      </p>
    )
  }

  return (
    <div className="flex flex-col gap-3 rounded-xl border border-amber-400/40 bg-amber-500/10 p-4 text-sm text-amber-50 sm:flex-row sm:items-center sm:justify-between">
      <p className="flex items-start gap-2">
        <AlertTriangle size={18} className="mt-0.5 shrink-0 text-amber-300" aria-hidden="true" />
        <span>
          {last
            ? `Your last backup was ${Math.floor(daysSince(last))} days ago.`
            : 'You have no backups yet.'}{' '}
          If this computer fails, your records could be lost. Make a backup and keep a copy somewhere else.
        </span>
      </p>
      <button
        type="button"
        onClick={onOpenBackups}
        className="shrink-0 rounded-lg border border-amber-300/50 px-4 py-2 font-medium text-amber-50 hover:bg-amber-500/10"
      >
        Go to backups
      </button>
    </div>
  )
}

// -----------------------------------------
// The password again, before downloading
// -----------------------------------------

function DownloadForm({ name, twoStep, onDone, onCancel }: {
  name: string
  twoStep: boolean
  onDone: () => void
  onCancel: () => void
}) {
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      setBusy(true)
      setError('')
      await downloadBackup(name, password, twoStep ? code.trim() : undefined)
      onDone()
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to download this backup.'))
      setCode('')
      setBusy(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate aria-label={`Download ${name}`} className="mt-4 max-w-md space-y-4">
      <PasswordField
        label="Your password"
        hint="A backup holds everything in Security Hub, so your password is needed to download one."
        autoComplete="current-password"
        autoFocus
        value={password}
        onChange={(event) => setPassword(event.target.value)}
      />
      {twoStep && <CodeField value={code} onChange={(event) => setCode(event.target.value)} />}
      <FormError message={error} />
      <div className="flex flex-wrap gap-3">
        <button
          type="submit"
          disabled={busy || !password || (twoStep && !code.trim())}
          className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
        >
          <Download size={16} aria-hidden="true" />
          {busy ? 'Downloading…' : 'Download this backup'}
        </button>
        <button
          type="button"
          onClick={onCancel}
          disabled={busy}
          className="rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-200 hover:bg-slate-800"
        >
          Cancel
        </button>
      </div>
    </form>
  )
}

// -----------------------------------------
// Restore form
// -----------------------------------------

function RestoreForm({ twoStep }: { twoStep: boolean }) {
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  /** After the right password: good for one restore, so choosing the wrong file doesn't mean typing it again. */
  const [permission, setPermission] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [confirmed, setConfirmed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const fileHintId = useId()

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (!file) {
      setError('Choose a backup file first.')
      return
    }
    if (!confirmed) {
      setError('Tick the box to confirm that all current data will be replaced.')
      return
    }
    if (!permission && !password) {
      setError('Enter your password.')
      return
    }
    if (!permission && twoStep && !code.trim()) {
      setError('Enter your two-step code.')
      return
    }

    try {
      setBusy(true)
      setError('')
      let allowed = permission
      if (!allowed) {
        allowed = await allowRestore(password, twoStep ? code.trim() : undefined)
        setPermission(allowed)
        setPassword('')
      }
      const result = await restoreBackup(file, allowed)
      endSession(
        `All data was restored from ${file.name}, and everyone was signed out. ` +
          `Sign in with an account from that backup. The data it replaced was saved as ${result.previous_data_backup}.`,
      )
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to restore this backup.'))
      // Used, or older than 10 minutes: the password is asked for again.
      if (axios.isAxiosError(err) && err.response?.status === 409) setPermission('')
      setCode('')
      setBusy(false)
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      noValidate
      aria-labelledby="restore-heading"
      className="space-y-4 rounded-lg border border-slate-700 bg-slate-950/40 p-4"
    >
      <h3 id="restore-heading" className="flex items-center gap-2 font-semibold text-white">
        <RotateCcw size={16} aria-hidden="true" />
        Restore from a backup
      </h3>
      <p className="text-sm text-slate-400">
        This replaces <strong className="font-semibold text-slate-200">all</strong> current data
        with the backup and signs everyone out. Your current data is backed up first, so this can
        be undone by restoring that backup.
      </p>

      <FormError message={error} />

      <div>
        <label htmlFor="restore-file" className="mb-2 block text-sm font-medium text-slate-200">
          Backup file
        </label>
        <input
          id="restore-file"
          type="file"
          accept=".db,.sqlite,.sqlite3,application/vnd.sqlite3,application/x-sqlite3"
          aria-describedby={fileHintId}
          disabled={busy}
          onChange={(event) => {
            setFile(event.target.files?.[0] ?? null)
            setConfirmed(false)
            setError('')
          }}
          className="block w-full text-sm text-slate-300 file:mr-4 file:rounded-lg file:border file:border-slate-600 file:bg-slate-900 file:px-4 file:py-2 file:text-sm file:font-medium file:text-slate-100 hover:file:bg-slate-800"
        />
        <p id={fileHintId} className="mt-2 text-sm text-slate-400">
          A file downloaded from this page, such as security-hub-manual-20261218-093000.db.
          Backups from older versions are updated automatically. If it was made before encryption, your
          restored data will be encrypted. The backup file itself won’t be.
        </p>
      </div>

      {file && (
        <label className="flex items-start gap-3 text-sm text-slate-200">
          <input
            type="checkbox"
            checked={confirmed}
            disabled={busy}
            onChange={(event) => setConfirmed(event.target.checked)}
            className="mt-0.5 h-4 w-4 shrink-0 accent-red-500"
          />
          <span>I understand that all current data will be replaced with {file.name}.</span>
        </label>
      )}

      {file && !permission && (
        <div className="max-w-md space-y-4">
          <PasswordField
            label="Your password"
            autoComplete="current-password"
            disabled={busy}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          {twoStep && <CodeField disabled={busy} value={code} onChange={(event) => setCode(event.target.value)} />}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="submit"
          disabled={busy}
          className="inline-flex items-center gap-2 rounded-lg bg-red-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-red-800 disabled:opacity-60"
        >
          <RotateCcw size={15} aria-hidden="true" />
          {busy ? 'Restoring…' : 'Replace all data with this backup'}
        </button>
        {busy && (
          <p role="status" className="text-sm text-slate-300">
            Restoring. Keep this page open.
          </p>
        )}
      </div>
    </form>
  )
}

// -----------------------------------------
// Backups section (Account page, owners)
// -----------------------------------------

export default function Backups({ twoStep }: { twoStep: boolean }) {
  const [reload, setReload] = useState(0)
  const { loading, status, error: loadError, unavailable } = useBackupStatus(reload)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [showAll, setShowAll] = useState(false)
  /** The backup whose password form is open. */
  const [downloading, setDownloading] = useState('')

  async function backUpNow() {
    try {
      setBusy(true)
      setError('')
      setMessage('')
      const made = await createBackup()
      setReload((value) => value + 1)
      setDownloading(made.name)
      setMessage(`Backup made: ${made.name}. Enter your password below to download it, and keep a copy somewhere other than this computer.`)
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to make a backup.'))
    } finally {
      setBusy(false)
    }
  }

  const backups = status?.backups ?? []
  const shown = showAll ? backups : backups.slice(0, SHOWN_AT_FIRST)

  if (unavailable) return null

  return (
    <section aria-labelledby="backups-heading" className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-2xl">
          <h2 id="backups-heading" tabIndex={-1} className="scroll-mt-24 flex items-center gap-2 text-lg font-semibold text-white">
            <DatabaseBackup size={19} aria-hidden="true" />
            Backups
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            A backup is a complete copy of everything in Security Hub. Keep one somewhere other than
            this computer, such as a USB drive or cloud storage. Backups include account details and
            password hashes, so store them as carefully as the data itself.
          </p>
        </div>

        {status?.supported && (
          <button
            type="button"
            onClick={() => void backUpNow()}
            disabled={busy}
            className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
          >
            <Download size={16} aria-hidden="true" />
            {busy ? 'Backing up…' : 'Back up now and download'}
          </button>
        )}
      </div>

      <div className="mt-5 space-y-5">
        <FormError message={error} />
        <LoadError
          loading={{ ready: status !== null, busy: loading, error: loadError, reload: () => setReload((value) => value + 1) }}
        />

        <div role="status">
          {message && (
            <p className="rounded-lg border border-emerald-400/30 bg-emerald-500/10 p-3 text-sm text-emerald-100">
              {message}
            </p>
          )}
        </div>

        {loading && !status && !loadError && <p className="text-sm text-slate-400">Loading backups…</p>}

        {status && (
          <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[auto_1fr]">
            <dt className="text-slate-400">Encryption</dt>
            <dd className="text-white">
              {status.encryption_fingerprint ? 'On' : 'Off'}
              <span className="mt-0.5 block text-xs text-slate-400">
                {status.encryption_fingerprint
                  ? `Two-step sign-in secrets and check results are stored encrypted. Key fingerprint: ${status.encryption_fingerprint}. This is not your key. It’s safe to share.`
                  : 'This shouldn’t happen. Stop Security Hub and start it again: it says what to do.'}
              </span>
            </dd>
          </dl>
        )}

        {status && !status.supported && (
          <p className="text-sm text-slate-300">
            Built-in backups work with the standard SQLite database file. This installation uses a
            database server, so use that server's own backup tools.
          </p>
        )}

        {status?.supported && (
          <>
            <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[auto_1fr]">
              <dt className="text-slate-400">Automatic backups</dt>
              <dd className="text-white">
                {status.automatic
                  ? `On: one a day, keeping the last ${status.keep_automatic}`
                  : 'Off. They run when Security Hub is started with start.py or python -m app.serve.'}
              </dd>
              <dt className="text-slate-400">Last backup</dt>
              <dd className="text-white">
                {status.last_backup_at ? formatDateTime(status.last_backup_at) : 'None yet'}
              </dd>
              <dt className="text-slate-400">Saved on the server in</dt>
              <dd className="break-all font-mono text-xs leading-5 text-slate-200">{status.directory}</dd>
            </dl>

            {backups.length > 0 && (
              <div>
                <h3 className="sr-only">Saved backups</h3>
                <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800">
                  {shown.map((item) => (
                    <li key={item.name} className="p-4">
                      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium text-white">{formatDateTime(item.created_at)}</p>
                        <p className="mt-0.5 text-xs text-slate-400">
                          {KIND_LABELS[item.kind]} · {formatSize(item.size_bytes)} ·{' '}
                          <span className="break-all">{item.name}</span>
                        </p>
                        {item.before_encryption && (
                          <p className="mt-1 text-xs font-medium text-amber-200">Made before encryption</p>
                        )}
                      </div>
                      <button
                        type="button"
                        aria-expanded={downloading === item.name}
                        onClick={() => {
                          setError('')
                          setMessage('')
                          setDownloading(item.name)
                        }}
                        aria-label={`Download backup from ${formatDateTime(item.created_at)} (${KIND_LABELS[item.kind]})`}
                        className="inline-flex items-center gap-1.5 self-start rounded-lg border border-slate-600 px-3 py-2 text-sm text-slate-200 hover:bg-slate-800 sm:self-auto"
                      >
                        <Download size={14} aria-hidden="true" />
                        Download
                      </button>
                      </div>
                      {downloading === item.name && (
                        <DownloadForm
                          name={item.name}
                          twoStep={twoStep}
                          onCancel={() => setDownloading('')}
                          onDone={() => {
                            setDownloading('')
                            setMessage(`Downloaded ${item.name}. Keep a copy somewhere other than this computer.`)
                          }}
                        />
                      )}
                    </li>
                  ))}
                </ul>
                {backups.length > SHOWN_AT_FIRST && (
                  <button
                    type="button"
                    aria-expanded={showAll}
                    onClick={() => setShowAll((value) => !value)}
                    className="mt-3 text-sm font-medium text-cyan-300 underline-offset-2 hover:underline"
                  >
                    {showAll ? 'Show fewer backups' : `Show all ${backups.length} backups`}
                  </button>
                )}
              </div>
            )}

            <RestoreForm twoStep={twoStep} />
          </>
        )}
      </div>
    </section>
  )
}
