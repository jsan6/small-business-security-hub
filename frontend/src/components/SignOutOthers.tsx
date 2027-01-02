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
      {error && <p role="alert" className="text-bad">{error}</p>}
      {ended !== null && (
        <p role="status" className="text-good">
          {ended === 0
            ? 'Nothing else was signed in to your account.'
            : `Done. ${ended} other ${ended === 1 ? 'session was' : 'sessions were'} signed out.`}
        </p>
      )}
      {asking ? (
        <div className="space-y-3 rounded-lg border border-line-strong p-4">
          <p className="text-ink">Sign out every other device? You stay signed in here.</p>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              disabled={busy}
              onClick={() => void signOut()}
              className="btn btn-main"
            >
              {busy ? 'Signing out…' : 'Yes, sign them out'}
            </button>
            <button
              type="button"
              onClick={() => setAsking(false)}
              className="btn btn-quiet"
            >
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button
          type="button"
          onClick={() => setAsking(true)}
          className="btn btn-quiet"
        >
          <LogOut size={16} aria-hidden="true" />
          Sign out everywhere else
        </button>
      )}
    </div>
  )
}
