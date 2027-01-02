import { useId, useState, type FormEvent } from 'react'
import { Home } from 'lucide-react'

import { apiErrorMessage, updateWorkspace, type User, type WorkspaceSettings as Settings } from '../services/api'
import { PROFILE_CHOICES, WORDING, useWorkspace, type WorkspaceProfile } from '../workspace'
import { countryName } from '../utils/country'
import CountryField from './CountryField'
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
  const [country, setCountry] = useState(workspace.country)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const nameHintId = useId()
  const isOwner = user.role === 'owner'

  const switching = profile !== workspace.profile
  const changed = switching || name.trim() !== (workspace.name ?? '') || country !== workspace.country

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!changed) return

    try {
      setBusy(true)
      setError('')
      setMessage('')
      const saved = await updateWorkspace({ profile, name: name.trim() || null, country })
      onChange(saved)
      setName(saved.name ?? '')
      setMessage(
        switching
          ? `Switched to the ${saved.profile === 'personal' ? 'personal' : 'business'} checklist. Your score and next steps now follow it.`
          : 'Saved.',
      )
    } catch (err) {
      setError(apiErrorMessage(err, 'We couldn’t save these settings.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="workspace-heading" className="card p-5 sm:p-6">
      <h2 id="workspace-heading" className="flex items-center gap-2 text-lg font-semibold text-ink">
        <Home size={19} aria-hidden="true" />
        Who Security Hub is for
      </h2>
      <p className="mt-1 max-w-2xl text-sm text-quiet">
        This picks the checklist, the wording and what the score measures.
      </p>

      {!isOwner ? (
        <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-6 gap-y-3 text-sm">
          <dt className="text-quiet">Set up for</dt>
          <dd className="text-ink">{workspace.wording.profileLabel}</dd>
          <dt className="text-quiet">Name</dt>
          <dd className="text-ink">{workspace.displayName}</dd>
          <dt className="text-quiet">Country</dt>
          <dd className="text-ink">{workspace.country ? countryName(workspace.country) : 'Not filled in'}</dd>
          <dd className="col-span-2 text-quiet">Only an owner can change these.</dd>
        </dl>
      ) : (
        <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-5">
          <FormError message={error} />
          <div role="status">
            {message && (
              <p className="rounded-lg border border-good-line bg-good-soft p-3 text-sm text-ink">
                {message}
              </p>
            )}
          </div>

          <fieldset>
            <legend className="mb-3 text-sm font-medium text-ink">Set up for</legend>
            <div className="grid gap-3 lg:grid-cols-2">
              {PROFILE_CHOICES.map((choice) => {
                const selected = profile === choice.value
                return (
                  <label
                    key={choice.value}
                    className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 ${
                      selected ? 'border-accent-line bg-accent-soft' : 'border-line-strong hover:bg-raised'
                    }`}
                  >
                    <input
                      type="radio"
                      name="workspace-profile"
                      value={choice.value}
                      checked={selected}
                      disabled={busy}
                      onChange={() => setProfile(choice.value)}
                      className="mt-1 h-4 w-4 shrink-0 accent-accent"
                    />
                    <span>
                      <span className="block text-sm font-medium text-ink">{choice.title}</span>
                      <span className="block text-sm text-quiet">{choice.description}</span>
                    </span>
                  </label>
                )
              })}
            </div>
          </fieldset>

          {switching && (
            <p className="rounded-lg border border-warn-line bg-warn-soft p-3 text-sm text-ink">
              Switching shows the {profile === 'personal' ? 'personal' : 'business'} checklist instead, and
              your score will be worked out from it. Answers you've already given are kept: switch back
              and they return. Your devices, risks and tasks don’t change.
            </p>
          )}

          <div className="max-w-md">
            <label htmlFor="workspace-name" className="mb-2 block text-sm font-medium text-ink">
              Name <span className="font-normal text-quiet">(optional)</span>
            </label>
            <input
              id="workspace-name"
              value={name}
              maxLength={120}
              disabled={busy}
              aria-describedby={nameHintId}
              placeholder={WORDING[profile].reportForPlaceholder}
              onChange={(event) => setName(event.target.value)}
              className="w-full field px-3 py-2.5 text-sm text-ink placeholder:text-quiet"
            />
            <p id={nameHintId} className="mt-2 text-sm text-quiet">
              Shown at the top of every page. Leave it empty to show "{WORDING[profile].defaultName}".
            </p>
          </div>

          <CountryField value={country} onChange={setCountry} disabled={busy} />

          <button
            type="submit"
            disabled={busy || !changed}
            className="btn btn-quiet"
          >
            {busy ? 'Saving…' : switching ? 'Switch checklist and save' : 'Save'}
          </button>
        </form>
      )}

      {workspace.profile === 'personal' && (
        <p className="mt-5 border-t border-line pt-4 text-sm text-body">
          Do you have your own website or email domain?{' '}
          <button type="button" onClick={onOpenDomains} className="font-medium text-link underline-offset-2 hover:underline">
            Open the Domain check
          </button>
          . It’s in the menu once you’ve added one.
        </p>
      )}
    </section>
  )
}
