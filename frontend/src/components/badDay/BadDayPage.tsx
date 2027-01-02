import { useEffect } from 'react'
import { ArrowLeft, Shield } from 'lucide-react'

import SiteLinks from '../SiteLinks'
import BadDay from './BadDay'

/**
 * The public page, for someone who can't sign in. It asks the server nothing,
 * knows nothing about anyone, and keeps nothing.
 */
export default function BadDayPage() {
  useEffect(() => {
    document.title = 'I think I got hacked · Security Hub'
  }, [])

  return (
    <div className="min-h-screen bg-page px-4 py-8 text-ink">
      <main className="mx-auto max-w-xl">
        <a href="/" className="inline-flex min-h-11 items-center gap-2 text-sm text-link underline-offset-2 hover:underline">
          <ArrowLeft size={16} aria-hidden="true" />
          Back to sign in
        </a>
        <p className="mt-4 mb-6 flex items-center gap-3 text-sm font-bold tracking-wide text-ink">
          <Shield size={22} aria-hidden="true" className="text-link" />
          I THINK I GOT HACKED
        </p>
        <BadDay />
        <p className="mt-10 border-t border-line pt-4 text-sm leading-6 text-body">
          Nothing you choose here is saved or sent. If you close this page, you start again.
        </p>
        <p className="mt-2 text-sm"><SiteLinks /></p>
      </main>
    </div>
  )
}
