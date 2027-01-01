import { useEffect, useId, useLayoutEffect, useState, type FormEvent, type ReactNode } from 'react'
import { ExternalLink, KeyRound, Plus } from 'lucide-react'

import { apiErrorMessage, type User } from '../services/api'
import {
  addOnlineAccount, changeOnlineAccount, getOnlineAccounts, removeOnlineAccount, type AccountDetails, type AccountsPage, type OnlineAccount,
} from '../services/onlineAccounts'
import { byUrgency, IMPORTANCE, KINDS, START_WITH, stepsFor, TWO_STEP, type Step } from '../data/onlineAccounts'
import { useLoading } from '../utils/useLoading'
import BreachAlerts from './BreachAlerts'
import LoadError from './LoadError'
import Modal from './Modal'
import PhoneLock from './PhoneLock'

const field = 'mt-1 block w-full rounded-lg border border-slate-600 bg-slate-950 px-3 py-2.5 text-sm text-slate-100'
const primary = 'inline-flex items-center justify-center gap-2 rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-60'
const secondary = 'rounded-lg border border-slate-600 px-3 py-2 text-sm font-medium text-slate-100 hover:border-cyan-400 disabled:opacity-60'
const link = 'text-sm font-medium text-cyan-300 hover:underline disabled:opacity-60'

type Filled = AccountDetails & { user_id: number | null }
const EMPTY: Filled = { kind: 'email', name: '', sign_in: null, importance: 'normal', two_step: 'unknown', recovery: 'unknown', codes_saved: 'unknown', number_lock: 'unknown', user_id: null }
const ONES_THAT_OPEN_OTHERS = ['email', 'passwords', 'apple', 'google', 'microsoft', 'bank', 'carrier']
const fresh = (kind: string): Filled => ({ ...EMPTY, kind, importance: ONES_THAT_OPEN_OTHERS.includes(kind) ? 'high' : 'normal' })

function Choose({ label, value, options, onChange, hint }: {
  label: string
  value: string
  options: [string, string][]
  onChange: (value: string) => void
  hint?: string
}) {
  const id = useId()
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium text-slate-200">{label}</label>
      <select id={id} value={value} onChange={(event) => onChange(event.target.value)} aria-describedby={hint ? `${id}-hint` : undefined} className={field}>
        {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </select>
      {hint && <p id={`${id}-hint`} className="mt-1 text-xs leading-5 text-slate-400">{hint}</p>}
    </div>
  )
}

function AccountForm({ start, editing, page, owner, onClose, onSave }: {
  start: Filled
  editing: boolean
  page: AccountsPage
  owner: boolean
  onClose: () => void
  onSave: (account: Filled) => Promise<void>
}) {
  const [account, setAccount] = useState(start)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const nameId = useId()
  const emailId = useId()
  const set = (change: Partial<Filled>) => setAccount({ ...account, ...change })
  const yesNo = (key: 'recovery' | 'codes_saved' | 'number_lock') => (value: string) => set({ [key]: value })

  async function save(event: FormEvent) {
    event.preventDefault()
    setSaving(true)
    setError('')
    try {
      await onSave({ ...account, name: account.name.trim(), sign_in: account.sign_in?.trim() || null })
    } catch (problem) {
      setError(apiErrorMessage(problem, 'It couldn’t be saved. Try again.'))
      setSaving(false)
    }
  }

  return (
    <Modal onClose={() => !saving && onClose()} error={error}>
      <form onSubmit={(event) => void save(event)} className="space-y-5 p-5">
        <div>
          <h2 className="text-lg font-semibold text-white">{editing ? 'Change this account' : 'Add an account'}</h2>
          <p className="mt-1 text-sm leading-6 text-slate-300">
            <strong className="text-white">Never type a password, PIN or code here.</strong> Security Hub only remembers how well the account is protected.
          </p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Choose label="What kind is it?" value={account.kind} options={Object.entries(KINDS).map(([key, { label }]) => [key, label])}
            onChange={(kind) => set(editing ? { kind } : { kind, importance: fresh(kind).importance })} />
          <div>
            <label htmlFor={nameId} className="block text-sm font-medium text-slate-200">Your name for it</label>
            <input id={nameId} required maxLength={80} value={account.name} placeholder={KINDS[account.kind]?.example} autoComplete="off"
              onChange={(event) => set({ name: event.target.value })} className={field} />
          </div>
          <div>
            <label htmlFor={emailId} className="block text-sm font-medium text-slate-200">Email address it uses (optional)</label>
            <input id={emailId} type="email" maxLength={254} value={account.sign_in ?? ''} autoComplete="off"
              onChange={(event) => set({ sign_in: event.target.value })} className={field} />
          </div>
          {owner && (
            <Choose label="Whose is it?" value={String(account.user_id ?? '')} options={[['', 'Nobody in particular'], ...page.people.map((person): [string, string] => [String(person.id), person.name])]}
              onChange={(id) => set({ user_id: id ? Number(id) : null })} />
          )}
          <Choose label="How much would it hurt to lose it?" value={account.importance} options={[['high', 'A lot'], ['normal', 'Some'], ['low', 'Not much']]}
            onChange={(importance) => set({ importance: importance as Filled['importance'] })} hint={KINDS[account.kind]?.why} />
          <Choose label="Is two-step sign-in on?" value={account.two_step} options={Object.entries(TWO_STEP).map(([key, { label }]) => [key, label])}
            onChange={(two_step) => set({ two_step: two_step as Filled['two_step'] })} hint="A second step after your password, such as a code on your phone." />
          <Choose label="Does it have a recovery email or phone that works?" value={account.recovery} options={[['yes', 'Yes'], ['no', 'No'], ['unknown', 'I don’t know yet']]} onChange={yesNo('recovery')} />
          <Choose label="Are its recovery codes saved somewhere safe?" value={account.codes_saved} options={[['yes', 'Yes'], ['no', 'No'], ['unknown', 'I don’t know yet']]} onChange={yesNo('codes_saved')}
            hint="Just yes or no. Keep the codes themselves somewhere else." />
          {account.kind === 'carrier' && (
            <Choose label="Is your number locked against being moved?" value={account.number_lock} options={[['yes', 'Yes, every number on the plan'], ['no', 'No'], ['unknown', 'I don’t know yet']]}
              onChange={yesNo('number_lock')} hint="We’ll show you how after you save." />
          )}
        </div>
        <div className="flex flex-col-reverse gap-3 border-t border-slate-800 pt-4 sm:flex-row sm:justify-end">
          <button type="button" disabled={saving} onClick={onClose} className={secondary}>Cancel</button>
          <button type="submit" disabled={saving} className={primary}>{saving ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

/** One thing to do, how, and the button that says it's done. */
function StepView({ step, name, children }: { step: Step; name: string; children: ReactNode }) {
  return (
    <li className="rounded-lg border border-slate-800 p-3">
      <p className="font-medium text-white">{step.title}</p>
      {step.key === 'number_lock' ? <PhoneLock name={name} /> : <ol className="mt-1 list-decimal space-y-1 pl-5 text-slate-300">{step.how.map((line) => <li key={line}>{line}</li>)}</ol>}
      {step.links.map((item) => (
        <a key={item.url} href={item.url} target="_blank" rel="noreferrer" className={`mt-2 inline-flex items-center gap-1 ${link}`}>
          {item.label} <ExternalLink size={13} aria-hidden="true" /><span className="sr-only">(opens a new tab)</span>
        </a>
      ))}
      <div className="mt-2 flex flex-wrap gap-2">{children}</div>
    </li>
  )
}

function Row({ account, whose, onEdit, onChange, onRemove }: {
  account: OnlineAccount
  whose: string | undefined
  onEdit: () => void
  onChange: (change: Parameters<typeof changeOnlineAccount>[1], said: string) => Promise<void>
  onRemove: () => Promise<void>
}) {
  const [open, setOpen] = useState(false)
  const [sure, setSure] = useState(false)
  const panel = useId()
  const name = account.name ?? 'An account'
  const steps = stepsFor(account)
  const [next] = steps
  return (
    <li className="p-4 sm:px-5">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-60">
          <h3 id={`online-account-${account.id}`} tabIndex={-1} className="font-medium text-white focus:outline-none">{name}</h3>
          {account.unreadable ? (
            <p className="text-sm text-amber-200">Its details can’t be read here, because the key they were saved with is missing.</p>
          ) : (
            <>
              <p className="text-sm text-slate-400">{[KINDS[account.kind]?.label, whose, IMPORTANCE[account.importance], account.sign_in].filter(Boolean).join(' · ')}</p>
              <p className={`mt-1 text-sm ${account.two_step === 'no' ? 'text-amber-200' : ['unknown', 'text', 'email', 'on'].includes(account.two_step) ? 'text-slate-200' : 'text-emerald-300'}`}>{TWO_STEP[account.two_step]?.short}</p>
              <p className="mt-1 text-sm text-slate-300">{next ? <>Next: {next.title}</> : 'Nothing left to do here.'}</p>
            </>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          {!account.unreadable && steps.length > 0 && (
            <button type="button" aria-expanded={open} aria-controls={panel} aria-label={`Show me how: ${name}`} onClick={() => setOpen(!open)} className={secondary}>{open ? 'Hide steps' : 'Show me how'}</button>
          )}
          {!account.unreadable && <button type="button" aria-label={`Change ${name}`} onClick={onEdit} className={link}>Change</button>}
          <button type="button" aria-label={`Remove ${name}`} onClick={() => setSure(true)} className={link}>Remove</button>
        </div>
      </div>
      {sure && (
        <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-slate-200">
          Take it off this list? The account itself isn’t touched.
          <button type="button" onClick={() => void onRemove()} className={secondary}>Yes, take it off</button>
          <button type="button" onClick={() => setSure(false)} className={link}>Keep it</button>
        </p>
      )}
      <div id={panel}>
        {open && (
          <ul className="mt-3 space-y-2 text-sm leading-6">
            {steps.map((step) => (
              <StepView key={step.key} step={step} name={name}>
                {step.key === 'two_step' || step.key === 'stronger' ? (
                  <>
                    <button type="button" className={secondary} onClick={() => void onChange({ two_step: 'app' }, `${name}: two-step sign-in with an app.`)}>On, with an app</button>
                    <button type="button" className={secondary} onClick={() => void onChange({ two_step: 'key' }, `${name}: two-step sign-in with a key or passkey.`)}>On, with a key or passkey</button>
                    {step.key === 'two_step' && <button type="button" className={secondary} onClick={() => void onChange({ two_step: 'text' }, `${name}: two-step sign-in with a text message.`)}>On, with a text message</button>}
                  </>
                ) : step.key === 'review' ? (
                  <button type="button" className={secondary} onClick={() => void onChange({ reviewed: true }, `${name}: looked at today.`)}>Still right</button>
                ) : (
                  <button type="button" className={secondary} onClick={() => void onChange({ [step.key]: 'yes' }, `${name}: saved.`)}>{step.key === 'number_lock' ? 'Every number is locked' : 'Done'}</button>
                )}
              </StepView>
            ))}
          </ul>
        )}
      </div>
    </li>
  )
}

/** Puts the focus somewhere once what was saved is on the page. An object, so the same place can be asked for twice. */
function useGoTo() {
  const [goTo, setGoTo] = useState<{ id: string } | null>(null)
  useLayoutEffect(() => {
    if (goTo) document.getElementById(goTo.id)?.focus()
  }, [goTo])
  return (id: string) => setGoTo({ id })
}

/** Which online accounts matter, and what would protect each one better. */
export default function OnlineAccounts({ user }: { user: User }) {
  const owner = user.role === 'owner'
  const loading = useLoading('Your accounts couldn’t be loaded. Try again.')
  const { attempt, loaded, failed } = loading
  const [page, setPage] = useState<AccountsPage | null>(null)
  const [form, setForm] = useState<{ start: Filled; id: number | null } | null>(null)
  const [said, setSaid] = useState('')
  const [error, setError] = useState('')
  const focus = useGoTo()
  const people = new Map(page?.people.map((person) => [person.id, person.name]))

  useEffect(() => {
    let current = true
    getOnlineAccounts().then((answer) => {
      if (!current) return
      setPage(answer)
      loaded()
    }, (problem) => current && failed(problem))
    return () => {
      current = false
    }
  }, [attempt, loaded, failed])

  const put = (saved: OnlineAccount) => setPage((now) => now && {
    ...now, accounts: now.accounts.some((item) => item.id === saved.id) ? now.accounts.map((item) => (item.id === saved.id ? saved : item)) : [...now.accounts, saved],
  })

  async function trying(work: () => Promise<void>) {
    setError('')
    try {
      await work()
    } catch (problem) {
      setError(apiErrorMessage(problem, 'That couldn’t be saved. Try again.'))
    }
  }

  const start = (kind: string) => setForm({ start: { ...fresh(kind), user_id: user.id }, id: null })
  const accounts = byUrgency(page?.accounts ?? [])
  const without = accounts.filter((account) => account.two_step === 'no').length
  const unchecked = accounts.filter((account) => account.two_step === 'unknown').length
  const missing = START_WITH.filter((kind) => !accounts.some((account) => account.kind === kind))

  return (
    <div className="space-y-6 wrap-anywhere">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h1 id="online-accounts-heading" tabIndex={-1} className="text-2xl font-bold text-white focus:outline-none">Online accounts</h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">
            A break-in often starts with an account, not a device. List the ones that matter, and protect them one at a time.
            {' '}{owner ? 'You see everyone’s, because you’re an owner. Others see only their own.' : 'You see only your own. Owners here see them too.'}
          </p>
        </div>
        {page && <button type="button" onClick={() => start('email')} className={`shrink-0 ${primary}`}><Plus size={17} aria-hidden="true" /> Add an account</button>}
      </section>

      <LoadError loading={loading} />
      {error && <p role="alert" className="rounded-lg border border-red-400/40 bg-red-500/10 p-3 text-sm text-red-200">{error}</p>}
      <p role="status" className={said ? 'rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-sm text-emerald-200' : 'sr-only'}>{said}</p>
      {!page && !loading.error && <p className="py-16 text-center text-sm text-slate-400">Loading your accounts…</p>}

      {page && missing.length > 0 && (
        <section aria-labelledby="accounts-start" className="rounded-xl border border-slate-800 bg-[#0d1524] p-5">
          <h2 id="accounts-start" className="flex items-center gap-2 font-semibold text-white"><KeyRound size={18} className="text-cyan-300" aria-hidden="true" /> {accounts.length ? 'Not on your list yet' : 'Start with the ones that open all the others'}</h2>
          <ul className="mt-3 space-y-3">
            {missing.map((kind) => (
              <li key={kind} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 text-sm text-slate-300">
                <span className="min-w-0 flex-1 basis-60"><strong className="text-white">{KINDS[kind].label}.</strong> {KINDS[kind].why}</span>
                <button type="button" onClick={() => start(kind)} aria-label={`Add ${KINDS[kind].label}`} className={secondary}>Add</button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {accounts.length > 0 && (
        <section aria-labelledby="accounts-list">
          <h2 id="accounts-list" className="text-lg font-semibold text-white">{accounts.length} {accounts.length === 1 ? 'account' : 'accounts'}</h2>
          <p className="mt-1 text-sm text-slate-400">
            {without ? `${without} without two-step sign-in. ` : ''}{unchecked ? `${unchecked} not checked yet. ` : ''}{accounts.every((account) => !['no', 'unknown', null].includes(account.two_step)) ? 'All with two-step sign-in. ' : ''}What needs you most comes first.
          </p>
          <ul className="mt-3 divide-y divide-slate-800 rounded-xl border border-slate-800 bg-[#0d1524]">
            {accounts.map((account) => (
              <Row
                key={account.id}
                account={account}
                whose={owner && account.user_id !== user.id ? people.get(account.user_id ?? 0) : undefined}
                onEdit={() => setForm({ start: account, id: account.id })}
                onChange={(change, text) => trying(async () => {
                  put(await changeOnlineAccount(account.id, change))
                  setSaid(text)
                  focus(`online-account-${account.id}`)
                })}
                onRemove={() => trying(async () => {
                  await removeOnlineAccount(account.id)
                  setPage((now) => now && { ...now, accounts: now.accounts.filter((item) => item.id !== account.id) })
                  setSaid(`${account.name ?? 'It'} is off the list.`)
                  focus('online-accounts-heading')
                })}
              />
            ))}
          </ul>
        </section>
      )}

      <BreachAlerts email={user.email} />

      {page && (
        <p className="max-w-2xl text-xs leading-5 text-slate-400">
          Security Hub never signs in to these accounts and can’t see what’s in them. Everything here is what you said. It’s stored encrypted, and the
          audit log only says that an account was added, changed or taken off, never which.
        </p>
      )}

      {page && (
        <p className="max-w-2xl text-xs leading-5 text-slate-400">
          Once two-step sign-in is answered for three accounts, they count for up to 10 points in the security score. Everyone here sees those
          points, but not which accounts they come from. What you haven’t checked yet never costs points.
        </p>
      )}

      {form && page && (
        <AccountForm
          start={form.start}
          editing={form.id !== null}
          page={page}
          owner={owner}
          onClose={() => setForm(null)}
          onSave={async ({ kind, name, sign_in, importance, two_step, recovery, codes_saved, number_lock, user_id }) => {
            const details = { kind, name, sign_in, importance, two_step, recovery, codes_saved, number_lock, user_id }
            const saved = form.id === null ? await addOnlineAccount(details) : await changeOnlineAccount(form.id, details)
            put(saved)
            setForm(null)
            setSaid(form.id === null ? `${name} is on your list.` : `${name}: saved.`)
            focus(`online-account-${saved.id}`)
          }}
        />
      )}
    </div>
  )
}
