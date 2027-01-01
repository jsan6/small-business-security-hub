import { useEffect } from 'react'
import { ArrowLeft, Shield } from 'lucide-react'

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
    <div className="min-h-screen bg-[#080d18] px-4 py-8 text-slate-200">
      <main className="mx-auto max-w-xl">
        <a href="/" className="inline-flex min-h-11 items-center gap-2 text-sm text-cyan-300 underline-offset-2 hover:underline">
          <ArrowLeft size={16} aria-hidden="true" />
          Back to sign in
        </a>
        <p className="mt-4 mb-6 flex items-center gap-3 text-sm font-bold tracking-wide text-white">
          <Shield size={22} aria-hidden="true" className="text-cyan-300" />
          I THINK I GOT HACKED
        </p>
        <BadDay />
        <p className="mt-10 border-t border-slate-800 pt-4 text-sm leading-6 text-slate-300">
          Nothing you choose here is saved or sent. If you close this page, you start again.
        </p>
      </main>
    </div>
  )
}
