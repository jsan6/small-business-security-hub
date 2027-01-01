import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  HelpCircle,
  Pencil,
  Plus,
  Smartphone,
  Tablet,
  Trash2,
  X,
  XCircle,
} from 'lucide-react'

import {
  addMobileDevice,
  apiErrorMessage,
  getMobileChecks,
  getMobileDevices,
  getUsers,
  removeMobileDevice,
  recordUsage,
  saveMobileCheck,
  updateMobileDevice,
  type MobileAnswer,
  type MobileCheckDefinition,
  type MobileDevice,
  type MobileKind,
  type User,
} from '../services/api'
import { FormError } from './auth/fields'
import LoadError from './LoadError'
import PhoneLock from './PhoneLock'
import { numbersLocked } from '../data/phoneCompanies'
import { getOnlineAccounts } from '../services/onlineAccounts'
import { useLoading } from '../utils/useLoading'
import { BackToOneLine, PassingDevice } from './PassingDevice'
import { hasWords } from '../utils/find'
import { isHandheld, thisDevice, type DeviceStart } from '../utils/thisDevice'
import Find from './network/Find'

const card = 'rounded-xl border border-slate-800 bg-[#0d1524] p-5'
const inputClass =
  'w-full rounded-lg border border-slate-600 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 placeholder:text-slate-500'
const primaryButton =
  'inline-flex items-center justify-center gap-2 rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:cursor-not-allowed disabled:opacity-60'
const secondaryButton =
  'inline-flex items-center justify-center gap-2 rounded-lg border border-slate-600 px-4 py-2.5 text-sm font-medium text-slate-100 hover:border-cyan-400 disabled:cursor-not-allowed disabled:opacity-60'

const KIND_LABELS: Record<MobileKind, string> = { iphone: 'iPhone', ipad: 'iPad', android: 'Android' }
const ANSWER_LABELS: Record<MobileAnswer, string> = { done: 'Done', not_yet: 'Not yet', not_sure: 'Not sure' }

type Definitions = Record<MobileKind, MobileCheckDefinition[]>

function longDate(iso: string) {
  return new Date(iso).toLocaleDateString(undefined, { dateStyle: 'medium' })
}

function KindIcon({ kind }: { kind: MobileKind }) {
  const Icon = kind === 'ipad' ? Tablet : Smartphone
  return <Icon size={18} className="shrink-0 text-cyan-300" aria-hidden="true" />
}

// -----------------------------------------
// The step-by-step check
// -----------------------------------------

export function CheckWalkthrough({
  device,
  checks,
  save: keep = (answers, osVersion) => saveMobileCheck(device.id, answers, osVersion),
  onClose,
  onSaved,
}: {
  device: Pick<MobileDevice, 'id' | 'name' | 'kind'>
  checks: MobileCheckDefinition[]
  /** For one that isn't on the list yet. */
  save?: (answers: Record<string, MobileAnswer>, osVersion: string) => Promise<MobileDevice>
  onClose: () => void
  onSaved: (updated: MobileDevice) => void
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const headingRef = useRef<HTMLHeadingElement>(null)
  const [step, setStep] = useState(0)
  const [answers, setAnswers] = useState<Record<string, MobileAnswer>>({})
  const [osVersion, setOsVersion] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const headingId = useId()
  const questionId = useId()
  const osId = useId()

  const total = checks.length
  const onSummary = step === total
  const current = checks[step]

  useEffect(() => {
    const dialog = dialogRef.current
    if (dialog && !dialog.open) dialog.showModal()
  }, [])

  // Usage count for the admin: a check was opened.
  useEffect(() => {
    recordUsage('phone_check_started')
  }, [])

  // Move focus to the new question, so screen readers read it.
  useLayoutEffect(() => {
    headingRef.current?.focus()
  }, [step])

  async function save() {
    setSaving(true)
    setError('')
    try {
      onSaved(await keep(answers, osVersion))
    } catch (caught) {
      setError(apiErrorMessage(caught, 'The check could not be saved.'))
      setSaving(false)
    }
  }

  const notDone = checks.filter((item) => answers[item.id] !== 'done')

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={headingId}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      className="m-auto w-[min(40rem,calc(100vw-1.5rem))] rounded-xl border border-slate-700 bg-[#0d1524] p-0 text-slate-100 backdrop:bg-slate-950/80"
    >
      <div className="p-5 sm:p-6">
        <div className="flex items-start justify-between gap-4">
          <p className="text-sm text-slate-400">
            Checking <span className="font-medium text-slate-200">{device.name}</span>
            {' · '}
            {onSummary ? 'Summary' : `Question ${step + 1} of ${total}`}
          </p>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:text-white"
            aria-label="Close without saving"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>
        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-slate-800" aria-hidden="true">
          <div className="h-full bg-cyan-500" style={{ width: `${(Math.min(step, total) / total) * 100}%` }} />
        </div>

        {!onSummary && current && (
          <div className="mt-5">
            <h2 id={headingId} ref={headingRef} tabIndex={-1} className="text-lg font-semibold text-white outline-none">
              {current.title}
            </h2>
            <p className="mt-2 text-sm text-slate-300">{current.why}</p>
            <div className="mt-4 rounded-lg border border-slate-800 bg-slate-950/60 p-4 text-sm text-slate-200">
              <p className="font-semibold text-cyan-300">How to check</p>
              <p className="mt-1">{current.how}</p>
            </div>
            <div role="group" aria-labelledby={questionId} className="mt-5">
              <p id={questionId} className="text-sm font-medium text-slate-200">Is this done on {device.name}?</p>
              <div className="mt-2 grid gap-2 sm:grid-cols-3">
                {(Object.keys(ANSWER_LABELS) as MobileAnswer[]).map((answer) => (
                  // One press answers and goes on. Back is there for a slip.
                  <button
                    key={answer}
                    type="button"
                    aria-pressed={answers[current.id] === answer}
                    onClick={() => {
                      setAnswers((previous) => ({ ...previous, [current.id]: answer }))
                      setStep((value) => value + 1)
                    }}
                    className={`min-h-12 rounded-lg border px-3 py-2.5 text-sm font-medium ${
                      answers[current.id] === answer
                        ? 'border-cyan-400 bg-cyan-500/10 text-white'
                        : 'border-slate-600 text-slate-100 hover:border-cyan-400'
                    }`}
                  >
                    {ANSWER_LABELS[answer]}
                  </button>
                ))}
              </div>
              <p className="mt-2 text-xs text-slate-400">“Not sure” counts as not done; the steps above show how to find out.</p>
            </div>
          </div>
        )}

        {onSummary && (
          <div className="mt-5">
            <h2 id={headingId} ref={headingRef} tabIndex={-1} className="text-lg font-semibold text-white outline-none">
              {notDone.length === 0 ? 'Everything is done' : `${total - notDone.length} of ${total} done`}
            </h2>
            {notDone.length > 0 && (
              <>
                <p className="mt-2 text-sm text-slate-300">Still to do. The steps stay on the device’s card after you save.</p>
                <ul className="mt-2 space-y-1 text-sm text-slate-200">
                  {notDone.map((item) => (
                    <li key={item.id} className="flex items-start gap-2">
                      <XCircle size={16} className="mt-0.5 shrink-0 text-red-400" aria-hidden="true" />
                      <span>
                        {item.title} <span className="text-slate-400">({ANSWER_LABELS[answers[item.id] ?? 'not_sure'].toLowerCase()})</span>
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            )}
            <label htmlFor={osId} className="mt-5 block text-sm font-medium text-slate-200">
              {device.kind === 'android' ? 'Android' : device.kind === 'ipad' ? 'iPadOS' : 'iOS'} version (optional)
            </label>
            <input
              id={osId}
              value={osVersion}
              onChange={(event) => setOsVersion(event.target.value)}
              maxLength={40}
              placeholder={device.kind === 'android' ? 'e.g. 16' : 'e.g. 26.2'}
              className={`${inputClass} mt-1 max-w-48`}
            />
            <p className="mt-3 text-xs text-slate-400">
              Saved as self-checked: your answers, not something Security Hub read from the device.
            </p>
            <div className="mt-3">
              <FormError message={error} />
            </div>
          </div>
        )}

        <div className="mt-6 flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => setStep((value) => Math.max(0, value - 1))}
            disabled={step === 0}
            className={secondaryButton}
          >
            <ChevronLeft size={16} aria-hidden="true" /> Back
          </button>
          {onSummary ? (
            <button type="button" onClick={save} disabled={saving} className={primaryButton}>
              <ClipboardCheck size={16} aria-hidden="true" />
              {saving ? 'Saving…' : 'Save this check'}
            </button>
          ) : answers[current.id] && (
            <button type="button" onClick={() => setStep((value) => value + 1)} className={secondaryButton}>
              Next <ChevronRight size={16} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
    </dialog>
  )
}

// -----------------------------------------
// One phone or tablet
// -----------------------------------------

/** Nothing to do here: every question of a check that still counts was answered with "Done". */
function allDone(device: MobileDevice, checks: MobileCheckDefinition[], lockNumber: boolean) {
  const latest = device.latest_check
  return Boolean(latest && !latest.unreadable && checks.length && checks.every((item) => latest.answers[item.id] === 'done')
    && !device.stale && !device.recheck_due && !(lockNumber && device.can_manage && device.kind !== 'ipad'))
}

function PhoneCard({
  justChecked,
  lockNumber,
  device,
  checks,
  people,
  isOwner,
  onCheck,
  onChanged,
  onError,
}: {
  device: MobileDevice
  /** They come straight from the questions: show what came out of them, with the first thing to fix open. */
  justChecked: boolean
  /** Nobody has said yet that the phone company locked the numbers. */
  lockNumber: boolean
  checks: MobileCheckDefinition[]
  people: User[] | null
  isOwner: boolean
  onCheck: () => void
  onChanged: (message: string) => Promise<void>
  onError: (message: string) => void
}) {
  const [renaming, setRenaming] = useState(false)
  const [name, setName] = useState(device.name)
  const [busy, setBusy] = useState(false)
  // Null: as one line, when everything passes, until someone opens it.
  const [open, setOpen] = useState<boolean | null>(null)
  const nameId = useId()
  const whoseId = useId()
  const latest = device.latest_check
  const notDone = latest ? checks.filter((item) => latest.answers[item.id] !== 'done') : []
  const done = latest ? checks.filter((item) => latest.answers[item.id] === 'done') : []

  async function act(work: () => Promise<unknown>, message: string) {
    setBusy(true)
    try {
      await work()
      await onChanged(message)
    } catch (caught) {
      onError(apiErrorMessage(caught, 'That could not be saved.'))
    } finally {
      setBusy(false)
    }
  }

  async function rename(event: FormEvent) {
    event.preventDefault()
    await act(() => updateMobileDevice(device.id, { name }), `Renamed to ${name.trim()}.`)
    setRenaming(false)
  }

  const title = useRef<HTMLHeadingElement>(null)
  const result = latest?.id
  useLayoutEffect(() => {
    if (!justChecked || !result) return
    title.current?.scrollIntoView({ block: 'start' })
    title.current?.focus({ preventScroll: true })
  }, [justChecked, result])

  const passes = allDone(device, checks, lockNumber)
  if (passes && !(open ?? justChecked)) {
    return (
      <PassingDevice
        icon={<KindIcon kind={device.kind} />}
        name={device.name}
        what={`All ${checks.length} done`}
        when={`Self-checked ${longDate(latest!.checked_at)}`}
        closed={open === false}
        onOpen={() => setOpen(true)}
      />
    )
  }

  return (
    <li className={card}>
      {passes && <BackToOneLine name={device.name} onClose={() => setOpen(false)} />}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          {renaming ? (
            <form onSubmit={rename} className="flex flex-wrap items-end gap-2">
              <div>
                <label htmlFor={nameId} className="mb-1 block text-xs text-slate-400">Name</label>
                <input id={nameId} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} required className={inputClass} />
              </div>
              <button type="submit" disabled={busy || !name.trim()} className={secondaryButton}>Save</button>
              <button type="button" onClick={() => { setRenaming(false); setName(device.name) }} className="px-2 py-2.5 text-sm text-slate-300 hover:text-white">
                Cancel
              </button>
            </form>
          ) : (
            <h3 ref={title} tabIndex={-1} className="flex scroll-mt-24 items-center gap-2 font-semibold text-white focus:outline-none">
              <KindIcon kind={device.kind} />
              <span className="truncate">{device.name}</span>
            </h3>
          )}
          <p className="mt-1 text-sm text-slate-400">
            {KIND_LABELS[device.kind]} · {device.owner_name ? `${device.owner_name}’s` : 'Shared, nobody’s in particular'}
          </p>
        </div>
        <span
          className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${
            latest ? 'border-violet-400/40 bg-violet-500/10 text-violet-200' : 'border-slate-600 text-slate-300'
          }`}
        >
          {latest ? `Self-checked ${longDate(latest.checked_at)}` : 'Not checked yet'}
        </span>
      </div>

      {device.stale ? (
        <p className="mt-3 flex items-start gap-2 rounded-lg border border-amber-400/40 bg-amber-500/10 p-3 text-sm text-amber-100">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
          Last checked over 180 days ago, so it no longer counts towards the score. Check it again.
        </p>
      ) : device.recheck_due ? (
        <p className="mt-3 flex items-start gap-2 text-sm text-amber-200">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
          Last checked over 90 days ago. Settings change with updates and new apps: time to check again.
        </p>
      ) : null}

      {latest?.unreadable && (
        <p className="mt-4 text-sm text-amber-200">
          {latest.done} of {latest.done + latest.not_done} done, but the answers can’t be read. Check it again to replace them.
        </p>
      )}

      {latest && !latest.unreadable && (
        <div className="mt-4">
          <p className="text-sm text-slate-300">
            {notDone.length === 0
              ? `All ${checks.length} done.`
              : `${done.length} of ${checks.length} done. ${notDone.length} to fix:`}
            {latest.checked_by && <span className="text-slate-400"> Answered by {latest.checked_by}.</span>}
          </p>
          {notDone.length > 0 && (
            <ul className="mt-3 space-y-2">
              {notDone.map((item, index) => (
                <li key={item.id}>
                  <details open={justChecked && index === 0 ? true : undefined} className="rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-sm">
                    <summary className="flex cursor-pointer items-start gap-2 text-slate-100">
                      {latest.answers[item.id] === 'not_sure' ? (
                        <HelpCircle size={16} className="mt-0.5 shrink-0 text-amber-300" aria-hidden="true" />
                      ) : (
                        <XCircle size={16} className="mt-0.5 shrink-0 text-red-400" aria-hidden="true" />
                      )}
                      <span>
                        {item.title}
                        <span className="text-slate-400"> ({ANSWER_LABELS[latest.answers[item.id] ?? 'not_sure'].toLowerCase()})</span>
                        {item.core && <span className="ml-2 rounded bg-red-500/15 px-1.5 py-0.5 text-xs text-red-200">Important</span>}
                      </span>
                    </summary>
                    <p className="mt-2 text-slate-300">{item.why}</p>
                    <p className="mt-2 text-slate-200"><span className="font-semibold text-cyan-300">How to fix: </span>{item.how}</p>
                  </details>
                </li>
              ))}
            </ul>
          )}
          {done.length > 0 && (
            <details className="mt-3 text-sm">
              <summary className="cursor-pointer font-medium text-cyan-300 hover:underline">Show what’s done ({done.length})</summary>
              <ul className="mt-2 space-y-1">
                {done.map((item) => (
                  <li key={item.id} className="flex items-start gap-2 text-slate-300">
                    <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-emerald-400" aria-hidden="true" />
                    {item.title}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}

      {lockNumber && device.can_manage && device.kind !== 'ipad' && (
        <details className="mt-4 rounded-lg border border-slate-800 p-3 text-sm">
          <summary className="cursor-pointer font-medium text-slate-200">To do: lock its number at the phone company</summary>
          <div className="mt-3">
            <PhoneLock />
            <p className="mt-2 text-sm leading-6 text-slate-300">
              Done? Say so under “Phone company” on the Online accounts page, and this goes away. Not your plan? Ask the person who pays for it.
            </p>
          </div>
        </details>
      )}

      {device.can_manage ? (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <button type="button" onClick={onCheck} disabled={busy} className={latest ? secondaryButton : primaryButton}>
            <ClipboardCheck size={16} aria-hidden="true" />
            {latest ? 'Check again' : 'Check now'}
          </button>
          {!renaming && (
            <button type="button" onClick={() => setRenaming(true)} disabled={busy} className="inline-flex items-center gap-1.5 px-2 py-2.5 text-sm text-slate-300 hover:text-white">
              <Pencil size={15} aria-hidden="true" /> Rename
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              if (window.confirm(`Remove ${device.name} and its checks?`)) {
                void act(() => removeMobileDevice(device.id), `${device.name} removed.`)
              }
            }}
            disabled={busy}
            className="inline-flex items-center gap-1.5 px-2 py-2.5 text-sm text-slate-300 hover:text-red-300"
          >
            <Trash2 size={15} aria-hidden="true" /> Remove
          </button>
          {isOwner && people && (
            <div className="ml-auto flex items-center gap-2">
              <label htmlFor={whoseId} className="text-xs text-slate-400">Whose</label>
              <select
                id={whoseId}
                value={device.owner_user_id ?? ''}
                disabled={busy}
                onChange={(event) => {
                  const value = event.target.value === '' ? null : Number(event.target.value)
                  void act(() => updateMobileDevice(device.id, { owner_user_id: value }), 'Updated whose device it is.')
                }}
                className="rounded-lg border border-slate-600 bg-slate-950 px-2 py-1.5 text-sm text-slate-100"
              >
                <option value="">Shared</option>
                {people.filter((person) => person.is_active || person.id === device.owner_user_id).map((person) => (
                  <option key={person.id} value={person.id}>{person.name}</option>
                ))}
              </select>
            </div>
          )}
        </div>
      ) : (
        <p className="mt-4 text-xs text-slate-400">Only {device.owner_name ?? 'an owner'} or a workspace owner can check this device.</p>
      )}
    </li>
  )
}

// -----------------------------------------
// The section on the Devices page
// -----------------------------------------

function AddPhoneForm({
  isOwner,
  me,
  people,
  onAdded,
  onCancel,
}: {
  isOwner: boolean
  me: number
  people: User[] | null
  onAdded: (device: MobileDevice) => void
  onCancel: () => void
}) {
  const [name, setName] = useState('')
  const [kind, setKind] = useState<MobileKind>('iphone')
  const [whose, setWhose] = useState<string>(String(me))
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const nameId = useId()
  const kindId = useId()
  const whoseId = useId()

  async function submit(event: FormEvent) {
    event.preventDefault()
    setSaving(true)
    setError('')
    try {
      const owner = isOwner ? (whose === '' ? null : Number(whose)) : undefined
      onAdded(await addMobileDevice({ name, kind, ...(owner === undefined ? {} : { owner_user_id: owner }) }))
    } catch (caught) {
      setError(apiErrorMessage(caught, 'The device could not be added.'))
      setSaving(false)
    }
  }

  return (
    <form onSubmit={submit} className={`${card} space-y-4`} aria-label="Add a phone or tablet">
      <div className="grid gap-4 sm:grid-cols-3">
        <div>
          <label htmlFor={nameId} className="mb-1 block text-sm font-medium text-slate-200">Name</label>
          <input id={nameId} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} required placeholder="Sam’s iPhone" className={inputClass} />
        </div>
        <div>
          <label htmlFor={kindId} className="mb-1 block text-sm font-medium text-slate-200">Type</label>
          <select id={kindId} value={kind} onChange={(e) => setKind(e.target.value as MobileKind)} className={inputClass}>
            {(Object.keys(KIND_LABELS) as MobileKind[]).map((value) => (
              <option key={value} value={value}>{KIND_LABELS[value]}</option>
            ))}
          </select>
        </div>
        {isOwner && people && (
          <div>
            <label htmlFor={whoseId} className="mb-1 block text-sm font-medium text-slate-200">Whose is it?</label>
            <select id={whoseId} value={whose} onChange={(e) => setWhose(e.target.value)} className={inputClass}>
              {people.filter((person) => person.is_active).map((person) => (
                <option key={person.id} value={person.id}>{person.id === me ? `${person.name} (you)` : person.name}</option>
              ))}
              <option value="">Shared, nobody in particular</option>
            </select>
          </div>
        )}
      </div>
      <FormError message={error} />
      <div className="flex flex-wrap gap-2">
        <button type="submit" disabled={saving || !name.trim()} className={primaryButton}>
          <Plus size={16} aria-hidden="true" /> {saving ? 'Adding…' : 'Add'}
        </button>
        <button type="button" onClick={onCancel} className={secondaryButton}>Cancel</button>
      </div>
    </form>
  )
}

/** "Check this iPhone": who it's for and what it is are known, so it's only saved once the questions are answered. */
function draftOf(user: Pick<User, 'name'>, kind: MobileKind) {
  const first = user.name.trim().split(/\s+/)[0]
  return { id: 0, kind, name: first ? `${first}’s ${kind === 'android' ? 'phone' : KIND_LABELS[kind]}` : KIND_LABELS[kind] }
}

export default function Phones({ user, start = null }: { user: Pick<User, 'id' | 'role' | 'name'>; start?: DeviceStart | null }) {
  const isOwner = user.role === 'owner'
  const [devices, setDevices] = useState<MobileDevice[] | null>(null)
  const [checks, setChecks] = useState<Definitions | null>(null)
  const [people, setPeople] = useState<User[] | null>(null)
  const [adding, setAdding] = useState(start === 'phone')
  const [draft, setDraft] = useState(() => {
    const kind = thisDevice()
    return start === 'this-phone' && isHandheld(kind) ? draftOf(user, kind) : null
  })
  const added = useRef<MobileDevice | null>(null)
  const [justChecked, setJustChecked] = useState<number | null>(null)
  const [typed, setTyped] = useState('')
  const [checking, setChecking] = useState<MobileDevice | null>(null)
  const [error, setError] = useState('')
  const loading = useLoading('Unable to load phones and tablets.')
  const { attempt, loaded, failed } = loading
  const [message, setMessage] = useState('')
  const addButtonRef = useRef<HTMLButtonElement>(null)
  // The Add button is hidden while the form is open, so focus returns to it when it's back.
  const focusAddButton = useRef(false)

  useEffect(() => {
    let ignore = false
    Promise.all([getMobileDevices(), getMobileChecks(), isOwner ? getUsers() : Promise.resolve(null)])
      .then(([list, definitions, users]) => {
        if (ignore) return
        setDevices(list)
        setChecks(definitions)
        setPeople(users)
        loaded()
      })
      .catch((caught) => {
        if (!ignore) failed(caught)
      })
    return () => {
      ignore = true
    }
  }, [isOwner, attempt, loaded, failed])

  // Without an answer it isn't asked: better no to-do than a wrong one.
  const [lockNumbers, setLockNumbers] = useState(false)
  useEffect(() => {
    let current = true
    getOnlineAccounts().then((page) => current && setLockNumbers(!numbersLocked(page.accounts)), () => {})
    return () => {
      current = false
    }
  }, [])

  const saveDraft = useCallback(async (answers: Record<string, MobileAnswer>, osVersion: string) => {
    // Kept when only the second half fails, so trying again doesn't add it twice.
    added.current ??= await addMobileDevice({ name: draft!.name, kind: draft!.kind })
    return saveMobileCheck(added.current.id, answers, osVersion)
  }, [draft])

  async function changed(text: string) {
    setMessage(text)
    setError('')
    loading.reload()
  }

  const found = (devices ?? []).filter((device) => hasWords(typed, device.name, KIND_LABELS[device.kind], device.owner_name ?? 'shared'))

  return (
    <section aria-labelledby="phones-heading" className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="max-w-2xl">
          <h2 id="phones-heading" tabIndex={-1} className="scroll-mt-24 font-semibold text-white focus:outline-none">Phones and tablets</h2>
          <p className="mt-1 text-sm leading-6 text-slate-300">
            Phones and tablets can’t run the checker, so you check them yourself: about 5 minutes with the device in
            hand, one setting at a time, with the steps for each. Results are marked <strong className="font-semibold text-violet-200">self-checked</strong>,
            count half as much as checked results in the score, and stop counting after 180 days.
          </p>
        </div>
        {loading.ready && !adding && (
          <button
            ref={(button) => {
              addButtonRef.current = button
              if (button && focusAddButton.current) {
                focusAddButton.current = false
                button.focus()
              }
            }}
            type="button"
            onClick={() => setAdding(true)}
            className="inline-flex shrink-0 items-center justify-center gap-2 rounded-lg border border-cyan-500 px-4 py-2.5 text-sm font-semibold text-cyan-200 hover:bg-cyan-500/10"
          >
            <Plus size={17} aria-hidden="true" /> Add a phone or tablet
          </button>
        )}
      </div>

      <FormError message={error} />
      <LoadError loading={loading} />
      <p role="status" className="sr-only">{message}</p>

      {adding && (
        <AddPhoneForm
          isOwner={isOwner}
          me={user.id}
          people={people}
          onCancel={() => {
            focusAddButton.current = true
            setAdding(false)
          }}
          onAdded={(device) => {
            // Adding doesn't start the check: it has its own Check now button,
            // for when the person has the device with them.
            focusAddButton.current = true
            setAdding(false)
            setTyped('')  // it may not be among the found ones
            void changed(`${device.name} added. Use Check now when you have it with you.`)
          }}
        />
      )}

      {devices === null || checks === null ? (
        !loading.error && <p role="status" className="text-sm text-slate-400">Loading phones and tablets…</p>
      ) : devices.length === 0 ? (
        !adding && (
          <p className={`${card} text-sm text-slate-400`}>
            No phones or tablets yet. Add {isOwner ? 'one' : 'yours'} to check its screen lock, updates, Find My and more.
          </p>
        )
      ) : (
        <>
          <Find
            typed={typed} onType={setTyped} found={found.length} of={devices.length} one="phone or tablet" several="phones and tablets"
            by="By name, kind or person" none="No phone or tablet matches. Try fewer letters."
          />
          <ul className="grid gap-4 xl:grid-cols-2">
            {[...found].sort((a, b) => Number(allDone(a, checks[a.kind], lockNumbers)) - Number(allDone(b, checks[b.kind], lockNumbers))).map((device) => (
              <PhoneCard
                key={device.id}
                device={device}
                justChecked={justChecked === device.id}
                lockNumber={lockNumbers}
                checks={checks[device.kind]}
                people={people}
                isOwner={isOwner}
                onCheck={() => setChecking(device)}
                onChanged={changed}
                onError={setError}
              />
            ))}
          </ul>
        </>
      )}

      {draft && checks && (
        <CheckWalkthrough
          device={draft}
          checks={checks[draft.kind]}
          save={saveDraft}
          onClose={() => {
            setDraft(null)
            if (added.current) void changed(`${added.current.name} added.`)
          }}
          onSaved={(updated) => {
            setDraft(null)
            setJustChecked(updated.id)
            void changed(`Check saved for ${updated.name}: ${updated.latest_check?.done ?? 0} of ${checks[updated.kind].length} done.`)
          }}
        />
      )}

      {checking && checks && (
        <CheckWalkthrough
          device={checking}
          checks={checks[checking.kind]}
          onClose={() => setChecking(null)}
          onSaved={(updated) => {
            setChecking(null)
            setJustChecked(updated.id)
            void changed(`Check saved for ${updated.name}: ${updated.latest_check?.done ?? 0} of ${checks[updated.kind].length} done.`)
          }}
        />
      )}
    </section>
  )
}
