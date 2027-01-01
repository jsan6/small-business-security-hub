import { useState, type FormEvent } from 'react'
import { Download } from 'lucide-react'

import { apiErrorMessage } from '../services/api'
import { CodeField, FormError, PasswordField } from './auth/fields'

/** The password again (and the two-step code when it's on), before a file with a lot in it is downloaded. */
export default function PasswordToDownload({ name, hint, button, failed, twoStep, download, onDone, onCancel }: {
  /** What's being downloaded, for screen readers. */
  name: string
  hint: string
  button: string
  /** Said when there's no reason from the server. */
  failed: string
  twoStep: boolean
  download: (password: string, code?: string) => Promise<void>
  onDone: () => void
  onCancel: () => void
}) {
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      setBusy(true)
      setError('')
      await download(password, twoStep ? code.trim() : undefined)
      onDone()
    } catch (err) {
      setError(apiErrorMessage(err, failed))
      setCode('')
      setBusy(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate aria-label={`Download ${name}`} className="mt-4 max-w-md space-y-4">
      <PasswordField
        label="Your password"
        hint={hint}
        autoComplete="current-password"
        autoFocus
        value={password}
        onChange={(event) => setPassword(event.target.value)}
      />
      {twoStep && <CodeField value={code} onChange={(event) => setCode(event.target.value)} />}
      <FormError message={error} />
      <div className="flex flex-wrap gap-3">
        <button
          type="submit"
          disabled={busy || !password || (twoStep && !code.trim())}
          className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
        >
          <Download size={16} aria-hidden="true" />
          {busy ? 'Downloading…' : button}
        </button>
        <button
          type="button"
          onClick={onCancel}
          disabled={busy}
          className="rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-200 hover:bg-slate-800"
        >
          Cancel
        </button>
      </div>
    </form>
  )
}
