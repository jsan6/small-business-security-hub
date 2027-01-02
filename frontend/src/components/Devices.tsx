import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import {
  CheckCircle2,
  ChevronDown,
  HelpCircle,
  Laptop,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
  XCircle,
} from 'lucide-react'

import {
  apiErrorMessage,
  createPairingCode,
  getInstallCommand,
  getUpdateCommand,
  createAsset,
  getDevices,
  removeDevice,
  renameDevice,
  type Device,
  type DeviceCheckStatus,
  type DeviceReport,
  type InstallCommand,
  type PairingCode,
  type User,
} from '../services/api'
import CopyButton from './CopyButton'
import PageHeader from './PageHeader'
import DeviceApps from './DeviceApps'
import { FormError } from './auth/fields'
import Find from './network/Find'
import { BackToOneLine, PassingDevice } from './PassingDevice'
import Phones from './Phones'
import { ago } from '../utils/dates'
import LoadError from './LoadError'
import { EmptyState, LoadingState } from './States'
import { useWorkspace } from '../workspace'
import { useLoading } from '../utils/useLoading'
import { hasWords } from '../utils/find'
import type { DeviceStart } from '../utils/thisDevice'

const card = 'card p-5'
const POLL_WHILE_PAIRING_MS = 4000
// Matches the server's reminder (reminders.DEVICE_QUIET_DAYS): a daily schedule, plus a long weekend.
const STALE_AFTER_DAYS = 3

const STATUS: Record<DeviceCheckStatus, { label: string; Icon: typeof CheckCircle2; className: string }> = {
  pass: { label: 'Passed', Icon: CheckCircle2, className: 'text-good' },
  fail: { label: 'Needs fixing', Icon: XCircle, className: 'text-bad' },
  unknown: { label: "Couldn't check", Icon: HelpCircle, className: 'text-quiet' },
}

function plural(count: number, word: string) {
  return `${count} ${word}${count === 1 ? '' : 's'}`
}

/** From this many computers, the phones below them are far down the page. */
const MANY = 5

function daysSince(iso: string) {
  return (Date.now() - new Date(iso).getTime()) / 86_400_000
}

function isLocal(hostname: string) {
  return hostname === 'localhost' || hostname === '127.0.0.1' || hostname === '[::1]'
}

// -----------------------------------------
// Pairing
// -----------------------------------------


// How to run the checker on each kind of computer (agent/check.py on a Mac,
// agent/windows/check.ps1 on Windows).
type Platform = 'macos' | 'windows'

const CHECKERS: Record<Platform, { label: string; open: string; hint: string; once: string; folderRun: string; installedRun: string }> = {
  macos: {
    label: 'Mac',
    open: 'On the Mac, open Terminal (in Applications, then Utilities).',
    hint: 'No administrator password needed. The checker is saved in your Library folder, so it keeps working on its own.',
    // A new Mac has only a stand-in for Python: the first use opens Apple's installer, and the command stops.
    once: 'Does your Mac offer to install “command line developer tools”? That’s from Apple, and the checker needs it. Choose Install, wait until it’s done, then paste the command again.',
    folderRun: 'python3 agent/check.py',
    installedRun: 'python3 "$HOME/Library/Application Support/SecurityHub/checker/check.py"',
  },
  windows: {
    label: 'Windows PC',
    open: 'On the PC, open PowerShell (search the Start menu for PowerShell).',
    hint: 'No administrator rights needed. The checker is saved in your AppData folder, so it keeps working on its own.',
    once: '',
    folderRun: 'powershell -NoProfile -ExecutionPolicy Bypass -File agent\\windows\\check.ps1',
    installedRun: 'powershell -NoProfile -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\\SecurityHub\\checker\\check.ps1"',
  },
}

// For a computer that already has the Security Hub folder (the checker is in agent/).
function folderCommandFor(platform: Platform, code: string, server: string) {
  const run = CHECKERS[platform].folderRun
  return platform === 'windows' ? `${run} -Pair ${code} -Server ${server}` : `${run} --pair ${code} --server ${server}`
}

// Where the install command puts the checker.
function scheduleCommandFor(platform: string) {
  return platform === 'windows' ? `${CHECKERS.windows.installedRun} -Schedule` : `${CHECKERS.macos.installedRun} --schedule`
}

function CommandBox({ command }: { command: string }) {
  return (
    <div className="mt-2 flex flex-col gap-2 rounded-lg border border-line bg-sunken p-3 sm:flex-row sm:items-center sm:justify-between">
      <code className="break-all font-mono text-xs text-link">{command}</code>
      <CopyButton text={command} label="Copy command" />
    </div>
  )
}

/** The result, right where they were waiting for it. The card below has the rest. */
function WhatItFound({ report }: { report: DeviceReport }) {
  if (report.unreadable) return null
  const failing = report.checks.filter((check) => check.status === 'fail')
  return (
    <div className="mt-4 text-sm">
      <p className="font-medium text-ink">
        {report.passed} of {plural(report.checks.length, 'check')} passed{failing.length > 0 && `, ${failing.length} to fix`}
        {report.unknown > 0 && `, ${report.unknown} couldn’t be checked`}.
      </p>
      {failing.length > 0 && (
        <p className="mt-2 text-ink">
          <strong className="font-semibold">Start here: {failing[0].title}.</strong> {failing[0].fix ?? failing[0].evidence}
          {failing.length > 1 && ' The rest is below.'}
        </p>
      )}
    </div>
  )
}

export function PairingPanel({
  pairing,
  paired,
  onClose,
}: {
  pairing: PairingCode
  paired: Device | null
  onClose: () => void
}) {
  const server = window.location.origin
  const insecure = window.location.protocol === 'http:' && !isLocal(window.location.hostname)
  const [platform, setPlatform] = useState<Platform>(() =>
    /Windows/i.test(navigator.userAgent) ? 'windows' : 'macos',
  )
  const [daily, setDaily] = useState(true)
  // The answer for one choice of platform and schedule; stale answers aren't shown.
  const [answer, setAnswer] = useState<{ key: string; install?: InstallCommand; error?: string } | null>(null)
  const choice = `${platform}:${daily}`
  const install = answer?.key === choice ? answer.install ?? null : null
  const installError = answer?.key === choice ? answer.error ?? '' : ''
  const checker = CHECKERS[platform]
  const folderCommand = folderCommandFor(platform, pairing.code, server)
  const expires = new Date(pairing.expires_at).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
  const headingRef = useRef<HTMLHeadingElement>(null)
  const dailyId = useId()

  useLayoutEffect(() => {
    headingRef.current?.focus()
  }, [])

  useEffect(() => {
    let current = true
    const key = `${platform}:${daily}`
    getInstallCommand(platform, pairing.code, server, daily)
      .then((made) => current && setAnswer({ key, install: made }))
      .catch((err) => current && setAnswer({ key, error: apiErrorMessage(err, 'Unable to make the install command.') }))
    return () => {
      current = false
    }
  }, [platform, pairing.code, server, daily])

  return (
    <section aria-labelledby="pair-heading" className={`${card} border-accent-line`}>
      <h2 id="pair-heading" ref={headingRef} tabIndex={-1} className="font-semibold text-ink focus:outline-none">
        Add a device
      </h2>

      {paired ? (
        <>
        <div role="status" className="mt-3 flex items-start gap-2 text-sm text-good">
          <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-good" aria-hidden="true" />
          <p>
            <strong className="font-semibold">{paired.name}</strong> is paired and has sent its first report.
            {daily
              ? ' If you used the command above, it also set it to send a report every day at 12:30.'
              : ' To have it send results every day, run this on it: '}
            {!daily && (
              <code className="break-all rounded bg-card px-1.5 py-0.5">{scheduleCommandFor(paired.platform)}</code>
            )}
          </p>
        </div>
        {paired.latest_report && <WhatItFound report={paired.latest_report} />}
        </>
      ) : (
        <>
          <p className="mt-1 text-sm text-quiet">
            The checker runs on the device and only reads its settings{platform === 'macos' && ' and the versions of a few well-known apps'}. It never changes anything.
          </p>

          <div role="group" aria-label="Kind of device" className="mt-3 inline-flex rounded-lg border border-line p-0.5">
            {(Object.keys(CHECKERS) as Platform[]).map((option) => (
              <button
                key={option}
                type="button"
                aria-pressed={platform === option}
                onClick={() => setPlatform(option)}
                className={`rounded-md px-3 py-1.5 text-xs font-medium ${
                  platform === option ? 'bg-accent text-on-accent' : 'text-body hover:text-ink'
                }`}
              >
                {CHECKERS[option].label}
              </button>
            ))}
          </div>

          {insecure && (
            <p role="alert" className="mt-3 rounded-lg border border-warn-line bg-warn-soft p-3 text-sm text-ink">
              This page is open over http://, so the checker will refuse to send its token here. Open Security Hub
              over https:// (see the README) before pairing a device from another computer.
            </p>
          )}

          <div className="mt-4 rounded-lg border border-line bg-card p-3 text-xs leading-5 text-body">
            <p className="font-medium text-ink">Pasting a command is also what scammers ask for. Before you do:</p>
            <ul className="mt-1 list-disc space-y-1 pl-5">
              <li>You opened this page yourself. Nobody called, wrote or sent you here.</li>
              <li>The command only mentions this address: <span className="font-mono">{window.location.origin}</span></li>
              <li>It never asks for your password. The checker reads settings and never changes them.</li>
            </ul>
          </div>

          <ol className="mt-4 space-y-4 text-sm text-ink">
            <li>
              <p className="font-medium text-ink">1. {checker.open}</p>
              <p className="mt-1 text-xs text-quiet">{checker.hint}</p>
            </li>
            <li>
              <p className="font-medium text-ink">2. Paste this command and press {platform === 'windows' ? 'Enter' : 'Return'}:</p>
              <label htmlFor={dailyId} className="mt-2 flex items-center gap-2 text-xs text-body">
                <input
                  id={dailyId}
                  type="checkbox"
                  checked={daily}
                  onChange={(event) => setDaily(event.target.checked)}
                  className="h-4 w-4 accent-accent"
                />
                Also send a report every day (at 12:30)
              </label>
              {install ? (
                <>
                  <CommandBox command={install.command} />
                  <p className="mt-2 text-xs text-quiet">
                    It downloads checker {install.version} from this Security Hub, makes sure the download is complete
                    and is exactly the one shown here (fingerprint{' '}
                    <span className="font-mono">{install.sha256.slice(0, 12)}…</span>), then pairs and sends a first
                    report.
                  </p>
                </>
              ) : installError ? (
                <FormError message={installError} />
              ) : (
                <p className="mt-2 text-xs text-quiet" aria-live="polite">Preparing the command…</p>
              )}
              {/* On its own, so nobody has to pick it out of the long command. */}
              <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-line px-4 py-3">
                <p className="min-w-0 flex-1 basis-48 text-xs text-quiet">
                  Pairing code:{' '}
                  <strong className="block select-all font-mono text-lg tracking-widest text-ink">{pairing.code}</strong>
                  Already in the command above. Use it alone only if a program on your own computer asks for it, and don’t give it to anyone. It works once, until {expires}.
                </p>
                <CopyButton text={pairing.code} label="Copy only the code" />
              </div>
              <details className="mt-3 text-xs text-quiet" open={!!installError}>
                <summary className="cursor-pointer hover:text-ink">This computer already has the Security Hub folder?</summary>
                <p className="mt-2">Open {platform === 'windows' ? 'PowerShell' : 'Terminal'} in that folder and run:</p>
                <CommandBox command={folderCommand} />
              </details>
            </li>
            <li>
              <p className="font-medium text-ink">3. Keep this page open.</p>
              {checker.once && <p className="mt-1 text-xs text-quiet">{checker.once}</p>}
              <p className="mt-1 text-xs text-quiet" aria-live="polite">
                Waiting for the device… It appears here once it pairs.
              </p>
            </li>
          </ol>
        </>
      )}

      <button
        type="button"
        onClick={onClose}
        className="btn btn-quiet mt-4"
      >
        {paired ? 'Done' : 'Cancel'}
      </button>
    </section>
  )
}

// -----------------------------------------
// Updating a device's checker
// -----------------------------------------

// Shown when the device's last report came from an older checker than this
// Security Hub offers. The command keeps the device's pairing: it downloads,
// checks and unpacks the new checker, then sends a fresh report. The checker
// never updates itself; a person chooses to run this.
function CheckerUpdate({ device, canManage }: { device: Device; canManage: boolean }) {
  const [open, setOpen] = useState(false)
  const [daily, setDaily] = useState(true)
  const [answer, setAnswer] = useState<{ key: string; command?: InstallCommand; error?: string } | null>(null)
  const dailyId = useId()
  const panelId = useId()
  const choice = String(daily)
  const command = answer?.key === choice ? answer.command ?? null : null
  const error = answer?.key === choice ? answer.error ?? '' : ''

  useEffect(() => {
    if (!open || !device.checker_update || !canManage) return
    let current = true
    const key = String(daily)
    getUpdateCommand(device.id, window.location.origin, daily)
      .then((made) => current && setAnswer({ key, command: made }))
      .catch((err) => current && setAnswer({ key, error: apiErrorMessage(err, 'Unable to make the update command.') }))
    return () => {
      current = false
    }
  }, [open, daily, device.id, device.checker_update, canManage])

  if (!device.checker_update) return null
  const have = device.latest_report?.checker_version ?? 'an older version'
  const terminal = device.platform === 'windows' ? 'PowerShell' : 'Terminal'

  return (
    <div className="mt-4 rounded-lg border border-accent-line bg-accent-soft p-3 text-sm">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <p className="flex items-start gap-2 text-link">
          <RefreshCw size={16} className="mt-0.5 shrink-0 text-link" aria-hidden="true" />
          <span>
            A newer checker is available: this device has {have}, and {device.checker_update} is ready. Newer checkers
            know about newer system versions, so results stay accurate.
          </span>
        </p>
        {canManage && (
          <button
            type="button"
            aria-expanded={open}
            aria-controls={panelId}
            onClick={() => setOpen((shown) => !shown)}
            className="btn btn-quiet btn-small shrink-0"
          >
            Update the checker
          </button>
        )}
      </div>
      {!canManage && <p className="mt-1 text-xs text-quiet">An owner can update it from this page.</p>}
      {canManage && open && (
        <div id={panelId} className="mt-3 border-t border-accent-line pt-3">
          <p className="text-ink">
            On {device.name}, open {terminal}, paste this and press {device.platform === 'windows' ? 'Enter' : 'Return'}.
          </p>
          <p className="mt-1 text-xs text-quiet">
            It keeps the device's pairing (nothing is paired again), checks the download's fingerprint, replaces the
            checker's files and sends a fresh report. Reload this page to see it.
          </p>
          <label htmlFor={dailyId} className="mt-2 flex items-center gap-2 text-xs text-body">
            <input
              id={dailyId}
              type="checkbox"
              checked={daily}
              onChange={(event) => setDaily(event.target.checked)}
              className="h-4 w-4 accent-accent"
            />
            Also set the daily report to use the updated checker (at 12:30)
          </label>
          {command ? (
            <CommandBox command={command.command} />
          ) : error ? (
            <FormError message={error} />
          ) : (
            <p className="mt-2 text-xs text-quiet" aria-live="polite">Preparing the command…</p>
          )}
        </div>
      )}
    </div>
  )
}

// -----------------------------------------
// One device
// -----------------------------------------

/** Laptop or desktop when the model says so. A guess for the rest would be wrong half the time. */
function typeOf(model: string) {
  if (/book/i.test(model)) return 'Laptop'
  return /imac|mac (mini|studio|pro)/i.test(model) ? 'Desktop' : 'Other'
}

/** Nothing to do here: a recent report that can be read, where every check passed. "Couldn't check" isn't a pass. */
function allPasses(device: Device) {
  const report = device.latest_report
  return Boolean(report && !report.unreadable && report.passed > 0 && report.failed === 0 && report.unknown === 0
    && device.last_report_at && daysSince(device.last_report_at) <= STALE_AFTER_DAYS
    && !device.checker_update && !device.apps?.apps.some((app) => app.may))
}

function DeviceCard({
  device,
  canManage,
  unlisted,
  onListed,
  onChanged,
}: {
  device: Device
  canManage: boolean
  /** It isn't in the inventory, by name. */
  unlisted: boolean
  onListed: () => void
  onChanged: (message: string) => void
}) {
  const report = device.latest_report
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState(device.name)
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  // Null: as one line, when everything passes, until someone opens it.
  const [open, setOpen] = useState<boolean | null>(null)
  const nameId = useId()
  const stale = device.last_report_at && daysSince(device.last_report_at) > STALE_AFTER_DAYS

  async function save(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await renameDevice(device.id, name.trim())
      setEditing(false)
      onChanged(`Renamed to ${name.trim()}.`)
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to rename this device.'))
    } finally {
      setBusy(false)
    }
  }

  async function remove() {
    setBusy(true)
    setError('')
    try {
      await removeDevice(device.id)
      onChanged(`Removed ${device.name}.`)
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to remove this device.'))
      setBusy(false)
    }
  }

  async function list() {
    setBusy(true)
    setError('')
    try {
      await createAsset({
        name: device.name, asset_type: typeOf(device.model), model: device.model, operating_system: device.os_name,
        os_version: device.os_version, criticality: 'medium', status: 'active',
      })
      onListed()
      onChanged(`Added ${device.name} to the inventory.`)
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to add this device to the inventory.'))
    } finally {
      setBusy(false)
    }
  }

  const passes = allPasses(device)
  if (passes && !open) {
    return (
      <PassingDevice
        icon={<Laptop size={20} className="shrink-0 text-quiet" aria-hidden="true" />}
        name={device.name}
        what={report!.passed === 1 ? 'The only check passed' : `All ${report!.passed} checks passed`}
        when={`Last report ${ago(device.last_report_at!)}`}
        closed={open === false}
        onOpen={() => setOpen(true)}
      />
    )
  }

  const failing = report?.checks.filter((check) => check.status === 'fail') ?? []

  return (
    <li className={card}>
      {passes && <BackToOneLine name={device.name} onClose={() => setOpen(false)} />}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex min-w-0 gap-3">
          <Laptop size={22} className="mt-0.5 shrink-0 text-quiet" aria-hidden="true" />
          <div className="min-w-0">
            {editing ? (
              <form onSubmit={save} className="flex flex-wrap items-center gap-2">
                <label htmlFor={nameId} className="sr-only">Device name</label>
                <input
                  id={nameId}
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  maxLength={120}
                  required
                  autoFocus
                  className="field px-3 py-1.5 text-sm text-ink"
                />
                <button type="submit" disabled={busy || !name.trim()} className="btn btn-main btn-small">
                  Save
                </button>
                <button type="button" onClick={() => { setEditing(false); setName(device.name) }} className="text-sm text-body hover:underline">
                  Cancel
                </button>
              </form>
            ) : (
              <h3 className="break-words font-semibold text-ink">{device.name}</h3>
            )}
            <p className="mt-0.5 text-sm text-quiet">
              {device.model} · {device.os_name} {device.os_version}
            </p>
            <p className={`mt-0.5 text-xs ${stale ? 'font-medium text-warn' : 'text-quiet'}`}>
              {!device.last_report_at
                ? 'No report yet'
                : stale
                  ? `No report for a while (the last was ${ago(device.last_report_at)})`
                  : `Last report ${ago(device.last_report_at)}`}
            </p>
            {unlisted && !editing && (
              <button
                type="button"
                onClick={() => void list()}
                disabled={busy}
                aria-label={`Add ${device.name} to the inventory`}
                className="btn btn-quiet btn-small mt-2"
              >
                <Plus size={13} aria-hidden="true" /> Add to the inventory
              </button>
            )}
            {stale && (
              <p className="mt-1 text-xs text-body">
                It may be switched off, or not scheduled. To send a report every day, run{' '}
                <code className="break-all rounded bg-card px-1 py-0.5">{scheduleCommandFor(device.platform)}</code> on it.
              </p>
            )}
          </div>
        </div>

        {canManage && !editing && !confirming && (
          <div className="flex shrink-0 gap-2">
            <button
              type="button"
              onClick={() => setEditing(true)}
              aria-label={`Rename ${device.name}`}
              className="btn btn-quiet btn-small"
            >
              <Pencil size={13} aria-hidden="true" /> Rename
            </button>
            <button
              type="button"
              onClick={() => setConfirming(true)}
              aria-label={`Remove ${device.name}`}
              className="btn btn-quiet btn-small"
            >
              <Trash2 size={13} aria-hidden="true" /> Remove
            </button>
          </div>
        )}
      </div>

      {confirming && (
        <div role="alertdialog" aria-labelledby={`remove-${device.id}`} className="mt-4 rounded-lg border border-bad-line bg-bad-soft p-3 text-sm text-ink">
          <p id={`remove-${device.id}`}>
            Remove {device.name}? Its reports are deleted and it can't send more until it's paired again.
          </p>
          <div className="mt-3 flex gap-2">
            <button type="button" onClick={remove} disabled={busy} autoFocus className="btn btn-bad btn-small">
              Remove
            </button>
            <button type="button" onClick={() => setConfirming(false)} className="rounded-lg border border-line-strong px-3 py-1.5 text-sm text-ink">
              Cancel
            </button>
          </div>
        </div>
      )}

      <CheckerUpdate device={device} canManage={canManage} />

      <FormError message={error} />

      {report && (
        <>
          <ul className="mt-4 flex flex-wrap gap-2 text-xs" aria-label="Latest results">
            {(['fail', 'unknown', 'pass'] as const).map((status) => {
              const count = status === 'pass' ? report.passed : status === 'fail' ? report.failed : report.unknown
              const { label, Icon, className } = STATUS[status]
              if (status === 'unknown' && count === 0) return null
              return (
                <li key={status} className="inline-flex items-center gap-1.5 rounded-full border border-line px-2.5 py-1 text-ink">
                  <Icon size={14} className={className} aria-hidden="true" />
                  {count} {status === 'fail' && count !== 1 ? 'need fixing' : label.toLowerCase()}
                </li>
              )
            })}
          </ul>

          {report.unreadable && (
            <p className="mt-4 text-sm text-warn">
              The details of this report can’t be read. Run the checker on this device again to replace them.
            </p>
          )}

          {failing.length > 0 && (
            <div className="mt-4">
              <h4 className="text-sm font-medium text-ink">To fix</h4>
              <ul className="mt-2 space-y-2">
                {failing.map((check) => (
                  <li key={check.id} className="rounded-lg border border-bad-line bg-bad-soft p-3 text-sm">
                    <p className="flex items-center gap-2 font-medium text-ink">
                      <XCircle size={15} className="shrink-0 text-bad" aria-hidden="true" />
                      {check.title}
                    </p>
                    <p className="mt-1 text-xs text-quiet">{check.evidence}</p>
                    {check.fix && <p className="mt-1.5 text-ink">{check.fix}</p>}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {device.apps && <DeviceApps list={device.apps} device={device.name} />}

          <details className="group mt-4 text-sm" hidden={report.unreadable}>
            <summary className="inline-flex cursor-pointer items-center gap-1 font-medium text-link hover:underline">
              <ChevronDown size={15} className="transition group-open:rotate-180" aria-hidden="true" />
              All {report.checks.length} checks
            </summary>
            <ul className="mt-3 divide-y divide-line rounded-lg border border-line">
              {report.checks.map((check) => {
                const { label, Icon, className } = STATUS[check.status]
                return (
                  <li key={check.id} className="flex gap-3 p-3">
                    <Icon size={16} className={`mt-0.5 shrink-0 ${className}`} aria-hidden="true" />
                    <div className="min-w-0">
                      <p className="text-ink">
                        <span className="sr-only">{label}: </span>
                        {check.title}
                      </p>
                      <p className="break-words text-xs text-quiet">{check.evidence}</p>
                      {check.status === 'unknown' && check.fix && (
                        <p className="mt-1 text-xs text-body">{check.fix}</p>
                      )}
                    </div>
                  </li>
                )
              })}
            </ul>
            <p className="mt-2 text-xs text-quiet">
              Checked {new Date(report.collected_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })} by
              checker {report.checker_version}.
            </p>
          </details>
        </>
      )}
    </li>
  )
}

// -----------------------------------------
// Page
// -----------------------------------------

export default function Devices({ user, start = null, listed, onListed }: {
  user: Pick<User, 'id' | 'role' | 'name'>
  /** What someone pressed to get here: that starts by itself. */
  start?: DeviceStart | null
  /** The names in the inventory. Null hides "Add to the inventory": not loaded yet, or a household, whose list shows these anyway. */
  listed: string[] | null
  onListed: () => void
}) {
  const { say } = useWorkspace()
  const names = listed && new Set(listed.map((name) => name.trim().toLowerCase()))
  const canManage = user.role === 'owner'
  const [devices, setDevices] = useState<Device[] | null>(null)
  const [error, setError] = useState('')
  const loading = useLoading('Unable to load devices.')
  const { attempt, loaded, failed } = loading
  const [message, setMessage] = useState('')
  const [pairing, setPairing] = useState<PairingCode | null>(null)
  const [paired, setPaired] = useState<Device | null>(null)
  const [creating, setCreating] = useState(false)
  const [typed, setTyped] = useState('')
  const knownIds = useRef<Set<number> | null>(null)
  const addButtonRef = useRef<HTMLButtonElement>(null)

  const load = useCallback(async () => {
    try {
      const list = await getDevices()
      setDevices(list)
      loaded()
      return list
    } catch (err) {
      failed(err)
      return null
    }
  }, [loaded, failed])

  useEffect(() => {
    let ignore = false
    getDevices()
      .then((list) => {
        if (ignore) return
        setDevices(list)
        loaded()
      })
      .catch((err) => {
        if (!ignore) failed(err)
      })
    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed])

  // While a code is waiting, look for the new device every few seconds.
  useEffect(() => {
    if (!pairing || paired) return
    const timer = window.setInterval(() => {
      void load().then((list) => {
        const fresh = list?.find((device) => !knownIds.current?.has(device.id))
        if (fresh) setPaired(fresh)
      })
    }, POLL_WHILE_PAIRING_MS)
    return () => window.clearInterval(timer)
  }, [pairing, paired, load])

  async function startPairing() {
    setCreating(true)
    setError('')
    setMessage('')
    try {
      knownIds.current = new Set(devices?.map((device) => device.id))
      setPaired(null)
      setTyped('')  // the new one may not be among the found ones
      setPairing(await createPairingCode())
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to create a pairing code.'))
    } finally {
      setCreating(false)
    }
  }

  // They pressed "Check this Mac" to get here, so that's started for them. Once, and only when it's known what's here already.
  const toStart = useRef(start === 'computer' && canManage)
  useEffect(() => {
    if (!toStart.current || devices === null) return
    toStart.current = false
    void startPairing()
  })

  function closePairing() {
    setPairing(null)
    setPaired(null)
    addButtonRef.current?.focus()
  }

  async function changed(text: string) {
    setMessage(text)
    setError('')
    await load()
  }

  const found = (devices ?? []).filter((device) => hasWords(typed, device.name, device.model, device.os_name, device.os_version))

  return (
    <div className="space-y-5">
      <PageHeader title={say('Devices', 'Device checks')} actions={canManage && devices !== null && !pairing && (
          <button
            ref={addButtonRef}
            type="button"
            onClick={startPairing}
            disabled={creating}
            className="btn btn-main shrink-0"
          >
            <Plus size={17} aria-hidden="true" /> Add a device
          </button>
        )}>
        <p>A small checker on each computer looks at its security settings and tells you here what to fix. It only looks: it never changes anything.</p>
        <details className="mt-1 text-sm leading-6 text-body">
            <summary className="cursor-pointer text-link">What it reads, and what it doesn’t</summary>
            <ul className="mt-1 list-disc space-y-1 pl-5">
              <li>It reads settings such as disk encryption, firewall, antivirus, updates and screen lock. On a Mac also the versions of a few well-known apps, such as Chrome and Word.</li>
              <li>It doesn’t look at files, browsing, messages or location.</li>
              <li>If you turn on network scanning, the Network page can ask it to look for devices, and to check one you choose. Nothing else can be asked of it.</li>
            </ul>
          </details>
        <p className="mt-2 text-xs text-quiet">
            The checker works on Macs and Windows PCs. Phones and tablets are checked by hand, below.
          </p>
      </PageHeader>

      <FormError message={error} />
      <LoadError loading={loading} />
      <p role="status" className="sr-only">{message}</p>

      {pairing && <PairingPanel pairing={pairing} paired={paired} onClose={closePairing} />}

      {devices === null ? (
        !loading.error && <LoadingState>Loading devices…</LoadingState>
      ) : devices.length === 0 ? (
        <section className="card">
          <EmptyState
            icon={Laptop}
            title="No computers here yet"
            action={canManage && !pairing && <button type="button" onClick={startPairing} disabled={creating} className="btn btn-quiet">Add the first one</button>}
          >
            {canManage
              ? 'Add a Mac or a Windows PC. In about two minutes you’ll see what’s fine, and what to fix first.'
              : 'An owner can add Macs and Windows PCs on this page.'}
          </EmptyState>
        </section>
      ) : (
        <section aria-labelledby="devices-heading" className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-x-4">
            <h2 id="devices-heading" className="font-semibold text-ink">
              {plural(devices.length, 'device')}
            </h2>
            {devices.length >= MANY && (
              <button
                type="button"
                onClick={() => document.getElementById('phones-heading')?.focus()}
                className="min-h-11 text-sm font-medium text-link hover:underline"
              >
                Go to phones and tablets
              </button>
            )}
          </div>
          <Find
            typed={typed} onType={setTyped} found={found.length} of={devices.length} one="computer" several="computers"
            by="By name, model or system" none="No computer matches. Try fewer letters."
          />
          <ul className="grid gap-4 xl:grid-cols-2">
            {[...found.filter((device) => !allPasses(device)), ...found.filter(allPasses)].map((device) => (
              <DeviceCard
                key={device.id}
                device={device}
                canManage={canManage}
                unlisted={names ? !names.has(device.name.trim().toLowerCase()) : false}
                onListed={onListed}
                onChanged={changed}
              />
            ))}
          </ul>
        </section>
      )}

      <Phones user={user} start={start} />
    </div>
  )
}
