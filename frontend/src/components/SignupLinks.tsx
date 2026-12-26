import { useEffect, useState, type FormEvent } from 'react'
import { AlertTriangle, Copy, Link2 } from 'lucide-react'

import {
  apiErrorMessage,
  cancelSignupLink,
  createSignupLink,
  getSignupLinks,
  signupLinkUrl,
  type SignupLink,
  type SignupLinkStatus,
  type SignupLinksPage,
} from '../services/api'
import { FormError, TextField } from './auth/fields'

const STATUS: Record<SignupLinkStatus, { label: string; className: string }> = {
  unused: { label: 'Unused', className: 'bg-cyan-500/10 text-cyan-200' },
  used: { label: 'Used', className: 'bg-emerald-500/10 text-emerald-200' },
  expired: { label: 'Expired', className: 'bg-slate-700 text-slate-200' },
  cancelled: { label: 'Cancelled', className: 'bg-slate-700 text-slate-200' },
}

const MODE_TEXT = {
  invite: 'Sign-up is invite-only: people need one of these links to create an account.',
  open: 'Sign-up is open to anyone (SIGNUP_MODE=open). Links still work, but aren’t needed.',
  closed: 'Sign-up is closed (SIGNUP_MODE). Links won’t work until it’s set to invite.',
}

function formatDate(value: string) {
  return new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function when(link: SignupLink) {
  if (link.status === 'used' && link.used_at) return `Used ${formatDate(link.used_at)}`
  if (link.status === 'cancelled' && link.cancelled_at) return `Cancelled ${formatDate(link.cancelled_at)}`
  if (link.status === 'expired') return `Expired ${formatDate(link.expires_at)}`
  return `Works until ${formatDate(link.expires_at)}`
}

/** Shows a new link once, with a copy button. */
function NewLinkNotice({ link, onDismiss }: { link: SignupLink & { token: string }; onDismiss: () => void }) {
  const [copied, setCopied] = useState(false)
  const url = signupLinkUrl(link.token)

  async function copy() {
    try {
      await navigator.clipboard.writeText(url)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-500/10 p-4 text-sm text-emerald-50">
      <p>
        Send this link to {link.label || 'the person you’re inviting'}. It works once, for 14 days, and gives them an
        account with a workspace of their own. It won’t be shown again, so copy it now.
      </p>
      <code className="mt-3 block break-all rounded-md bg-slate-950 px-3 py-2 font-mono text-sm text-white">{url}</code>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => void copy()}
          className="inline-flex items-center gap-2 rounded-lg border border-emerald-300/40 px-3 py-2 font-medium hover:bg-emerald-500/10"
        >
          <Copy size={15} aria-hidden="true" />
          {copied ? 'Copied' : 'Copy link'}
        </button>
        <button
          type="button"
          onClick={onDismiss}
          className="rounded-lg px-3 py-2 font-medium text-emerald-100 underline-offset-2 hover:underline"
        >
          Done
        </button>
      </div>
    </div>
  )
}

/** The admin's sign-up links: make one, see which are unused, used or expired, cancel unused ones. */
export default function SignupLinks() {
  const [page, setPage] = useState<SignupLinksPage | null>(null)
  const [label, setLabel] = useState('')
  const [created, setCreated] = useState<(SignupLink & { token: string }) | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let ignore = false

    getSignupLinks()
      .then((data) => {
        if (!ignore) setPage(data)
      })
      .catch((err) => {
        if (!ignore) setError(apiErrorMessage(err, 'Unable to load sign-up links.'))
      })

    return () => {
      ignore = true
    }
  }, [])

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      setBusy(true)
      setError('')
      const link = await createSignupLink(label.trim() || undefined)
      setCreated(link)
      setLabel('')
      setPage((current) => (current ? { ...current, links: [link, ...current.links] } : current))
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to create a sign-up link.'))
    } finally {
      setBusy(false)
    }
  }

  async function cancel(link: SignupLink) {
    const name = link.label ? ` for ${link.label}` : ''
    if (!window.confirm(`Cancel the sign-up link${name}? It will stop working.`)) return
    try {
      setError('')
      await cancelSignupLink(link.id)
      setPage(await getSignupLinks())
      if (created?.id === link.id) setCreated(null)
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to cancel the link.'))
    }
  }

  return (
    <section aria-labelledby="signup-links-heading" className="space-y-4">
      <div>
        <h2 id="signup-links-heading" className="flex items-center gap-2 text-lg font-semibold text-white">
          <Link2 size={19} aria-hidden="true" />
          Sign-up links
        </h2>
        <p className="mt-1 max-w-3xl text-sm leading-6 text-slate-400">
          Each link lets one person create an account with a new workspace of their own. To add someone to your own
          workspace instead, use an invite on the Account page.
        </p>
      </div>

      {page && (
        <p
          className={`flex max-w-3xl items-start gap-2 rounded-lg border p-3 text-sm ${
            page.mode === 'invite'
              ? 'border-slate-700 bg-slate-900/70 text-slate-300'
              : 'border-amber-400/30 bg-amber-500/10 text-amber-50'
          }`}
        >
          {page.mode !== 'invite' && <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" />}
          <span>
            {MODE_TEXT[page.mode]}
            {page.warning && <span className="mt-1 block">{page.warning}</span>}
          </span>
        </p>
      )}

      <FormError message={error} />

      {created && <NewLinkNotice link={created} onDismiss={() => setCreated(null)} />}

      <form onSubmit={create} noValidate className="flex max-w-3xl flex-col gap-3 sm:flex-row sm:items-end">
        <div className="flex-1">
          <TextField
            label="Who is it for? (optional)"
            maxLength={120}
            autoComplete="off"
            hint="Only you see this. It helps you tell links apart."
            value={label}
            onChange={(event) => setLabel(event.target.value)}
          />
        </div>
        <button
          type="submit"
          disabled={busy}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60 sm:mb-6"
        >
          <Link2 size={16} aria-hidden="true" />
          {busy ? 'Creating…' : 'Create sign-up link'}
        </button>
      </form>

      {page && page.links.length === 0 && <p className="text-sm text-slate-400">No sign-up links yet.</p>}

      {page && page.links.length > 0 && (
        <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800">
          {page.links.map((link) => (
            <li key={link.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
              <div className="min-w-0 flex-1">
                <p className="flex flex-wrap items-center gap-2 font-medium text-white">
                  {link.label || `Link #${link.id}`}
                  <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${STATUS[link.status].className}`}>
                    {STATUS[link.status].label}
                  </span>
                </p>
                <p className="mt-1 text-xs text-slate-400">
                  Created {formatDate(link.created_at)} · {when(link)}
                </p>
              </div>
              {link.status === 'unused' && (
                <button
                  type="button"
                  onClick={() => void cancel(link)}
                  aria-label={`Cancel the sign-up link${link.label ? ` for ${link.label}` : ''}`}
                  className="self-start rounded-lg px-3 py-2 text-sm text-red-300 hover:bg-red-500/10 sm:self-auto"
                >
                  Cancel link
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
