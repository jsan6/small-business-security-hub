import { useEffect, useState, type FormEvent } from 'react'
import { KeyRound, Link2, RefreshCw, UserPlus, Users } from 'lucide-react'

import {
  apiErrorMessage,
  cancelInvite,
  changeMyName,
  createInvite,
  createUser,
  deleteUser,
  disableMemberTwoStep,
  getInvites,
  getUsers,
  inviteLink,
  resetUserPassword,
  updateUser,
  type Invite,
  type User,
  type UserRole,
  type WorkspaceSettings as WorkspaceSettingsData,
} from '../services/api'

import CopyButton from './CopyButton'
import { ChangePasswordForm } from './auth/AuthScreens'
import Backups, { HostedBackupsNote } from './Backups'
import DeleteWorkspace from './DeleteWorkspace'
import EmailAddress from './EmailAddress'
import FamilyHelper from './FamilyHelper'
import SignOutOthers from './SignOutOthers'
import TwoStepSettings from './TwoStepSettings'
import WhoSeesWhat from './WhoSeesWhat'
import EmailSummary from './EmailSummary'
import WorkspaceSettings from './WorkspaceSettings'
import { RecentSignIns } from './SignIns'
import { CodeField, FormError, TextField } from './auth/fields'
import { PASSWORD_MIN_LENGTH, generateTemporaryPassword } from '../utils/passwords'
import LoadError from './LoadError'
import { useLoading } from '../utils/useLoading'
import { useWorkspace } from '../workspace'

const ROLE_LABELS: Record<UserRole, string> = {
  owner: 'Owner',
  member: 'Member',
}

function formatDateTime(value: string | null) {
  if (!value) return 'Never'
  return new Date(value).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
}

/** Shows a temporary password once, with a copy button. */
function TemporaryPasswordNotice({
  name,
  password,
  onDismiss,
}: {
  name: string
  password: string
  onDismiss: () => void
}) {

  return (
    <div role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-500/10 p-4 text-sm text-emerald-50">
      <p>
        Share this temporary password with {name}. They'll choose their own
        password the first time they sign in. It won't be shown again.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <code className="rounded-md bg-slate-950 px-3 py-2 font-mono text-base tracking-wide text-white">
          {password}
        </code>
        <CopyButton text={password} label="Copy" className="inline-flex items-center gap-2 rounded-lg border border-emerald-300/40 px-3 py-2 font-medium hover:bg-emerald-500/10" />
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

// -----------------------------------------
// People (owners only)
// -----------------------------------------

function RoleChoice({ name, role, onChange }: { name: string; role: UserRole; onChange: (role: UserRole) => void }) {
  return (
    <fieldset>
      <legend className="mb-2 text-sm font-medium text-slate-200">Role</legend>
      <div className="grid gap-2 sm:grid-cols-2">
        {(['member', 'owner'] as UserRole[]).map((value) => (
          <label
            key={value}
            className={`flex cursor-pointer gap-3 rounded-lg border p-3 ${
              role === value ? 'border-blue-400 bg-blue-500/10' : 'border-slate-600'
            }`}
          >
            <input
              type="radio"
              name={name}
              value={value}
              checked={role === value}
              onChange={() => onChange(value)}
              className="mt-1 accent-blue-500"
            />
            <span>
              <span className="block text-sm font-medium text-white">{ROLE_LABELS[value]}</span>
              <span className="block text-sm text-slate-400">
                {value === 'member'
                  ? 'Sees and changes what you share, but not your network, other people’s accounts or backups.'
                  : 'Also manages people and their access.'}
              </span>
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

/** Shows a new invite link once, with a copy button. */
function InviteLinkNotice({ invite, onDismiss }: { invite: Invite & { token: string }; onDismiss: () => void }) {
  const link = inviteLink(invite.token)

  return (
    <div role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-500/10 p-4 text-sm text-emerald-50">
      <p>
        Send this link to {invite.label || 'the person you’re inviting'}, by text or chat. It works once,
        for 7 days, and makes them {invite.role === 'owner' ? 'an owner' : 'a member'}. It won't be shown
        again, so copy it now.
      </p>
      <code className="mt-3 block break-all rounded-md bg-slate-950 px-3 py-2 font-mono text-sm text-white">
        {link}
      </code>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <CopyButton text={link} label="Copy link" className="inline-flex items-center gap-2 rounded-lg border border-emerald-300/40 px-3 py-2 font-medium hover:bg-emerald-500/10" />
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

function InviteForm({
  onCreated,
  onCancel,
}: {
  onCreated: (invite: Invite & { token: string }) => void
  onCancel: () => void
}) {
  const [role, setRole] = useState<UserRole>('member')
  const [label, setLabel] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    try {
      setBusy(true)
      setError('')
      onCreated(await createInvite({ role, label: label.trim() || undefined }))
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to create an invite link.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      noValidate
      aria-labelledby="invite-heading"
      className="space-y-5 rounded-xl border border-slate-700 bg-slate-950/40 p-5"
    >
      <div>
        <h3 id="invite-heading" className="font-semibold text-white">
          Invite someone with a link
        </h3>
        <p className="mt-1 text-sm text-slate-400">
          They open the link, choose their own password and join. No password passes between you.
        </p>
      </div>

      <FormError message={error} />

      <TextField
        label="Who is it for? (optional)"
        maxLength={120}
        autoComplete="off"
        autoFocus
        hint="Helps you tell open invites apart. Only owners see it."
        value={label}
        onChange={(event) => setLabel(event.target.value)}
      />

      <RoleChoice name="invite-role" role={role} onChange={setRole} />

      <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
        <button
          type="button"
          onClick={onCancel}
          className="rounded-lg border border-slate-600 px-5 py-2.5 text-sm font-medium text-slate-200 hover:bg-slate-800"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={busy}
          className="rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
        >
          {busy ? 'Creating…' : 'Create invite link'}
        </button>
      </div>
    </form>
  )
}

function AddPersonForm({
  onCreated,
  onCancel,
}: {
  onCreated: (user: User, temporaryPassword: string) => void
  onCancel: () => void
}) {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<UserRole>('member')
  const [password, setPassword] = useState(() => generateTemporaryPassword())
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (password.length < PASSWORD_MIN_LENGTH) {
      setError(`The temporary password needs at least ${PASSWORD_MIN_LENGTH} characters.`)
      return
    }

    try {
      setBusy(true)
      setError('')
      const user = await createUser({
        name: name.trim(),
        email: email.trim(),
        role,
        temporary_password: password,
      })
      onCreated(user, password)
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to add this person.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      noValidate
      aria-labelledby="add-person-heading"
      className="space-y-5 rounded-xl border border-slate-700 bg-slate-950/40 p-5"
    >
      <h3 id="add-person-heading" className="font-semibold text-white">
        Add a person
      </h3>

      <FormError message={error} />

      <div className="grid gap-5 sm:grid-cols-2">
        <TextField
          label="Name"
          required
          maxLength={120}
          autoComplete="off"
          autoFocus
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <TextField
          label="Email"
          type="email"
          required
          maxLength={254}
          autoComplete="off"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
      </div>

      <RoleChoice name="role" role={role} onChange={setRole} />

      <div>
        <TextField
          label="Temporary password"
          required
          autoComplete="off"
          spellCheck={false}
          className="w-full rounded-lg border border-slate-600 bg-slate-950 px-4 py-3 font-mono text-base text-white outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-400/40"
          hint="They'll be asked to replace it the first time they sign in."
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <button
          type="button"
          onClick={() => setPassword(generateTemporaryPassword())}
          className="mt-2 inline-flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm font-medium text-blue-300 hover:bg-slate-800"
        >
          <RefreshCw size={14} aria-hidden="true" />
          Generate a new one
        </button>
      </div>

      <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
        <button
          type="button"
          onClick={onCancel}
          className="rounded-lg border border-slate-600 px-5 py-2.5 text-sm font-medium text-slate-200 hover:bg-slate-800"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={busy}
          className="rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
        >
          {busy ? 'Adding…' : 'Add person'}
        </button>
      </div>
    </form>
  )
}

/** Change a name in place: your own, or as an owner, someone else's. */
function NameForm({ name, label, onSave, onCancel }: {
  name: string
  label: string
  onSave: (name: string) => Promise<void>
  onCancel: () => void
}) {
  const [value, setValue] = useState(name)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!value.trim()) return setError('Enter a name.')
    try {
      setBusy(true)
      setError('')
      await onSave(value.trim())
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to save the name. Try again.'))
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-3" noValidate>
      <FormError message={error} />
      <TextField label={label} maxLength={120} autoComplete="off" autoFocus value={value}
        onChange={(event) => setValue(event.target.value)} />
      <div className="flex flex-wrap gap-2">
        <button type="submit" disabled={busy} className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60">
          {busy ? 'Saving…' : 'Save name'}
        </button>
        <button type="button" onClick={onCancel} className="rounded-lg border border-slate-600 px-4 py-2 text-sm text-slate-200 hover:bg-slate-800">
          Cancel
        </button>
      </div>
    </form>
  )
}

/** An owner's own code, to turn off two-step for someone who has lost theirs. */
function TurnOffTwoStepForm({ user, onDone, onCancel }: {
  user: User
  onDone: (updated: User) => void
  onCancel: () => void
}) {
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      setBusy(true)
      setError('')
      onDone(await disableMemberTwoStep(user.id, code.trim()))
    } catch (err) {
      setError(apiErrorMessage(err, 'Unable to turn off two-step sign-in. Try again.'))
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4 rounded-lg border border-amber-400/30 bg-amber-500/10 p-4" noValidate>
      <p className="text-sm leading-6 text-amber-50">
        <strong>Turn off two-step sign-in for {user.name}?</strong> Do this only if they’ve lost their phone and their
        recovery codes. They’ll be signed out, and can sign in with their password and turn it on again.
      </p>
      <FormError message={error} />
      <CodeField
        label="Your own two-step code"
        hint={`The 6-digit code from your authenticator app, or one of your recovery codes. Not ${user.name}’s.`}
        autoFocus
        required
        value={code}
        onChange={(event) => setCode(event.target.value)}
      />
      <div className="flex flex-wrap gap-2">
        <button type="submit" disabled={busy || !code.trim()} className="rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-700 disabled:opacity-60">
          {busy ? 'Checking…' : 'Turn off two-step'}
        </button>
        <button type="button" onClick={onCancel} className="rounded-lg border border-slate-600 px-4 py-2 text-sm text-slate-200 hover:bg-slate-800">
          Cancel
        </button>
      </div>
    </form>
  )
}

function People({ currentUser, onUserChange }: { currentUser: User; onUserChange: (user: User) => void }) {
  const { say } = useWorkspace()
  const [users, setUsers] = useState<User[]>([])
  const loading = useLoading('Unable to load people.')
  const { attempt, loaded, failed } = loading
  const [error, setError] = useState('')
  /** What just happened, for a screen reader: the list shows it, too. */
  const [said, setSaid] = useState('')
  const [adding, setAdding] = useState(false)
  const [shared, setShared] = useState<{ name: string; password: string } | null>(null)
  const [inviting, setInviting] = useState(false)
  const [invites, setInvites] = useState<Invite[]>([])
  const [newInvite, setNewInvite] = useState<(Invite & { token: string }) | null>(null)
  // The one form open under a person's name.
  const [open, setOpen] = useState<{ id: number; form: 'name' | 'two-step' } | null>(null)

  useEffect(() => {
    let ignore = false

    Promise.all([getUsers(), getInvites()])
      .then(([people, open]) => {
        if (ignore) return
        setUsers(people)
        setInvites(open)
        loaded()
      })
      .catch((err) => {
        if (!ignore) failed(err)
      })

    return () => {
      ignore = true
    }
  }, [attempt, loaded, failed])

  function startInvite() {
    setShared(null)
    setNewInvite(null)
    setAdding(false)
    setInviting(true)
  }

  function revokeInvite(invite: Invite) {
    if (!window.confirm(`Cancel the invite${invite.label ? ` for ${invite.label}` : ''}? Its link will stop working.`)) {
      return
    }

    void run(async () => {
      await cancelInvite(invite.id)
      setInvites((current) => current.filter((item) => item.id !== invite.id))
      if (newInvite?.id === invite.id) setNewInvite(null)
    }, 'Unable to cancel the invite.', 'The invite is cancelled.')
  }

  function replace(updated: User) {
    setUsers((current) => current.map((user) => (user.id === updated.id ? updated : user)))
  }

  async function run(action: () => Promise<void>, fallback: string, then = '') {
    try {
      setError('')
      setSaid('')
      await action()
      setSaid(then)
    } catch (err) {
      setError(apiErrorMessage(err, fallback))
    }
  }

  function changeRole(user: User, role: UserRole) {
    void run(async () => replace(await updateUser(user.id, { role })), 'Unable to change the role.', `${user.name} is ${role === 'owner' ? 'an owner' : 'a member'} now.`)
  }

  function toggleActive(user: User) {
    if (
      user.is_active &&
      !window.confirm(`Deactivate ${user.name}? They'll be signed out and can't sign in until you reactivate them.`)
    ) {
      return
    }

    void run(
      async () => replace(await updateUser(user.id, { is_active: !user.is_active })),
      'Unable to update this person.',
      user.is_active ? `${user.name} is deactivated and signed out.` : `${user.name} can sign in again.`,
    )
  }

  function resetPassword(user: User) {
    if (!window.confirm(`Reset ${user.name}'s password? They'll be signed out and given a temporary password.`)) {
      return
    }

    const password = generateTemporaryPassword()

    void run(async () => {
      replace(await resetUserPassword(user.id, password))
      setShared({ name: user.name, password })
    }, 'Unable to reset the password.')
  }

  function turnOffTwoStep(user: User) {
    if (!currentUser.two_step_enabled_at) {
      setError('Turn on two-step sign-in for yourself first. After 3 days you can turn it off for someone else, with your own code.')
      return
    }
    setError('')
    setOpen({ id: user.id, form: 'two-step' })
  }

  function remove(user: User) {
    if (!window.confirm(`Remove ${user.name}'s account? This can't be undone. Records they created stay.`)) {
      return
    }

    void run(async () => {
      await deleteUser(user.id)
      setUsers((current) => current.filter((item) => item.id !== user.id))
    }, 'Unable to remove this person.', `${user.name} is removed.`)
  }

  return (
    <section aria-labelledby="people-heading" className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 id="people-heading" className="flex items-center gap-2 text-lg font-semibold text-white">
            <Users size={19} aria-hidden="true" />
            People
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            Everyone here can see and change what you share: {say('the inventory, assessments, risks and remediation', 'things you own, the checklist, risks and to-dos')}.
            Online accounts are different: each person sees their own, and owners see all of them. Only owners can manage people.
          </p>
        </div>

        {loading.ready && !adding && !inviting && (
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={startInvite}
              className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700"
            >
              <Link2 size={16} aria-hidden="true" />
              Invite with a link
            </button>
            <button
              type="button"
              onClick={() => {
                setShared(null)
                setNewInvite(null)
                setAdding(true)
              }}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-200 hover:bg-slate-800"
            >
              <UserPlus size={16} aria-hidden="true" />
              Add with a temporary password
            </button>
          </div>
        )}
      </div>

      <p role="status" className="sr-only">{said}</p>
      <div className="mt-5 space-y-5">
        <FormError message={error} />
        <LoadError loading={loading} />

        {shared && (
          <TemporaryPasswordNotice
            name={shared.name}
            password={shared.password}
            onDismiss={() => setShared(null)}
          />
        )}

        {newInvite && <InviteLinkNotice invite={newInvite} onDismiss={() => setNewInvite(null)} />}

        {inviting && (
          <InviteForm
            onCancel={() => setInviting(false)}
            onCreated={(invite) => {
              setInvites((current) => [invite, ...current])
              setInviting(false)
              setNewInvite(invite)
            }}
          />
        )}

        {invites.length > 0 && (
          <div>
            <h3 className="text-sm font-semibold text-white">Open invites</h3>
            <ul className="mt-2 divide-y divide-slate-800 rounded-lg border border-slate-800">
              {invites.map((invite) => (
                <li key={invite.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
                  <div className="min-w-0 flex-1">
                    <p className="font-medium text-white">{invite.label || `Invite for ${invite.role === 'owner' ? 'an owner' : 'a member'}`}</p>
                    <p className="mt-1 text-xs text-slate-400">
                      {ROLE_LABELS[invite.role]}
                      {invite.created_by ? ` · from ${invite.created_by}` : ''} · works until{' '}
                      {formatDateTime(invite.expires_at)}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => revokeInvite(invite)}
                    aria-label={`Cancel the invite${invite.label ? ` for ${invite.label}` : ''}`}
                    className="self-start rounded-lg px-3 py-2 text-sm text-red-300 hover:bg-red-500/10 sm:self-auto"
                  >
                    Cancel invite
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        {adding && (
          <AddPersonForm
            onCancel={() => setAdding(false)}
            onCreated={(user, password) => {
              setUsers((current) => [...current, user])
              setAdding(false)
              setShared({ name: user.name, password })
            }}
          />
        )}

        {!loading.ready ? (
          !loading.error && <p role="status" className="text-sm text-slate-400">Loading people…</p>
        ) : (
          <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800">
            {users.map((listed) => {
              const isMe = listed.id === currentUser.id
              // Your own name can also be changed further up the page.
              const user = isMe ? { ...listed, name: currentUser.name } : listed

              return (
                <li key={user.id} className="space-y-4 p-4">
                  <div className="flex flex-col gap-4 lg:flex-row lg:items-center">
                  <div className="min-w-0 flex-1">
                    <p className="font-medium text-white">
                      {user.name}
                      {isMe && <span className="ml-2 text-sm font-normal text-slate-400">(you)</span>}
                    </p>
                    <p className="break-all text-sm text-slate-300">{user.email}</p>
                    {user.email_unconfirmed && (
                      <p className="text-xs text-amber-200">Not confirmed yet: {isMe ? 'you can do that higher on this page' : 'we don’t know that this address is really theirs'}.</p>
                    )}
                    <p className="mt-1 text-xs text-slate-400">
                      {!user.is_active
                        ? 'Deactivated'
                        : user.must_change_password
                          ? 'Waiting to choose their password'
                          : `Last sign-in: ${formatDateTime(user.last_login_at)}`}
                      {' · '}
                      {user.two_step_enabled_at ? (
                        <span className="text-emerald-300">Two-step on</span>
                      ) : (
                        <span>Two-step off</span>
                      )}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <label className="sr-only" htmlFor={`role-${user.id}`}>
                      Role for {user.name}
                    </label>
                    <select
                      id={`role-${user.id}`}
                      value={user.role}
                      disabled={isMe}
                      onChange={(event) => changeRole(user, event.target.value as UserRole)}
                      className="rounded-lg border border-slate-600 bg-slate-950 px-3 py-2 text-sm text-slate-100 disabled:opacity-60"
                    >
                      <option value="member">Member</option>
                      <option value="owner">Owner</option>
                    </select>

                    <button
                      type="button"
                      onClick={() => setOpen({ id: user.id, form: 'name' })}
                      aria-label={`Change the name of ${user.name}`}
                      className="rounded-lg border border-slate-600 px-3 py-2 text-sm text-slate-200 hover:bg-slate-800"
                    >
                      Rename
                    </button>

                    {!isMe && (
                      <>
                        <button
                          type="button"
                          onClick={() => resetPassword(user)}
                          aria-label={`Reset password for ${user.name}`}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-600 px-3 py-2 text-sm text-slate-200 hover:bg-slate-800"
                        >
                          <KeyRound size={14} aria-hidden="true" />
                          Reset password
                        </button>
                        {user.two_step_enabled_at && (
                          <button
                            type="button"
                            onClick={() => turnOffTwoStep(user)}
                            aria-label={`Turn off two-step sign-in for ${user.name}`}
                            className="rounded-lg border border-slate-600 px-3 py-2 text-sm text-slate-200 hover:bg-slate-800"
                          >
                            Turn off two-step
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => toggleActive(user)}
                          aria-label={`${user.is_active ? 'Deactivate' : 'Reactivate'} ${user.name}`}
                          className="rounded-lg border border-slate-600 px-3 py-2 text-sm text-slate-200 hover:bg-slate-800"
                        >
                          {user.is_active ? 'Deactivate' : 'Reactivate'}
                        </button>
                        <button
                          type="button"
                          onClick={() => remove(user)}
                          aria-label={`Remove ${user.name}`}
                          className="rounded-lg px-3 py-2 text-sm text-red-300 hover:bg-red-500/10"
                        >
                          Remove
                        </button>
                      </>
                    )}
                  </div>
                  </div>

                  {open?.id === user.id && open.form === 'name' && (
                    <NameForm
                      name={user.name}
                      label={isMe ? 'Your name' : `New name for ${user.name}`}
                      onCancel={() => setOpen(null)}
                      onSave={async (name) => {
                        const updated = await updateUser(user.id, { name })
                        replace(updated)
                        setOpen(null)
                        if (isMe) onUserChange({ ...currentUser, name: updated.name })
                      }}
                    />
                  )}
                  {open?.id === user.id && open.form === 'two-step' && (
                    <TurnOffTwoStepForm
                      user={user}
                      onCancel={() => setOpen(null)}
                      onDone={(updated) => {
                        replace(updated)
                        setOpen(null)
                      }}
                    />
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </section>
  )
}

// -----------------------------------------
// Page
// -----------------------------------------

export default function Account({
  user,
  onUserChange,
  onWorkspaceChange,
  onOpenDomains,
}: {
  user: User
  onUserChange: (user: User) => void
  onWorkspaceChange: (settings: WorkspaceSettingsData) => void
  onOpenDomains: () => void
}) {
  const [passwordChanged, setPasswordChanged] = useState(false)
  const [naming, setNaming] = useState(false)

  return (
    <div className="space-y-8 text-slate-100">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight text-white">Account</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">
          Your sign-in details{user.role === 'owner' ? ', the people who can use this workspace, and backups' : ''}.
        </p>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1fr_1fr]">
        <section aria-labelledby="profile-heading" className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
          <h2 id="profile-heading" className="text-lg font-semibold text-white">Your account</h2>
          <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-6 gap-y-3 text-sm">
            <dt className="text-slate-400">Name</dt>
            <dd className="text-white">
              {naming ? (
                <NameForm
                  name={user.name}
                  label="Your name"
                  onCancel={() => setNaming(false)}
                  onSave={async (name) => {
                    onUserChange({ ...user, name: (await changeMyName(name)).name })
                    setNaming(false)
                  }}
                />
              ) : (
                <>
                  {user.name}{' '}
                  <button type="button" onClick={() => setNaming(true)} aria-label="Change your name" className="ml-2 text-cyan-300 hover:underline">
                    Change
                  </button>
                </>
              )}
            </dd>
            <dt className="text-slate-400">Email</dt>
            <dd className="break-all text-white">{user.email}</dd>
            <dt className="text-slate-400">Role</dt>
            <dd className="text-white">{ROLE_LABELS[user.role]}</dd>
            <dt className="text-slate-400">Last sign-in</dt>
            <dd className="text-white">{formatDateTime(user.last_login_at)}</dd>
          </dl>
        </section>

        <section aria-labelledby="password-heading" className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6">
          <h2 id="password-heading" tabIndex={-1} className="scroll-mt-24 text-lg font-semibold text-white">Change password</h2>
          <p className="mt-1 text-sm text-slate-400">
            Changing your password signs you out on other devices.
          </p>
          <div className="mt-5 space-y-4">
            {passwordChanged && (
              <p role="status" className="rounded-lg border border-emerald-400/30 bg-emerald-500/10 p-3 text-sm text-emerald-100">
                Password changed. You've been signed out everywhere else.
              </p>
            )}
            <ChangePasswordForm
              user={user}
              onDone={(updated) => {
                setPasswordChanged(true)
                onUserChange(updated)
              }}
            />
          </div>
        </section>
      </div>

      <TwoStepSettings user={user} onUserChange={onUserChange} />

      <EmailAddress user={user} onUserChange={onUserChange} />

      <div className="space-y-4">
        <RecentSignIns />
        <SignOutOthers />
      </div>

      <EmailSummary user={user} />

      <WorkspaceSettings user={user} onChange={onWorkspaceChange} onOpenDomains={onOpenDomains} />

      {user.role === 'owner' && <People currentUser={user} onUserChange={onUserChange} />}

      <WhoSeesWhat user={user} />

      <FamilyHelper user={user} />

      {user.role === 'owner' && (user.server_hosted ? <HostedBackupsNote /> : <Backups twoStep={Boolean(user.two_step_enabled_at)} />)}

      <DeleteWorkspace user={user} />
    </div>
  )
}
