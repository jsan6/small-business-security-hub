import { useEffect, useState } from 'react'
import { Lock, MessageSquare } from 'lucide-react'

import {
  apiErrorMessage,
  deleteFeedback,
  getFeedback,
  markFeedback,
  type FeedbackItem,
  type FeedbackPage,
  type FeedbackStatus,
} from '../services/api'
import { FormError } from './auth/fields'
import LoadError from './LoadError'
import { useLoading } from '../utils/useLoading'

const STATUS: Record<FeedbackStatus, { label: string; className: string }> = {
  new: { label: 'New', className: 'bg-accent-soft text-link' },
  read: { label: 'Read', className: 'bg-raised-strong text-ink' },
  resolved: { label: 'Resolved', className: 'bg-good-soft text-good' },
}

const FILTERS: { value: FeedbackStatus | undefined; label: string }[] = [
  { value: undefined, label: 'All' },
  { value: 'new', label: 'New' },
  { value: 'read', label: 'Read' },
  { value: 'resolved', label: 'Resolved' },
]

const actionButton = 'btn btn-quiet btn-small'

function formatDate(value: string) {
  return new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function sender(item: FeedbackItem) {
  if (!item.sender_name && !item.sender_email) return 'A deleted account'
  return item.sender_email ? `${item.sender_name} (${item.sender_email})` : `${item.sender_name}`
}

/**
 * Feedback people sent with "Send feedback", for the server's admin only.
 *
 * Messages are written by anyone, so they're shown as text: React puts
 * {item.message} in as text, never as HTML. A backend test
 * (test_feedback.py) checks that no part of the app renders raw HTML.
 */
export default function AdminFeedback() {
  const [filter, setFilter] = useState<FeedbackStatus | undefined>(undefined)
  // Kept with the filter it answers, so one filter's list never shows under another.
  const [found, setFound] = useState<{ filter: FeedbackStatus | undefined; page: FeedbackPage } | null>(null)
  const page = found && found.filter === filter ? found.page : null
  const [error, setError] = useState('')
  const loading = useLoading('Unable to load feedback.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let ignore = false

    getFeedback(filter)
      .then((data) => {
        if (ignore) return
        setFound({ filter, page: data })
        loaded()
      })
      .catch((err) => {
        if (!ignore) failed(err)
      })

    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed, filter])

  async function mark(item: FeedbackItem, status: FeedbackStatus) {
    try {
      setError('')
      await markFeedback(item.id, status)
      loading.reload()
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to update this feedback.'))
    }
  }

  async function remove(item: FeedbackItem) {
    if (!window.confirm('Delete this feedback for good? It can’t be brought back.')) return
    try {
      setError('')
      await deleteFeedback(item.id)
      loading.reload()
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to delete this feedback.'))
    }
  }

  const total = page ? page.counts.new + page.counts.read + page.counts.resolved : 0

  return (
    <div className="space-y-8 text-ink">
      <div>
        <div className="flex items-center gap-2 text-sm text-quiet">
          <span>Server</span>
          <span aria-hidden="true">/</span>
          <span className="text-ink">Feedback</span>
        </div>
        <h1 className="mt-3 text-3xl font-semibold tracking-tight text-ink">Feedback</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-quiet">
          What people sent with the Feedback button, newest first.
        </p>
      </div>

      <p className="flex max-w-3xl items-start gap-3 rounded-lg border border-line bg-card p-4 text-sm leading-6 text-body">
        <Lock size={18} className="mt-0.5 shrink-0 text-link" aria-hidden="true" />
        <span>
          Only you, as this server’s admin, can see this page. The form tells people their name, email, workspace and
          page are saved with their message. Feedback is deleted when the account that sent it is deleted.
        </span>
      </p>

      <div role="group" aria-label="Show feedback" className="flex flex-wrap gap-2">
        {FILTERS.map((option) => {
          const count = page ? (option.value ? page.counts[option.value] : total) : null
          return (
            <button
              key={option.label}
              type="button"
              aria-pressed={filter === option.value}
              onClick={() => setFilter(option.value)}
              className={`rounded-lg border px-3 py-1.5 text-sm ${
                filter === option.value
                  ? 'border-accent-line bg-accent-soft font-semibold text-link'
                  : 'border-line text-body hover:bg-raised'
              }`}
            >
              {option.label}
              {count !== null && <span className="ml-1.5 tabular-nums text-quiet">{count}</span>}
            </button>
          )
        })}
      </div>

      <FormError message={error} />
      <LoadError loading={loading} showsOlderData={page !== null} />

      {!page && !loading.error && (
        <p role="status" className="text-sm text-quiet">Loading…</p>
      )}

      {page && page.items.length === 0 && (
        <p className="flex items-center gap-2 text-sm text-quiet">
          <MessageSquare size={16} aria-hidden="true" />
          {filter ? `No ${STATUS[filter].label.toLowerCase()} feedback.` : 'No feedback yet.'}
        </p>
      )}

      {page && page.items.length > 0 && (
        <ul className="space-y-4">
          {page.items.map((item) => (
            <li key={item.id} className="card p-5">
              <div className="flex flex-wrap items-center gap-2 text-xs text-quiet">
                <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${STATUS[item.status].className}`}>
                  {STATUS[item.status].label}
                </span>
                <span>{formatDate(item.created_at)}</span>
                <span aria-hidden="true">·</span>
                <span>Page: {item.page}</span>
              </div>

              {/* Plain text: React escapes it, so markup in a message shows as typed. */}
              <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-6 text-ink">{item.message}</p>

              <p className="mt-3 text-xs leading-5 text-quiet">
                From {sender(item)}
                {item.workspace_name ? ` · ${item.workspace_name}` : ''}
                {` · ${item.account_type === 'personal' ? 'Personal' : 'Business'} account`}
              </p>

              <div className="mt-4 flex flex-wrap gap-2">
                {item.status !== 'read' && (
                  <button type="button" className={actionButton} onClick={() => void mark(item, 'read')}>
                    Mark read
                  </button>
                )}
                {item.status !== 'resolved' && (
                  <button type="button" className={actionButton} onClick={() => void mark(item, 'resolved')}>
                    Mark resolved
                  </button>
                )}
                {item.status !== 'new' && (
                  <button type="button" className={actionButton} onClick={() => void mark(item, 'new')}>
                    Mark new
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => void remove(item)}
                  className="rounded-lg px-3 py-1.5 text-sm text-bad hover:bg-bad-soft"
                >
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
