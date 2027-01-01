import { useEffect, useId, useState, type KeyboardEvent, type ReactNode } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  History,
  LogIn,
  Monitor,
  Smartphone,
  Sparkles,
  Tablet,
  XCircle,
} from 'lucide-react'

import {
  apiErrorMessage,
  getMySignIns,
  getWorkspaceSignIns,
  type LoginEvent,
  type LoginOutcome,
  type WorkspaceLoginEvents,
} from '../services/api'
import { ago } from '../utils/dates'
import AuditLog from './AuditLog'
import { FormError } from './auth/fields'
import LoadError from './LoadError'
import { useLoading } from '../utils/useLoading'

/** Shown wherever sign-ins are listed. Kept in step with login_events.RETENTION. */
export const SIGN_IN_PRIVACY_NOTE =
  'We log sign-ins with IP address, browser, device type and approximate location for security. Records are kept for 90 days.'

const OUTCOMES: Record<LoginOutcome, { label: string; failed: boolean }> = {
  success: { label: 'Signed in', failed: false },
  wrong_password: { label: 'Wrong password', failed: true },
  deactivated: { label: 'Account deactivated', failed: true },
  rate_limited: { label: 'Blocked: too many attempts', failed: true },
  unknown_account: { label: 'No such account', failed: true },
  wrong_code: { label: 'Right password, wrong two-step code', failed: true },
  code_locked: { label: 'Stopped: too many wrong two-step codes', failed: true },
}

const DEVICE_ICONS = { phone: Smartphone, tablet: Tablet, computer: Monitor, unknown: Monitor }

/** "Chrome on Windows" */
function deviceText(event: LoginEvent) {
  if (!event.browser && !event.os) return 'Unknown browser'
  return `${event.browser ?? 'Unknown browser'} on ${event.os ?? 'an unknown system'}`
}

/** "Austin, US", or nothing when the location isn't known. */
function placeText(event: LoginEvent) {
  return [event.city, event.country].filter(Boolean).join(', ')
}

function exactTime(iso: string) {
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function SignInRow({ event, who }: { event: LoginEvent; who?: ReactNode }) {
  const outcome = OUTCOMES[event.outcome]
  const DeviceIcon = DEVICE_ICONS[event.device_type]
  const place = placeText(event)

  return (
    <li className="flex gap-3 p-4">
      <DeviceIcon size={18} className="mt-0.5 shrink-0 text-slate-400" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        {who}
        <p className="text-sm text-white">
          {deviceText(event)}
          {place && <span className="text-slate-300">, {place}</span>}
          <span className="text-slate-400">
            {' · '}
            <time dateTime={event.occurred_at} title={exactTime(event.occurred_at)}>
              {ago(event.occurred_at)}
            </time>
          </span>
        </p>
        <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
          <span className={`inline-flex items-center gap-1 ${outcome.failed ? 'text-red-300' : 'text-emerald-300'}`}>
            {outcome.failed ? <XCircle size={13} aria-hidden="true" /> : <CheckCircle2 size={13} aria-hidden="true" />}
            {outcome.label}
          </span>
          {event.new_device && (
            <span className="inline-flex items-center gap-1 rounded-full border border-amber-300/40 bg-amber-400/10 px-2 py-0.5 font-medium text-amber-200">
              <Sparkles size={12} aria-hidden="true" />
              New device
            </span>
          )}
          {event.ip_address && <span className="font-mono text-slate-400">{event.ip_address}</span>}
        </p>
      </div>
    </li>
  )
}

// -----------------------------------------
// Account page: your own sign-ins (everyone)
// -----------------------------------------

export function RecentSignIns() {
  const [events, setEvents] = useState<LoginEvent[] | null>(null)
  const loading = useLoading('Unable to load your sign-ins.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let ignore = false

    getMySignIns()
      .then((data) => {
        if (ignore) return
        setEvents(data)
        loaded()
      })
      .catch((err) => {
        if (!ignore) failed(err)
      })

    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed])

  const newDevices = events?.filter((event) => event.new_device).length ?? 0

  return (
    <section aria-labelledby="sign-ins-heading" className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
      <h2 id="sign-ins-heading" className="flex items-center gap-2 text-lg font-semibold text-white">
        <LogIn size={19} aria-hidden="true" />
        Recent sign-ins
      </h2>
      <p className="mt-1 text-sm text-slate-400">
        Where your account was signed in, and attempts that failed.
        {newDevices > 0 && ' If a new device wasn\u2019t you, change your password and tell an owner.'}
      </p>

      <div className="mt-4 space-y-4">
        <LoadError loading={loading} />
        {events === null && !loading.error && <p role="status" className="text-sm text-slate-400">Loading sign-ins…</p>}
        {events !== null && events.length === 0 && <p className="text-sm text-slate-400">No sign-ins recorded yet.</p>}
        {events !== null && events.length > 0 && (
          <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800">
            {events.map((event) => <SignInRow key={event.id} event={event} />)}
          </ul>
        )}
        <p className="text-xs text-slate-400">{SIGN_IN_PRIVACY_NOTE}</p>
      </div>
    </section>
  )
}

// -----------------------------------------
// Audit Log page: everyone's sign-ins (owners)
// -----------------------------------------

function lockText(seconds: number) {
  if (seconds <= 0) return null
  const minutes = Math.max(1, Math.round(seconds / 60))
  return `Locked for about ${minutes} more minute${minutes === 1 ? '' : 's'}`
}

function filterParams(choice: '' | 'failed' | LoginOutcome) {
  if (choice === 'failed') return { failed_only: true }
  return choice ? { outcome: choice } : {}
}

function WorkspaceSignIns() {
  const [outcome, setOutcome] = useState<'' | 'failed' | LoginOutcome>('')
  // Kept with the filter it answers, so one filter's list never shows under another.
  const [found, setFound] = useState<{ outcome: string; data: WorkspaceLoginEvents } | null>(null)
  const data = found?.outcome === outcome ? found.data : null
  const [moreError, setMoreError] = useState('')
  const loading = useLoading('Unable to load sign-ins.')
  const { attempt, loaded, failed } = loading
  const [loadingMore, setLoadingMore] = useState(false)
  const filterId = useId()

  useEffect(() => {
    let ignore = false

    getWorkspaceSignIns(filterParams(outcome))
      .then((data) => {
        if (ignore) return
        setFound({ outcome, data })
        setMoreError('')
        loaded()
      })
      .catch((err) => {
        if (!ignore) failed(err)
      })

    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed, outcome])

  async function loadMore() {
    if (!data?.next_before_id) return
    try {
      setLoadingMore(true)
      setMoreError('')
      const more = await getWorkspaceSignIns({ ...filterParams(outcome), before_id: data.next_before_id })
      setFound({ outcome, data: { ...more, items: [...data.items, ...more.items] } })
    } catch (err) {
      setMoreError(apiErrorMessage(err, 'Unable to load more sign-ins.'))
    } finally {
      setLoadingMore(false)
    }
  }

  const items = data?.items ?? []

  return (
    <section aria-labelledby="workspace-sign-ins-heading" className="space-y-6">
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
        <h2 id="workspace-sign-ins-heading" className="flex items-center gap-2 text-lg font-semibold text-white">
          <LogIn size={19} aria-hidden="true" />
          Sign-ins
        </h2>
        <p className="mt-1 max-w-2xl text-sm text-slate-400">
          Every sign-in to this workspace, and attempts that failed. Only owners can see this. {SIGN_IN_PRIVACY_NOTE}
        </p>
      </div>

      <LoadError loading={loading} showsOlderData={data !== null} />

      {data && data.repeated_failures.length > 0 && (
        <div role="region" aria-labelledby="repeated-heading" className="rounded-xl border border-red-400/40 bg-red-500/10 p-5">
          <h3 id="repeated-heading" className="flex items-center gap-2 font-semibold text-red-100">
            <AlertTriangle size={18} aria-hidden="true" />
            Repeated failed attempts in the last 24 hours
          </h3>
          <p className="mt-1 text-sm text-red-100/90">
            Someone may be guessing these passwords. Check with each person, and reset the password if it wasn't them.
          </p>
          <ul className="mt-3 space-y-2">
            {data.repeated_failures.map((account) => (
              <li key={account.user_id} className="rounded-lg bg-slate-950/50 p-3 text-sm">
                <p className="font-medium text-white">
                  {account.name} <span className="font-normal text-slate-300">({account.email})</span>
                </p>
                <p className="mt-1 text-red-100">
                  {account.failures} failed attempt{account.failures === 1 ? '' : 's'} from{' '}
                  {account.addresses} address{account.addresses === 1 ? '' : 'es'}
                  {lockText(account.locked_for_seconds) && ` · ${lockText(account.locked_for_seconds)}`}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
        <div className="flex flex-wrap items-center gap-3">
          <label htmlFor={filterId} className="text-sm font-medium text-slate-200">
            Show
          </label>
          <select
            id={filterId}
            value={outcome}
            onChange={(event) => setOutcome(event.target.value as typeof outcome)}
            className="rounded-lg border border-slate-600 bg-slate-950 px-3 py-2 text-sm text-slate-100"
          >
            <option value="">All sign-ins</option>
            <option value="failed">Failed attempts</option>
            <option value="success">Successful sign-ins</option>
            <option value="wrong_password">Wrong password</option>
            <option value="wrong_code">Right password, wrong two-step code</option>
            <option value="code_locked">Stopped: too many wrong two-step codes</option>
            <option value="rate_limited">Blocked: too many attempts</option>
            <option value="deactivated">Account deactivated</option>
          </select>
        </div>

        {data === null && !loading.error && <p role="status" className="mt-4 text-sm text-slate-400">Loading sign-ins…</p>}
        {data !== null && items.length === 0 && <p className="mt-4 text-sm text-slate-400">No sign-ins match.</p>}
        {items.length > 0 && (
          <ul className="mt-4 divide-y divide-slate-800 rounded-lg border border-slate-800">
            {items.map((event) => (
              <SignInRow
                key={event.id}
                event={event}
                who={
                  <p className="mb-0.5 text-sm font-medium text-white">
                    {event.user_name ?? 'Removed account'}{' '}
                    {event.user_email && <span className="font-normal text-slate-400">({event.user_email})</span>}
                  </p>
                }
              />
            ))}
          </ul>
        )}
        {moreError && <div className="mt-4"><FormError message={moreError} /></div>}
        {data?.next_before_id && (
          <button
            type="button"
            onClick={() => void loadMore()}
            disabled={loadingMore}
            className="mt-4 rounded-lg border border-slate-600 px-4 py-2 text-sm text-slate-200 hover:bg-slate-800 disabled:opacity-60"
          >
            {loadingMore ? 'Loading…' : 'Show older sign-ins'}
          </button>
        )}
      </div>
    </section>
  )
}

/** The Audit Log page: the existing log of changes, and sign-ins. Owners only. */
export function ActivityPage({ twoStep }: { twoStep: boolean }) {
  const [tab, setTab] = useState<'changes' | 'sign-ins'>('changes')
  const id = useId()
  const tabs = [
    { value: 'changes' as const, label: 'Changes', Icon: History },
    { value: 'sign-ins' as const, label: 'Sign-ins', Icon: LogIn },
  ]

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
    event.preventDefault()
    const next = tab === 'changes' ? 'sign-ins' : 'changes'
    setTab(next)
    document.getElementById(`${id}-tab-${next}`)?.focus()
  }

  return (
    <div className="space-y-6">
      <div role="tablist" aria-label="Audit log views" onKeyDown={onKeyDown} className="inline-flex rounded-lg border border-slate-700 bg-slate-900 p-1">
        {tabs.map(({ value, label, Icon }) => (
          <button
            key={value}
            id={`${id}-tab-${value}`}
            type="button"
            role="tab"
            aria-selected={tab === value}
            aria-controls={`${id}-panel`}
            tabIndex={tab === value ? 0 : -1}
            onClick={() => setTab(value)}
            className={`inline-flex items-center gap-2 rounded-md px-4 py-2 text-sm font-medium ${
              tab === value ? 'bg-slate-700 text-white' : 'text-slate-300 hover:text-white'
            }`}
          >
            <Icon size={15} aria-hidden="true" />
            {label}
          </button>
        ))}
      </div>
      <div id={`${id}-panel`} role="tabpanel" aria-labelledby={`${id}-tab-${tab}`}>
        {tab === 'changes' ? <AuditLog twoStep={twoStep} /> : <WorkspaceSignIns />}
      </div>
    </div>
  )
}
