import { useId, useState, type FormEvent } from 'react'
import { Home } from 'lucide-react'

import { apiErrorMessage, updateWorkspace, type User, type WorkspaceSettings as Settings } from '../services/api'
import { PROFILE_CHOICES, WORDING, useWorkspace, type WorkspaceProfile } from '../workspace'
import { FormError } from './auth/fields'

/** Account page section: who this copy of Security Hub is for. */
export default function WorkspaceSettings({
  user,
  onChange,
  onOpenDomains,
}: {
  user: User
  onChange: (settings: Settings) => void
  onOpenDomains: () => void
}) {
  const workspace = useWorkspace()
  const [profile, setProfile] = useState<WorkspaceProfile>(workspace.profile)
  const [name, setName] = useState(workspace.name ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const nameHintId = useId()
  const isOwner = user.role === 'owner'

  const switching = profile !== workspace.profile
  const changed = switching || name.trim() !== (workspace.name ?? '')

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!changed) return

    try {
      setBusy(true)
      setError('')
      setMessage('')
      const saved = await updateWorkspace({ profile, name: name.trim() || null })
      onChange(saved)
      setName(saved.name ?? '')
      setMessage(
        switching
          ? `Switched to the ${saved.profile === 'personal' ? 'personal' : 'business'} checklist. Your score and next steps now follow it.`
          : 'Saved.',
      )
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to save these settings.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="workspace-heading" className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
      <h2 id="workspace-heading" className="flex items-center gap-2 text-lg font-semibold text-white">
        <Home size={19} aria-hidden="true" />
        Who Security Hub is for
      </h2>
      <p className="mt-1 max-w-2xl text-sm text-slate-400">
        This picks the checklist, the wording and what the score measures.
      </p>

      {!isOwner ? (
        <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-6 gap-y-3 text-sm">
          <dt className="text-slate-400">Set up for</dt>
          <dd className="text-white">{workspace.wording.profileLabel}</dd>
          <dt className="text-slate-400">Name</dt>
          <dd className="text-white">{workspace.displayName}</dd>
          <dd className="col-span-2 text-slate-400">Only an owner can change these.</dd>
        </dl>
      ) : (
        <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-5">
          <FormError message={error} />
          <div role="status">
            {message && (
              <p className="rounded-lg border border-emerald-400/30 bg-emerald-500/10 p-3 text-sm text-emerald-100">
                {message}
              </p>
            )}
          </div>

          <fieldset>
            <legend className="mb-3 text-sm font-medium text-slate-200">Set up for</legend>
            <div className="grid gap-3 lg:grid-cols-2">
              {PROFILE_CHOICES.map((choice) => {
                const selected = profile === choice.value
                return (
                  <label
                    key={choice.value}
                    className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 ${
                      selected ? 'border-blue-500 bg-blue-500/10' : 'border-slate-600 hover:bg-slate-800/50'
                    }`}
                  >
                    <input
                      type="radio"
                      name="workspace-profile"
                      value={choice.value}
                      checked={selected}
                      disabled={busy}
                      onChange={() => setProfile(choice.value)}
                      className="mt-1 h-4 w-4 shrink-0 accent-blue-500"
                    />
                    <span>
                      <span className="block text-sm font-medium text-white">{choice.title}</span>
                      <span className="block text-sm text-slate-400">{choice.description}</span>
                    </span>
                  </label>
                )
              })}
            </div>
          </fieldset>

          {switching && (
            <p className="rounded-lg border border-amber-400/40 bg-amber-500/10 p-3 text-sm text-amber-50">
              Switching shows the {profile === 'personal' ? 'personal' : 'business'} checklist instead, and
              your score will be worked out from it. Answers you've already given are kept: switch back
              and they return. Assets, risks and remediation actions don't change.
            </p>
          )}

          <div className="max-w-md">
            <label htmlFor="workspace-name" className="mb-2 block text-sm font-medium text-slate-200">
              Name <span className="font-normal text-slate-400">(optional)</span>
            </label>
            <input
              id="workspace-name"
              value={name}
              maxLength={120}
              disabled={busy}
              aria-describedby={nameHintId}
              placeholder={WORDING[profile].reportForPlaceholder}
              onChange={(event) => setName(event.target.value)}
              className="w-full rounded-lg border border-slate-600 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 placeholder:text-slate-500"
            />
            <p id={nameHintId} className="mt-2 text-sm text-slate-400">
              Shown at the top of every page. Leave it empty to show "{WORDING[profile].defaultName}".
            </p>
          </div>

          <button
            type="submit"
            disabled={busy || !changed}
            className="rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
          >
            {busy ? 'Saving…' : switching ? 'Switch checklist and save' : 'Save'}
          </button>
        </form>
      )}

      {workspace.profile === 'personal' && (
        <p className="mt-5 border-t border-slate-800 pt-4 text-sm text-slate-300">
          Do you have your own website or email domain?{' '}
          <button type="button" onClick={onOpenDomains} className="font-medium text-cyan-300 underline-offset-2 hover:underline">
            Open the Domain check
          </button>
          . It’s in the menu once you’ve added one.
        </p>
      )}
    </section>
  )
}
