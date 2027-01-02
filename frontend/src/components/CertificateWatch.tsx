import { useState } from 'react'
import { BadgeCheck } from 'lucide-react'

import { apiErrorMessage, watchCertificate, type Domain } from '../services/api'

const date = (iso: string) => new Date(iso).toLocaleDateString(undefined, { dateStyle: 'medium' })

function said({ checked_at, expires_at, problem }: NonNullable<Domain['certificate_watch']>) {
  if (!checked_at) return 'It’s on. We’ll look for the first time within an hour, while Security Hub is running.'
  const looked = `We last looked on ${date(checked_at)}.`
  if (problem === 'not_valid') return `The certificate isn’t valid, so visitors see a warning. It may have expired, or be made for another name. ${looked}`
  if (problem === 'no_answer') return `The website didn’t answer, so we couldn’t see its certificate. ${looked} We’ll try again tomorrow.`
  if (problem === 'refused') return `The domain points to a private address, so we don’t connect to it. ${looked}`
  return `The certificate is valid until ${date(expires_at!)}. ${looked}`
}

/** For owners, on a verified domain: look at its certificate by itself. */
export default function CertificateWatch({ domain, onChanged }: { domain: Domain; onChanged: () => Promise<void> }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const watch = domain.certificate_watch

  async function turn(on: boolean) {
    setBusy(true)
    setError('')
    try {
      await watchCertificate(domain.id, on)
    } catch (caught) {
      setError(apiErrorMessage(caught, 'That didn’t work. Try again.'))
    } finally {
      await onChanged()
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="certificate-watch" className="space-y-3 card p-5 text-sm leading-6 text-body">
      <h2 id="certificate-watch" className="flex items-center gap-2 text-lg font-semibold text-ink">
        <BadgeCheck size={18} className="text-link" aria-hidden="true" /> Watch the certificate
      </h2>
      <p className="max-w-3xl">
        A certificate lets browsers show your website as secure, and it runs out. When this is on, Security Hub looks at it once a week, and every
        day in its last month. The bell tells owners three weeks before it runs out.
      </p>
      <p role="status" className={watch ? 'text-ink' : 'sr-only'}>{watch && said(watch)}</p>
      {error && <p role="alert" className="text-bad">{error}</p>}
      <button type="button" disabled={busy} onClick={() => void turn(!watch)}
        className="btn btn-quiet">
        {watch ? 'Stop watching' : 'Watch it'}
      </button>
      <p className="text-quiet">It connects to {domain.name} and hangs up, without opening a page. It stops by itself if your verification record is gone.</p>
    </section>
  )
}
