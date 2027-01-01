import { useState } from 'react'
import { LogOut } from 'lucide-react'

import { apiErrorMessage, signOutOthers } from '../services/api'

/** Ends your other sessions, after a confirm. This browser stays signed in. */
export default function SignOutOthers({ onDone }: { onDone?: () => void }) {
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [ended, setEnded] = useState<number | null>(null)

  async function signOut() {
    setBusy(true)
    setError('')
    try {
      setEnded(await signOutOthers())
      setAsking(false)
      onDone?.()
    } catch (err) {
      setError(apiErrorMessage(err, 'That didn’t work, so nothing was signed out. Try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-3 text-sm">
      {error && <p role="alert" className="text-red-200">{error}</p>}
      {ended !== null && (
        <p role="status" className="text-emerald-200">
          {ended === 0
            ? 'Nothing else was signed in to your account.'
            : `Done. ${ended} other ${ended === 1 ? 'session was' : 'sessions were'} signed out.`}
        </p>
      )}
      {asking ? (
        <div className="space-y-3 rounded-lg border border-slate-600 p-4">
          <p className="text-slate-200">Sign out every other device? You stay signed in here.</p>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              disabled={busy}
              onClick={() => void signOut()}
              className="min-h-11 rounded-lg bg-blue-600 px-5 py-2.5 font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
            >
              {busy ? 'Signing out…' : 'Yes, sign them out'}
            </button>
            <button
              type="button"
              onClick={() => setAsking(false)}
              className="min-h-11 rounded-lg border border-slate-600 px-5 py-2.5 text-slate-200 hover:bg-slate-800"
            >
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button
          type="button"
          onClick={() => setAsking(true)}
          className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-cyan-300/50 px-5 py-2.5 font-medium text-cyan-100 hover:bg-cyan-500/10"
        >
          <LogOut size={16} aria-hidden="true" />
          Sign out everywhere else
        </button>
      )}
    </div>
  )
}
