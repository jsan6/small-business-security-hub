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
import PasswordToDownload from './PasswordToDownload'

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
        setResult({ reload, status: null, error: apiErrorMessage(err, 'We couldn’t load backups.'), unavailable })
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
    <section aria-labelledby="backups-heading" className="card p-5 sm:p-6">
      <h2 id="backups-heading" tabIndex={-1} className="scroll-mt-24 flex items-center gap-2 text-lg font-semibold text-ink">
        <DatabaseBackup size={19} aria-hidden="true" />
        Backups
      </h2>
      <p className="mt-1 max-w-2xl text-sm text-quiet">
        This Security Hub is run for you, and whoever runs it backs up everything on it. To keep a copy of your
        own, use <strong className="font-medium text-ink">Download my data</strong> at the bottom of this page.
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
      <p className="flex items-center gap-2 text-sm text-quiet">
        <CheckCircle2 size={16} className="text-good" aria-hidden="true" />
        Last backup: {formatDateTime(last)}
        {status.automatic ? ' · automatic backups are on' : ''}
      </p>
    )
  }

  return (
    <div className="flex flex-col gap-3 rounded-xl border border-warn-line bg-warn-soft p-4 text-sm text-ink sm:flex-row sm:items-center sm:justify-between">
      <p className="flex items-start gap-2">
        <AlertTriangle size={18} className="mt-0.5 shrink-0 text-warn" aria-hidden="true" />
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
        className="btn btn-quiet shrink-0"
      >
        Go to backups
      </button>
    </div>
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
      setError(apiErrorMessage(err, 'We couldn’t restore this backup.'))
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
      className="space-y-4 rounded-lg border border-line bg-sunken p-4"
    >
      <h3 id="restore-heading" className="flex items-center gap-2 font-semibold text-ink">
        <RotateCcw size={16} aria-hidden="true" />
        Restore from a backup
      </h3>
      <p className="text-sm text-quiet">
        This replaces <strong className="font-semibold text-ink">all</strong> current data
        with the backup and signs everyone out. Your current data is backed up first, so this can
        be undone by restoring that backup.
      </p>

      <FormError message={error} />

      <div>
        <label htmlFor="restore-file" className="mb-2 block text-sm font-medium text-ink">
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
          className="block w-full text-sm text-body file:mr-4 file:rounded-lg file:border file:border-line-strong file:bg-card file:px-4 file:py-2 file:text-sm file:font-medium file:text-ink hover:file:bg-raised"
        />
        <p id={fileHintId} className="mt-2 text-sm text-quiet">
          A file downloaded from this page, such as security-hub-manual-20261218-093000.db.
          Backups from older versions are updated automatically. If it was made before encryption, your
          restored data will be encrypted. The backup file itself won’t be.
        </p>
      </div>

      {file && (
        <label className="flex items-start gap-3 text-sm text-ink">
          <input
            type="checkbox"
            checked={confirmed}
            disabled={busy}
            onChange={(event) => setConfirmed(event.target.checked)}
            className="mt-0.5 h-4 w-4 shrink-0 accent-accent"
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
          className="btn btn-bad"
        >
          <RotateCcw size={15} aria-hidden="true" />
          {busy ? 'Restoring…' : 'Replace all data with this backup'}
        </button>
        {busy && (
          <p role="status" className="text-sm text-body">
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
      setError(apiErrorMessage(err, 'We couldn’t make a backup.'))
    } finally {
      setBusy(false)
    }
  }

  const backups = status?.backups ?? []
  const shown = showAll ? backups : backups.slice(0, SHOWN_AT_FIRST)

  if (unavailable) return null

  return (
    <section aria-labelledby="backups-heading" className="card p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-2xl">
          <h2 id="backups-heading" tabIndex={-1} className="scroll-mt-24 flex items-center gap-2 text-lg font-semibold text-ink">
            <DatabaseBackup size={19} aria-hidden="true" />
            Backups
          </h2>
          <p className="mt-1 text-sm text-quiet">
            A backup is a complete copy of everything in Security Hub. Keep one somewhere other than
            this computer, such as a USB drive or cloud storage. Backups include everyone’s
            details and their scrambled passwords, so keep them as safe as the data itself.
          </p>
        </div>

        {status?.supported && (
          <button
            type="button"
            onClick={() => void backUpNow()}
            disabled={busy}
            className="btn btn-quiet"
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
            <p className="rounded-lg border border-good-line bg-good-soft p-3 text-sm text-ink">
              {message}
            </p>
          )}
        </div>

        {loading && !status && !loadError && <p className="text-sm text-quiet">Loading backups…</p>}

        {status && (
          <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[auto_1fr]">
            <dt className="text-quiet">Encryption</dt>
            <dd className="text-ink">
              {status.encryption_fingerprint ? 'On' : 'Off'}
              <span className="mt-0.5 block text-xs text-quiet">
                {status.encryption_fingerprint
                  ? `Two-step sign-in secrets and check results are stored encrypted. Key fingerprint: ${status.encryption_fingerprint}. This is not your key. It’s safe to share.`
                  : 'This shouldn’t happen. Stop Security Hub and start it again: it says what to do.'}
              </span>
            </dd>
          </dl>
        )}

        {status && !status.supported && (
          <p className="text-sm text-body">
            Built-in backups work with the standard SQLite database file. This installation uses a
            database server, so use that server's own backup tools.
          </p>
        )}

        {status?.supported && (
          <>
            <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[auto_1fr]">
              <dt className="text-quiet">Automatic backups</dt>
              <dd className="text-ink">
                {status.automatic
                  ? `On: one a day, keeping the last ${status.keep_automatic}`
                  : 'Off. They run when Security Hub is started with start.py or python -m app.serve.'}
              </dd>
              <dt className="text-quiet">Last backup</dt>
              <dd className="text-ink">
                {status.last_backup_at ? formatDateTime(status.last_backup_at) : 'None yet'}
              </dd>
              <dt className="text-quiet">Saved on the server in</dt>
              <dd className="break-all font-mono text-xs leading-5 text-ink">{status.directory}</dd>
            </dl>

            {backups.length > 0 && (
              <div>
                <h3 className="sr-only">Saved backups</h3>
                <ul className="divide-y divide-line rounded-lg border border-line">
                  {shown.map((item) => (
                    <li key={item.name} className="p-4">
                      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium text-ink">{formatDateTime(item.created_at)}</p>
                        <p className="mt-0.5 text-xs text-quiet">
                          {KIND_LABELS[item.kind]} · {formatSize(item.size_bytes)} ·{' '}
                          <span className="break-all">{item.name}</span>
                        </p>
                        {item.before_encryption && (
                          <p className="mt-1 text-xs font-medium text-warn">Made before encryption</p>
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
                        className="btn btn-quiet btn-small self-start sm:self-auto"
                      >
                        <Download size={14} aria-hidden="true" />
                        Download
                      </button>
                      </div>
                      {downloading === item.name && (
                        <PasswordToDownload
                          name={item.name}
                          hint="A backup holds everything in Security Hub, so your password is needed to download one."
                          button="Download this backup"
                          failed="We couldn’t download this backup."
                          twoStep={twoStep}
                          download={(password, code) => downloadBackup(item.name, password, code)}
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
                    className="mt-3 text-sm font-medium text-link underline-offset-2 hover:underline"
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
