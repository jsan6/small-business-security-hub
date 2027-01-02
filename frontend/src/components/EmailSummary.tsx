import { useEffect, useId, useState } from 'react'
import { Eye, EyeOff, Mail, Send } from 'lucide-react'

import {
  apiErrorMessage,
  browserTimeZone,
  emailPreviewPageUrl,
  getEmailSettings,
  previewEmail,
  sendTestEmail,
  updateEmailSettings,
  type EmailPreview,
  type EmailSettings,
  type User,
} from '../services/api'
import { FormError } from './auth/fields'
import LoadError from './LoadError'
import { useLoading } from '../utils/useLoading'

/** Every time zone this browser knows, with the ones in use always included. */
function timeZones(...keep: string[]): string[] {
  let all: string[]
  try {
    all = Intl.supportedValuesOf('timeZone')
  } catch {
    all = []
  }
  return Array.from(new Set([...keep, 'UTC', ...all])).sort((a, b) => a.localeCompare(b))
}

function formatDateTime(value: string) {
  return new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

/** The weekly email, from this person's side: on or off, when, a preview and a test send. */
export default function EmailSummary({ user }: { user: Pick<User, 'email' | 'role'> }) {
  const [settings, setSettings] = useState<EmailSettings | null>(null)
  const [zone, setZone] = useState(browserTimeZone)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState<'' | 'toggle' | 'zone' | 'test' | 'preview'>('')
  const [preview, setPreview] = useState<EmailPreview | null>(null)
  const [frameKey, setFrameKey] = useState(0)
  const zoneId = useId()
  const switchLabelId = useId()
  const switchHintId = useId()
  const loading = useLoading('We couldn’t load your email settings.')
  const { attempt, loaded, failed } = loading

  useEffect(() => {
    let ignore = false

    getEmailSettings()
      .then((data) => {
        if (ignore) return
        setSettings(data)
        // Once it's on, the saved zone is what counts. Until then, suggest this browser's.
        if (data.weekly_summary) setZone(data.time_zone)
        loaded()
      })
      .catch((err) => {
        if (!ignore) failed(err)
      })

    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed])

  async function save(weeklySummary: boolean, timeZone: string, kind: 'toggle' | 'zone') {
    try {
      setBusy(kind)
      setError('')
      setNotice('')
      const updated = await updateEmailSettings({ weekly_summary: weeklySummary, time_zone: timeZone })
      setSettings(updated)
      if (kind === 'toggle') {
        setNotice(
          weeklySummary
            ? `Turned on. Your first summary arrives on Monday after 8:00 (${timeZone}).`
            : 'Turned off. You won’t get the weekly summary.',
        )
      } else {
        setNotice(`Time zone saved: ${timeZone}.`)
      }
    } catch (err) {
      setError(apiErrorMessage(err, 'We couldn’t save your email settings.'))
    } finally {
      setBusy('')
    }
  }

  async function showPreview() {
    if (preview) {
      setPreview(null)
      return
    }
    try {
      setBusy('preview')
      setError('')
      setPreview(await previewEmail())
      setFrameKey((key) => key + 1)
    } catch (err) {
      setError(apiErrorMessage(err, 'We couldn’t build the preview.'))
    } finally {
      setBusy('')
    }
  }

  async function sendTest() {
    try {
      setBusy('test')
      setError('')
      setNotice('')
      await sendTestEmail()
      setNotice(`Test email sent to ${user.email}. It can take a minute to arrive; check spam if it doesn’t.`)
    } catch (err) {
      setError(apiErrorMessage(err, 'We couldn’t send a test email.'))
    } finally {
      setBusy('')
    }
  }

  const on = settings?.weekly_summary ?? false
  const available = settings?.available ?? false
  const canTurnOn = (available && settings?.confirmed) || on

  return (
    <section aria-labelledby="email-heading" className="card p-5 sm:p-6">
      <h2 id="email-heading" className="flex items-center gap-2 text-lg font-semibold text-ink">
        <Mail size={19} aria-hidden="true" />
        Weekly email summary
      </h2>
      <p className="mt-1 max-w-3xl text-sm leading-6 text-quiet">
        A short email on Monday mornings with your security score and how many things need attention. Quiet weeks send
        nothing, apart from a brief all-clear at the start of each month. It goes only to{' '}
        <span className="break-all text-ink">{user.email}</span>.
      </p>

      <div className="mt-5 space-y-5">
        <FormError message={error} />
        <LoadError loading={loading} />
        {notice && (
          <p role="status" className="rounded-lg border border-good-line bg-good-soft p-3 text-sm text-ink">
            {notice}
          </p>
        )}

        {settings === null && !loading.error && (
          <p role="status" className="text-sm text-quiet">Loading…</p>
        )}

        {settings && !available && (
          <div className="rounded-lg border border-warn-line bg-warn-soft p-4 text-sm text-ink">
            <p>
              {user.role === 'owner'
                ? 'Email isn’t set up on this Security Hub yet. No summary can be sent until it is.'
                : 'Email isn’t set up on this Security Hub yet. Ask an owner of this workspace to have it set up.'}
            </p>
            {user.role === 'owner' && settings.problem && (
              <details className="mt-2 text-ink">
                <summary className="cursor-pointer">For whoever runs this Security Hub</summary>
                <p className="mt-2">{settings.problem}</p>
                <p className="mt-2">The guide’s “Weekly email summary” section shows how to set it up.</p>
              </details>
            )}
          </div>
        )}

        {settings && available && !settings.confirmed && (
          <p className="rounded-lg border border-warn-line bg-warn-soft p-4 text-sm text-ink">
            Confirm your email address first, higher on this page. Until then nothing is sent, in case there’s a typing
            mistake in it and it’s someone else’s.
          </p>
        )}

        {settings && (
          <>
            <div className="flex flex-col gap-5 lg:flex-row lg:items-end">
              <div className="flex flex-1 items-start gap-4">
                <button
                  type="button"
                  role="switch"
                  aria-checked={on}
                  aria-labelledby={switchLabelId}
                  aria-describedby={switchHintId}
                  disabled={!canTurnOn || busy !== ''}
                  onClick={() => void save(!on, zone, 'toggle')}
                  className={`relative mt-0.5 inline-flex h-7 w-12 shrink-0 items-center rounded-full border transition disabled:cursor-not-allowed disabled:opacity-50 ${
                    on ? 'border-accent-line bg-accent' : 'border-line-strong bg-raised'
                  }`}
                >
                  <span
                    aria-hidden="true"
                    className={`inline-block h-5 w-5 rounded-full bg-paper shadow transition-transform ${
                      on ? 'translate-x-6' : 'translate-x-1'
                    }`}
                  />
                </button>
                <div>
                  <p id={switchLabelId} className="text-sm font-medium text-ink">
                    Send me the weekly summary
                  </p>
                  <p id={switchHintId} className="mt-0.5 text-sm text-quiet">
                    {on ? 'On' : 'Off'}
                    {settings.last_sent_at ? ` · last sent ${formatDateTime(settings.last_sent_at)}` : ''}
                  </p>
                </div>
              </div>

              <div className="lg:w-80">
                <label htmlFor={zoneId} className="mb-2 block text-sm font-medium text-ink">
                  Your time zone
                </label>
                <select
                  id={zoneId}
                  value={zone}
                  disabled={busy !== ''}
                  onChange={(event) => {
                    setZone(event.target.value)
                    if (on) void save(true, event.target.value, 'zone')
                  }}
                  className="w-full field px-3 py-2.5 text-sm text-ink disabled:opacity-60"
                >
                  {timeZones(zone, settings.time_zone).map((name) => (
                    <option key={name} value={name}>
                      {name.replaceAll('_', ' ')}
                      {name === browserTimeZone() ? ' (this device)' : ''}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {on && settings.last_error && (
              <p role="alert" className="rounded-lg border border-warn-line bg-warn-soft p-3 text-sm text-ink">
                The last summary didn’t go out: {settings.last_error} It’s tried again every hour.
              </p>
            )}

            <div className="rounded-lg border border-line bg-sunken p-4 text-sm text-body">
              <p className="font-medium text-ink">What’s in it, and what isn’t</p>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-quiet">
                <li>Your score, how it moved since last week, and which parts moved.</li>
                <li>How many reminders of each kind you have, such as “2 overdue tasks”.</li>
                <li>Never titles, names, devices, domains or check results. Those stay in Security Hub.</li>
                <li>Reminders you’ve dismissed or snoozed are left out, as in the bell.</li>
              </ul>
            </div>

            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => void showPreview()}
                disabled={busy === 'preview'}
                aria-expanded={preview !== null}
                aria-controls="email-preview"
                className="btn btn-quiet"
              >
                {preview ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
                {preview ? 'Hide preview' : busy === 'preview' ? 'Building preview…' : 'Preview this week’s email'}
              </button>
              <button
                type="button"
                onClick={() => void sendTest()}
                disabled={!available || !settings.confirmed || busy !== ''}
                className="btn btn-quiet"
              >
                <Send size={16} aria-hidden="true" />
                {busy === 'test' ? 'Sending…' : 'Send me a test email'}
              </button>
            </div>

            {preview && (
              <div id="email-preview" className="overflow-hidden rounded-xl border border-line">
                <div className="border-b border-line bg-sunken px-4 py-3 text-sm">
                  <p className="text-quiet">
                    Subject: <span className="font-medium text-ink">{preview.subject}</span>
                  </p>
                  {!preview.would_send && (
                    <p className="mt-1 text-quiet">
                      This is a quiet week, so this email wouldn’t be sent. You’d see it as a test only.
                    </p>
                  )}
                </div>
                <iframe
                  key={frameKey}
                  title="Preview of your weekly email summary"
                  src={emailPreviewPageUrl()}
                  sandbox=""
                  referrerPolicy="no-referrer"
                  className="h-[680px] w-full bg-paper-sunken"
                />
              </div>
            )}
          </>
        )}
      </div>
    </section>
  )
}
