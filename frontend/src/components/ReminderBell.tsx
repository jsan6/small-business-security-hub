import { useCallback, useEffect, useId, useRef, useState } from 'react'
import {
  AlarmClock,
  AlertTriangle,
  AtSign,
  ArrowRight,
  Bell,
  CalendarClock,
  Check,
  CheckCircle2,
  ClipboardCheck,
  DatabaseBackup,
  Globe,
  HeartHandshake,
  Hourglass,
  KeyRound,
  Laptop,
  LifeBuoy,
  LogIn,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Wifi,
  X,
} from 'lucide-react'

import {
  apiErrorMessage,
  dismissReminder,
  getReminders,
  restoreAllReminders,
  restoreReminder,
  snoozeReminder,
  type Reminder,
  type ReminderPage,
  type Reminders,
} from '../services/api'
import { localDateISO, todayISO } from '../utils/dates'
import LoadError from './LoadError'
import { pageName, useWorkspace } from '../workspace'
import { useLoading } from '../utils/useLoading'

const SNOOZE_DAYS = 7

// Backup reminders open the Backups section of the Account page.
const PAGE_LABELS: Record<ReminderPage, string> = {
  Remediation: 'Remediation',
  'Risk Register': 'Risk Register',
  'Security Assessments': 'Security Assessments',
  Account: 'Backups',
  Devices: 'Devices',
  Wrapped: 'your month in security',
  'Domain check': 'Domain check',
  'Two-step sign-in': 'Two-step sign-in',
  'Change password': 'Change password',
  'Your email address': 'Your email address',
  Overview: 'Overview',
  'Online accounts': 'Online accounts',
  'Family helper': 'your helpers',
  Guides: 'Guides',
  Network: 'Network',
}
const RELOAD_EVERY_MS = 10 * 60 * 1000

const KIND_ICONS: Record<Reminder['kind'], typeof Bell> = {
  task_overdue: AlertTriangle,
  task_due_soon: CalendarClock,
  risk_stale: Hourglass,
  checklist_review: ClipboardCheck,
  backup: DatabaseBackup,
  backup_copy: DatabaseBackup,
  device_quiet: Laptop,
  device_failing: ShieldAlert,
  device_outdated: RefreshCw,
  wrapped: Sparkles,
  domain_certificate: Globe,
  phone_to_fix: Smartphone,
  phone_recheck: Smartphone,
  two_step_off: ShieldCheck,
  two_step_alert: KeyRound,
  new_sign_in: LogIn,
  bad_day: LifeBuoy,
  breach: ShieldAlert,
  helper_waiting: HeartHandshake,
  guide: CalendarClock,
  calendar: CalendarClock,
  email_unconfirmed: AtSign,
  network_new: Wifi,
  network_weakness: ShieldAlert,
  app_weakness: ShieldAlert,
  network_door: ShieldAlert,
}

/** These ask a question, so putting them away is an answer: its button, and what's said after. */
const ANSWERS: Partial<Record<Reminder['kind'], { label: string; done: (title: string) => string }>> = {
  new_sign_in: { label: 'Yes, it was me', done: (title) => `Thanks. ${title} was you.` },
  backup_copy: { label: 'Yes, I copied it', done: () => 'Thanks. We’ll ask again next month.' },
}

const SEVERITY_STYLES: Record<Reminder['severity'], { label: string; icon: string; bar: string }> = {
  urgent: { label: 'Urgent', icon: 'text-red-300', bar: 'bg-red-400' },
  warning: { label: 'Soon', icon: 'text-amber-300', bar: 'bg-amber-300' },
  info: { label: 'For review', icon: 'text-cyan-300', bar: 'bg-cyan-400' },
}

function addDaysISO(days: number) {
  const date = new Date()
  date.setDate(date.getDate() + days)
  return localDateISO(date)
}

function useReminders(refreshKey: number) {
  const [data, setData] = useState<Reminders | null>(null)
  const loading = useLoading('Unable to load reminders.')
  const { attempt, loaded, failed } = loading

  const load = useCallback(() => {
    return getReminders(todayISO())
      .then((result) => {
        setData(result)
        loaded()
      })
      .catch(failed)
  }, [loaded, failed])

  useEffect(() => {
    let ignore = false
    getReminders(todayISO())
      .then((result) => {
        if (!ignore) {
          setData(result)
          loaded()
        }
      })
      .catch((err) => {
        if (!ignore) failed(err)
      })
    return () => {
      ignore = true
    }
  }, [refreshKey, attempt, loaded, failed])

  // Dates move on, so check again now and then, and when the tab comes back.
  useEffect(() => {
    const timer = window.setInterval(() => void load(), RELOAD_EVERY_MS)
    const onVisible = () => {
      if (document.visibilityState === 'visible') void load()
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [load])

  return { data, loading, load }
}

interface Undo {
  key: string
  message: string
}

export default function ReminderBell({
  refreshKey,
  onNavigate,
  onHacked,
}: {
  refreshKey: number
  onNavigate: (page: ReminderPage) => void
  /** "I think I got hacked", for a sign-in that wasn't them. */
  onHacked: () => void
}) {
  const { data, loading, load } = useReminders(refreshKey)
  const { profile, named } = useWorkspace()
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')
  const [undo, setUndo] = useState<Undo | null>(null)
  const [announcement, setAnnouncement] = useState('')

  const panelId = useId()
  const headingId = useId()
  const wrapperRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const headingRef = useRef<HTMLHeadingElement>(null)

  const items = data?.items ?? []
  const count = items.length
  const urgent = items.some((item) => item.severity === 'urgent')

  function close(returnFocus: boolean) {
    setOpen(false)
    setUndo(null)
    setActionError('')
    if (returnFocus) buttonRef.current?.focus()
  }

  function toggle() {
    if (open) {
      close(false)
      return
    }
    setOpen(true)
    void load()
    window.setTimeout(() => headingRef.current?.focus(), 0)
  }

  // Escape and clicks outside close the panel.
  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        setOpen(false)
        setUndo(null)
        buttonRef.current?.focus()
      }
    }
    const onPointer = (event: PointerEvent) => {
      if (wrapperRef.current && !wrapperRef.current.contains(event.target as Node)) {
        setOpen(false)
        setUndo(null)
      }
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('pointerdown', onPointer)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('pointerdown', onPointer)
    }
  }, [open])

  async function run(task: () => Promise<void>, message: string, undoKey: string | null) {
    setBusy(true)
    setActionError('')
    try {
      await task()
      await load()
      setUndo(undoKey ? { key: undoKey, message } : null)
      setAnnouncement(message)
      // The item has gone, so keep focus in the panel.
      headingRef.current?.focus()
    } catch (err) {
      setActionError(apiErrorMessage(err, 'Unable to update that reminder.'))
    } finally {
      setBusy(false)
    }
  }

  function go(item: Reminder) {
    close(false)
    onNavigate(item.page)
  }

  const label = count
    ? `Reminders, ${count} ${urgent ? 'including urgent ones' : 'to look at'}`
    : data ? 'Reminders, none right now' : loading.error ? 'Reminders, couldn’t be loaded' : 'Reminders'

  return (
    <div ref={wrapperRef} className="relative">
      <button
        ref={buttonRef}
        type="button"
        onClick={toggle}
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={label}
        title="Reminders"
        className="relative rounded-lg border border-slate-700 p-2 text-slate-300 hover:bg-slate-800 hover:text-white"
      >
        <Bell size={17} aria-hidden="true" />
        {count > 0 && (
          <span
            aria-hidden="true"
            className={`absolute -right-1.5 -top-1.5 flex h-5 min-w-5 items-center justify-center rounded-full px-1 text-[11px] font-bold leading-none ${
              urgent ? 'bg-red-500 text-white' : 'bg-amber-300 text-slate-950'
            }`}
          >
            {count > 9 ? '9+' : count}
          </span>
        )}
      </button>

      {/* Announced when a dismiss or snooze finishes, even if the panel closes. */}
      <p role="status" className="sr-only">{announcement}</p>

      {open && (
        <section
          id={panelId}
          aria-labelledby={headingId}
          className="absolute right-0 top-full z-40 mt-2 w-[24rem] max-w-[calc(100vw-2rem)] rounded-xl border border-slate-700 bg-slate-950 shadow-2xl"
        >
          <div className="flex items-center justify-between gap-3 border-b border-slate-800 px-4 py-3">
            <h2
              id={headingId}
              ref={headingRef}
              tabIndex={-1}
              className="font-semibold text-white focus:outline-none"
            >
              Reminders
              {count > 0 && <span className="ml-1.5 text-sm font-normal text-slate-400">({count})</span>}
            </h2>
            <button
              type="button"
              onClick={() => close(true)}
              aria-label="Close reminders"
              className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>

          {undo && (
            <div className="flex items-center justify-between gap-3 border-b border-slate-800 bg-slate-900 px-4 py-2 text-sm text-slate-200">
              <span>{undo.message}</span>
              <button
                type="button"
                disabled={busy}
                onClick={() => run(() => restoreReminder(undo.key), 'Reminder restored.', null)}
                className="font-medium text-cyan-300 hover:underline disabled:opacity-50"
              >
                Undo
              </button>
            </div>
          )}

          {actionError && (
            <p role="alert" className="border-b border-slate-800 px-4 py-2 text-sm text-red-300">
              {actionError}
            </p>
          )}
          {loading.error && (
            <div className="border-b border-slate-800 p-3">
              <LoadError loading={loading} />
            </div>
          )}

          {!data ? (
            !loading.error && <p role="status" className="px-4 py-6 text-sm text-slate-300">Loading…</p>
          ) : count === 0 ? (
            <p className="flex items-center gap-2 px-4 py-6 text-sm text-slate-300">
              <CheckCircle2 size={16} className="text-emerald-400" aria-hidden="true" />
              No reminders right now.
            </p>
          ) : (
            <ul className="max-h-[60vh] divide-y divide-slate-800 overflow-y-auto">
              {items.map((item) => {
                const Icon = KIND_ICONS[item.kind]
                const severity = SEVERITY_STYLES[item.severity]
                const answer = ANSWERS[item.kind]
                return (
                  <li key={item.key} className="relative px-4 py-3">
                    <span aria-hidden="true" className={`absolute inset-y-3 left-0 w-1 rounded-r ${severity.bar}`} />
                    <div className="flex gap-3">
                      <Icon size={17} className={`mt-0.5 shrink-0 ${severity.icon}`} aria-hidden="true" />
                      <div className="min-w-0 flex-1">
                        <p className="break-words text-sm font-medium text-white">
                          <span className="sr-only">{severity.label}: </span>
                          {item.title}
                        </p>
                        <p className="mt-0.5 break-words text-xs leading-5 text-slate-400">{named(item.detail)}</p>
                        <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
                          {/* There's nothing to open about someone else's bad day: it's private. */}
                          {item.kind !== 'bad_day' && <button
                            type="button"
                            onClick={() => go(item)}
                            className="inline-flex items-center gap-1 font-medium text-cyan-300 hover:underline"
                          >
                            {item.kind === 'new_sign_in' ? 'No, change my password' : `Open ${pageName(PAGE_LABELS[item.page], profile)}`}{' '}
                            <ArrowRight size={13} aria-hidden="true" />
                          </button>}
                          {item.kind === 'new_sign_in' && <button
                            type="button"
                            onClick={() => {
                              setOpen(false)
                              onHacked()
                            }}
                            className="font-medium text-cyan-300 hover:underline"
                          >
                            No, show me what to do
                          </button>}
                          {item.kind !== 'new_sign_in' && <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              run(
                                () => snoozeReminder(item.key, addDaysISO(SNOOZE_DAYS)),
                                `Snoozed for a week: ${item.title}`,
                                item.key,
                              )
                            }
                            aria-label={`Snooze for a week: ${item.title}`}
                            className="inline-flex items-center gap-1 text-slate-300 hover:text-white hover:underline disabled:opacity-50"
                          >
                            <AlarmClock size={13} aria-hidden="true" /> Snooze a week
                          </button>}
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => run(() => dismissReminder(item.key), answer ? answer.done(item.title) : `Dismissed: ${item.title}`, item.key)}
                            aria-label={`${answer?.label ?? 'Dismiss'}: ${item.title}`}
                            className="inline-flex items-center gap-1 text-slate-300 hover:text-white hover:underline disabled:opacity-50"
                          >
                            {answer ? <Check size={13} aria-hidden="true" /> : <X size={13} aria-hidden="true" />} {answer?.label ?? 'Dismiss'}
                          </button>
                        </div>
                      </div>
                    </div>
                  </li>
                )
              })}
            </ul>
          )}

          {(data?.hidden ?? 0) > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 px-4 py-2.5 text-xs text-slate-400">
              <span>{data!.hidden} dismissed or snoozed</span>
              <button
                type="button"
                disabled={busy}
                onClick={() => run(restoreAllReminders, 'All reminders are showing again.', null)}
                className="font-medium text-cyan-300 hover:underline disabled:opacity-50"
              >
                Show them again
              </button>
            </div>
          )}
        </section>
      )}
    </div>
  )
}
