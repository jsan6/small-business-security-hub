import { useEffect, useState } from 'react'
import { AlertTriangle } from 'lucide-react'
import { dismissPasswordWarning, getPasswordWarning, type User } from '../services/api'

// After sign-in the server checks the password against Have I Been Pwned's
// leaked-password list (see backend/app/pwned_passwords.py). If it was found,
// this asks the person to change it. It never forces it: Not now hides it
// until the next sign-in.
export default function PasswordBreachBanner({
  user,
  onChangePassword,
}: {
  // A new user object (for example after a password change) asks again.
  user: User
  onChangePassword: () => void
}) {
  const [found, setFound] = useState(false)

  useEffect(() => {
    let current = true
    getPasswordWarning()
      .then((warning) => {
        if (current) setFound(warning.found === true)
      })
      // No answer means no banner: it's advice, never a blocker.
      .catch(() => {
        if (current) setFound(false)
      })
    return () => {
      current = false
    }
  }, [user])

  if (!found) return null

  return (
    <div
      role="status"
      className="flex flex-col gap-3 rounded-xl border border-amber-400/40 bg-amber-500/10 p-4 text-sm text-amber-50 sm:flex-row sm:items-center sm:justify-between"
    >
      <p className="flex items-start gap-2">
        <AlertTriangle size={18} className="mt-0.5 shrink-0 text-amber-300" aria-hidden="true" />
        <span>
          Your password has appeared in data breaches, so it’s easy for attackers to guess. Please change it.
        </span>
      </p>
      <div className="flex shrink-0 gap-2">
        <button
          type="button"
          onClick={onChangePassword}
          className="rounded-lg border border-amber-300/50 px-4 py-2 font-medium text-amber-50 hover:bg-amber-500/10"
        >
          Change password
        </button>
        <button
          type="button"
          onClick={() => {
            setFound(false)
            void dismissPasswordWarning().catch(() => undefined)
          }}
          className="rounded-lg px-4 py-2 font-medium text-amber-100 underline-offset-2 hover:underline"
        >
          Not now
        </button>
      </div>
    </div>
  )
}
