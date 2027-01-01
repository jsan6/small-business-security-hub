import { useEffect, useId, useState, type FormEvent } from 'react'
import { ChevronDown, ChevronRight, Download, History, Search } from 'lucide-react'

import {
  apiErrorMessage,
  downloadAuditCsv,
  getAuditEvents,
  getUsers,
  type AuditCategory,
  type AuditEvent,
  type AuditFilters,
  type User,
} from '../services/api'
import { FormError } from './auth/fields'
import LoadError from './LoadError'
import { useWorkspace } from '../workspace'
import PasswordToDownload from './PasswordToDownload'

const PAGE_SIZE = 50

const CATEGORY_LABELS: Record<AuditCategory, string> = {
  auth: 'Sign-in and passwords',
  user: 'People',
  online_account: 'Online accounts',
  leaving: 'Leaving checklists',
  asset: 'Assets',
  assessment: 'Assessments',
  risk: 'Risks',
  remediation: 'Remediation',
  device: 'Devices',
  network: 'Network scans',
  domain: 'Domain checks',
  backup: 'Backups and restores',
  audit: 'Audit log exports',
  email: 'Email summaries',
  admin: 'Admin (sign-up links, feedback)',
  workspace: 'Security calendar',
}

const CATEGORY_BADGES: Record<string, string> = {
  auth: 'bg-sky-500/10 text-sky-300',
  user: 'bg-violet-500/10 text-violet-300',
  online_account: 'bg-pink-500/10 text-pink-300',
  leaving: 'bg-violet-500/10 text-violet-300',
  asset: 'bg-cyan-500/10 text-cyan-300',
  assessment: 'bg-emerald-500/10 text-emerald-300',
  risk: 'bg-amber-500/10 text-amber-300',
  remediation: 'bg-blue-500/10 text-blue-300',
  network: 'bg-lime-500/10 text-lime-300',
  device: 'bg-teal-500/10 text-teal-300',
  domain: 'bg-indigo-500/10 text-indigo-300',
  backup: 'bg-rose-500/10 text-rose-300',
  audit: 'bg-slate-700 text-slate-200',
  email: 'bg-fuchsia-500/10 text-fuchsia-300',
  admin: 'bg-orange-500/10 text-orange-300',
  workspace: 'bg-slate-700 text-slate-200',
}

const SHORT_CATEGORY: Record<string, string> = {
  auth: 'Sign-in',
  user: 'People',
  online_account: 'Account list',
  leaving: 'Leaving',
  asset: 'Asset',
  assessment: 'Assessment',
  risk: 'Risk',
  remediation: 'Remediation',
  device: 'Device',
  network: 'Network',
  domain: 'Domain',
  backup: 'Backup',
  audit: 'Audit',
  email: 'Email',
  admin: 'Admin',
  workspace: 'Calendar',
}

// What a household reads instead.
const HOME_LABELS: Record<string, string> = { asset: 'Things you own', assessment: 'Checklist', remediation: 'To do' }

const inputClass =
  'w-full rounded-lg border border-slate-600 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 placeholder:text-slate-500'

function formatDateTime(value: string) {
  return new Date(value).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'medium',
  })
}

function fieldLabel(field: string) {
  const text = field.replace(/_/g, ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

/** Turn the date inputs (local days) into the API's UTC time range. */
function toFilters(form: {
  category: string
  person: string
  from: string
  to: string
  q: string
}): AuditFilters {
  const filters: AuditFilters = {}

  if (form.category) filters.category = form.category as AuditCategory
  if (form.person) filters.actor_user_id = Number(form.person)
  if (form.q.trim()) filters.q = form.q.trim()
  if (form.from) filters.since = new Date(`${form.from}T00:00:00`).toISOString()
  if (form.to) {
    const end = new Date(`${form.to}T00:00:00`)
    end.setDate(end.getDate() + 1)
    filters.until = end.toISOString()
  }

  return filters
}

function ChangesTable({ event }: { event: AuditEvent }) {
  const entries = Object.entries(event.changes ?? {})
  const isCreate = event.action.endsWith('.create')
  const isDelete = event.action.endsWith('.delete')

  return (
    <table className="w-full text-left text-sm">
      <caption className="sr-only">Field changes for: {event.summary}</caption>
      <thead className="text-xs uppercase tracking-wide text-slate-400">
        <tr>
          <th scope="col" className="py-2 pr-4 font-semibold">Field</th>
          {!isCreate && <th scope="col" className="py-2 pr-4 font-semibold">Before</th>}
          {!isDelete && <th scope="col" className="py-2 font-semibold">After</th>}
        </tr>
      </thead>
      <tbody className="divide-y divide-slate-800">
        {entries.map(([field, [before, after]]) => (
          <tr key={field} className="align-top">
            <th scope="row" className="py-2 pr-4 font-medium text-slate-300">{fieldLabel(field)}</th>
            {!isCreate && (
              <td className="break-words py-2 pr-4 text-slate-300">{formatValue(before)}</td>
            )}
            {!isDelete && <td className="break-words py-2 text-white">{formatValue(after)}</td>}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function EventRow({ event }: { event: AuditEvent }) {
  const { say } = useWorkspace()
  const [open, setOpen] = useState(false)
  const detailsId = useId()
  const category = event.action.split('.')[0]
  const changeCount = Object.keys(event.changes ?? {}).length
  const hasDetails = changeCount > 0 || Boolean(event.ip_address || event.user_agent)

  return (
    <li className="p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${CATEGORY_BADGES[category] ?? CATEGORY_BADGES.audit}`}
            >
              {say(SHORT_CATEGORY[category] ?? category, HOME_LABELS[category] ?? SHORT_CATEGORY[category] ?? category)}
            </span>
            <time dateTime={event.occurred_at} className="text-xs text-slate-400">
              {formatDateTime(event.occurred_at)}
            </time>
          </div>
          <p className="mt-2 break-words text-sm text-white">{event.summary}</p>
          <p className="mt-1 break-all text-xs text-slate-400">
            {event.actor_email
              ? `By ${event.actor_email}${event.actor_user_id === null && event.action !== 'auth.login_failed' ? ' (account removed)' : ''}`
              : 'By the command line on the server'}
          </p>
        </div>

        {hasDetails && (
          <button
            type="button"
            aria-expanded={open}
            aria-controls={detailsId}
            onClick={() => setOpen((value) => !value)}
            className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-lg border border-slate-600 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
          >
            {open ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
            {changeCount > 0
              ? `${open ? 'Hide' : 'Show'} ${changeCount} change${changeCount === 1 ? '' : 's'}`
              : `${open ? 'Hide' : 'Show'} details`}
            <span className="sr-only">: {event.summary}</span>
          </button>
        )}
      </div>

      {hasDetails && (
        <div id={detailsId} hidden={!open} className="mt-3 space-y-3 rounded-lg border border-slate-800 bg-slate-950/50 p-3">
          {changeCount > 0 && <ChangesTable event={event} />}
          <dl className="grid gap-x-4 gap-y-1 text-xs sm:grid-cols-[auto_1fr]">
            <dt className="text-slate-400">IP address</dt>
            <dd className="break-all text-slate-300">{event.ip_address ?? '—'}</dd>
            <dt className="text-slate-400">Device</dt>
            <dd className="break-all text-slate-300">{event.user_agent ?? '—'}</dd>
          </dl>
        </div>
      )}
    </li>
  )
}

interface Loaded {
  key: string
  items: AuditEvent[]
  nextBeforeId: number | null
  error: string
}

export default function AuditLog({ twoStep }: { twoStep: boolean }) {
  const { say } = useWorkspace()
  const [category, setCategory] = useState('')
  const [person, setPerson] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [searchText, setSearchText] = useState('')
  const [q, setQ] = useState('')
  const [reloads, setReloads] = useState(0)

  const [people, setPeople] = useState<User[]>([])
  const [loaded, setLoaded] = useState<Loaded | null>(null)
  const [loadingMore, setLoadingMore] = useState(false)
  const [moreError, setMoreError] = useState('')
  /** The password form is open. */
  const [exporting, setExporting] = useState(false)

  const rangeError = from && to && from > to ? 'The start date must be on or before the end date.' : ''
  const filters = toFilters({ category, person, from, to, q })
  const key = JSON.stringify([filters, reloads])
  const loading = !rangeError && loaded?.key !== key

  useEffect(() => {
    let ignore = false
    getUsers()
      .then((users) => {
        if (!ignore) setPeople(users)
      })
      .catch(() => {
        // The person filter is optional; the log still works without it.
      })
    return () => {
      ignore = true
    }
  }, [])

  useEffect(() => {
    if (rangeError) return

    let ignore = false
    const requestKey = key
    getAuditEvents(JSON.parse(requestKey)[0] as AuditFilters, undefined, PAGE_SIZE)
      .then((page) => {
        if (!ignore) {
          setLoaded({ key: requestKey, items: page.items, nextBeforeId: page.next_before_id, error: '' })
          setMoreError('')
        }
      })
      .catch((err) => {
        if (!ignore) {
          setLoaded({
            key: requestKey,
            items: [],
            nextBeforeId: null,
            error: apiErrorMessage(err, 'Unable to load the audit log.'),
          })
        }
      })
    return () => {
      ignore = true
    }
  }, [key, rangeError])

  async function loadMore() {
    if (!loaded || loaded.nextBeforeId === null) return

    try {
      setLoadingMore(true)
      setMoreError('')
      const page = await getAuditEvents(filters, loaded.nextBeforeId, PAGE_SIZE)
      setLoaded((current) =>
        current && current.key === loaded.key
          ? { ...current, items: [...current.items, ...page.items], nextBeforeId: page.next_before_id }
          : current,
      )
    } catch (err) {
      setMoreError(apiErrorMessage(err, 'Unable to load more events.'))
    } finally {
      setLoadingMore(false)
    }
  }

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setQ(searchText)
  }

  function clearFilters() {
    setCategory('')
    setPerson('')
    setFrom('')
    setTo('')
    setSearchText('')
    setQ('')
  }

  const filtered = Boolean(category || person || from || to || q)
  const exportLabel = filtered ? 'Export matching events (CSV)' : 'Export all events (CSV)'
  const items = loaded && !loading ? loaded.items : []
  // Kept on screen while trying again.
  const error = rangeError ? '' : loaded?.error ?? ''

  let statusText = ''
  if (rangeError) statusText = ''
  else if (loading) statusText = 'Loading events…'
  else if (!error) {
    statusText =
      items.length === 0
        ? filtered
          ? 'No events match these filters.'
          : 'Nothing has been recorded yet.'
        : `Showing ${items.length} ${filtered ? 'matching ' : ''}event${items.length === 1 ? '' : 's'}${loaded?.nextBeforeId !== null ? ', newest first. More are available.' : ', newest first.'}`
  }

  return (
    <section aria-labelledby="audit-heading" className="space-y-6">
      <div className="flex flex-col gap-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:flex-row sm:items-start sm:justify-between sm:p-6">
        <div>
          <h2 id="audit-heading" className="flex items-center gap-2 text-lg font-semibold text-white">
            <History size={19} aria-hidden="true" />
            Audit log
          </h2>
          <p className="mt-1 max-w-2xl text-sm text-slate-400">
            A record of who signed in and who added, changed or removed what, and when.
            Entries can't be edited or deleted here. Only owners can see this page.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setExporting(true)}
          disabled={exporting || Boolean(rangeError)}
          className="inline-flex shrink-0 items-center gap-2 self-start rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
        >
          <Download size={16} aria-hidden="true" />
          {exportLabel}
        </button>
      </div>

      {exporting && !rangeError && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
          <PasswordToDownload
            name="the audit log"
            hint="The log holds everyone’s emails and addresses, so your password is needed to export it."
            button="Export"
            failed="Unable to export the audit log."
            twoStep={twoStep}
            download={(password, code) => downloadAuditCsv(filters, password, code)}
            onDone={() => {
              setExporting(false)
              // The export is logged too; refresh so it shows up.
              setReloads((value) => value + 1)
            }}
            onCancel={() => setExporting(false)}
          />
        </div>
      )}

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
        <h3 className="sr-only">Filters</h3>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <div>
            <label htmlFor="audit-category" className="mb-2 block text-sm font-medium text-slate-200">
              Type of activity
            </label>
            <select
              id="audit-category"
              value={category}
              onChange={(event) => setCategory(event.target.value)}
              className={inputClass}
            >
              <option value="">All activity</option>
              {Object.entries(CATEGORY_LABELS).map(([value, label]) => (
                <option key={value} value={value}>{say(label, HOME_LABELS[value] ?? label)}</option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="audit-person" className="mb-2 block text-sm font-medium text-slate-200">
              Person
            </label>
            <select
              id="audit-person"
              value={person}
              onChange={(event) => setPerson(event.target.value)}
              className={inputClass}
            >
              <option value="">Everyone</option>
              {people.map((user) => (
                <option key={user.id} value={user.id}>
                  {user.name} ({user.email})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="audit-from" className="mb-2 block text-sm font-medium text-slate-200">
              From
            </label>
            <input
              id="audit-from"
              type="date"
              value={from}
              max={to || undefined}
              onChange={(event) => setFrom(event.target.value)}
              aria-invalid={Boolean(rangeError)}
              aria-describedby={rangeError ? 'audit-range-error' : undefined}
              className={`${inputClass} [color-scheme:dark]`}
            />
          </div>

          <div>
            <label htmlFor="audit-to" className="mb-2 block text-sm font-medium text-slate-200">
              To
            </label>
            <input
              id="audit-to"
              type="date"
              value={to}
              min={from || undefined}
              onChange={(event) => setTo(event.target.value)}
              aria-invalid={Boolean(rangeError)}
              aria-describedby={rangeError ? 'audit-range-error' : undefined}
              className={`${inputClass} [color-scheme:dark]`}
            />
          </div>
        </div>

        {rangeError && (
          <p id="audit-range-error" role="alert" className="mt-3 text-sm text-red-300">
            {rangeError}
          </p>
        )}

        <form role="search" onSubmit={search} className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-end">
          <div className="flex-1">
            <label htmlFor="audit-search" className="mb-2 block text-sm font-medium text-slate-200">
              Search descriptions and emails
            </label>
            <input
              id="audit-search"
              type="search"
              value={searchText}
              maxLength={200}
              onChange={(event) => setSearchText(event.target.value)}
              placeholder="e.g. laptop, password, jane@"
              className={inputClass}
            />
          </div>
          <div className="flex gap-2">
            <button
              type="submit"
              className="inline-flex items-center gap-2 rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-100 hover:bg-slate-800"
            >
              <Search size={15} aria-hidden="true" />
              Search
            </button>
            {(filtered || searchText) && (
              <button
                type="button"
                onClick={clearFilters}
                className="rounded-lg px-4 py-2.5 text-sm font-medium text-slate-300 underline-offset-2 hover:text-white hover:underline"
              >
                Clear filters
              </button>
            )}
          </div>
        </form>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70">
        <h3 className="sr-only">Events</h3>
        <p role="status" className="border-b border-slate-800 px-4 py-3 text-sm text-slate-400">
          {statusText}
        </p>

        {error && (
          <div className="p-4">
            <LoadError loading={{ ready: false, busy: loading, error, reload: () => setReloads((value) => value + 1) }} />
          </div>
        )}

        {items.length > 0 && (
          <ul className="divide-y divide-slate-800">
            {items.map((event) => (
              <EventRow key={event.id} event={event} />
            ))}
          </ul>
        )}

        {!loading && loaded?.nextBeforeId != null && (
          <div className="space-y-3 border-t border-slate-800 p-4">
            <FormError message={moreError} />
            <button
              type="button"
              onClick={() => void loadMore()}
              disabled={loadingMore}
              className="w-full rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-100 hover:bg-slate-800 disabled:opacity-60"
            >
              {loadingMore ? 'Loading…' : `Load ${PAGE_SIZE} older events`}
            </button>
          </div>
        )}
      </div>
    </section>
  )
}
