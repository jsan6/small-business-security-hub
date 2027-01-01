import { useEffect, useId, useState, type FormEvent } from 'react'
import { ShieldAlert } from 'lucide-react'

import { apiErrorMessage } from '../services/api'
import { getBreachWatches, markBreachesSeen, stopWatching, watchAddress, type Breach, type BreachWatch, type BreachWatches } from '../services/breachWatch'
import { shortDate } from '../utils/dates'

const SITE = 'https://haveibeenpwned.com'
const link = 'text-sm font-medium text-cyan-300 hover:underline disabled:opacity-60'
const secondary = 'rounded-lg border border-slate-600 px-3 py-2 text-sm font-medium text-slate-100 hover:border-cyan-400 disabled:opacity-60'
const Source = () => <a href={SITE} target="_blank" rel="noreferrer" className="text-cyan-300 underline">Have I Been Pwned<span className="sr-only"> (opens a new tab)</span></a>

function OneBreach({ breach }: { breach: Breach }) {
  return (
    <li>
      <strong className="font-medium text-white">{breach.title}</strong>
      {breach.domain && breach.domain.toLowerCase() !== breach.title.toLowerCase() && ` (${breach.domain})`}
      {breach.date && `, ${breach.date.slice(0, 4)}`}
      {breach.leaked.length > 0 && <span className="block text-slate-400">Leaked: {breach.leaked.join(', ')}</span>}
    </li>
  )
}

function Watched({ watch, on, onSeen, onStop }: { watch: BreachWatch; on: boolean; onSeen: () => void; onStop: () => void }) {
  const fresh = watch.breaches.filter((breach) => breach.new)
  const older = watch.breaches.filter((breach) => !breach.new)
  return (
    <li className="space-y-2 p-4">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
        <div className="min-w-0 flex-1 basis-60">
          <h3 className="font-medium text-white">{watch.address ?? 'An address that can’t be read here'}</h3>
          <p className="text-slate-400">
            {!on ? 'Paused: breach alerts are switched off here.' : watch.checked_at ? `Last checked ${shortDate(watch.checked_at)}` : 'Not checked yet. The first answer can take an hour.'}
          </p>
        </div>
        <button type="button" onClick={onStop} aria-label={`Stop watching ${watch.address ?? 'it'}`} className={link}>Stop watching</button>
      </div>
      {fresh.length > 0 && (
        <div className="space-y-2 rounded-lg border border-amber-300/40 bg-amber-400/10 p-3">
          <p className="font-semibold text-amber-100">New since you’ve been watching</p>
          <ul className="list-disc space-y-1 pl-5">{fresh.map((breach) => <OneBreach key={breach.name} breach={breach} />)}</ul>
          <p>What to do:</p>
          <ol className="list-decimal space-y-1 pl-5">
            <li>Go to that website yourself, not through a link in a message, and change your password there.</li>
            <li>Used the same password somewhere else? Change it there too.</li>
            <li>Turn on two-step sign-in where you can.</li>
            <li>Expect scam messages that use what leaked. Nobody real asks for your password or a code.</li>
          </ol>
          <button type="button" onClick={onSeen} className={secondary}>Done, stop reminding me</button>
        </div>
      )}
      {older.length > 0 && (
        <details>
          <summary className="cursor-pointer font-medium text-cyan-300">{older.length} {older.length === 1 ? 'earlier breach' : 'earlier breaches'}</summary>
          <ul className="mt-2 list-disc space-y-1 pl-5">{older.map((breach) => <OneBreach key={breach.name} breach={breach} />)}</ul>
        </details>
      )}
      {watch.checked_at && watch.breaches.length === 0 && <p>Not in any breach they can show. That doesn’t prove it never leaked.</p>}
    </li>
  )
}

/** "Tell me when my email is in a data breach." Nothing at all is shown unless it's switched on for this server, or something is still watched. */
export default function BreachAlerts({ email }: { email: string }) {
  const [page, setPage] = useState<BreachWatches | null>(null)
  const [address, setAddress] = useState(email)
  const [agreed, setAgreed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [said, setSaid] = useState('')
  const addressId = useId()

  useEffect(() => {
    let current = true
    getBreachWatches().then((answer) => current && setPage(answer), () => {})
    return () => {
      current = false
    }
  }, [])

  if (!page || (!page.on && page.watches.length === 0)) return null

  async function trying(work: () => Promise<BreachWatch[]>, done: string) {
    setBusy(true)
    setError('')
    try {
      const watches = await work()
      setPage((now) => now && { ...now, watches })
      setSaid(done)
    } catch (problem) {
      setError(apiErrorMessage(problem, 'That didn’t work. Try again.'))
    } finally {
      setBusy(false)
    }
  }
  const { watches } = page

  function add(event: FormEvent) {
    event.preventDefault()
    void trying(async () => {
      const added = await watchAddress(address.trim())
      setAgreed(false)
      setAddress('')
      return [...watches, added]
    }, 'We’ll tell you in the bell when it’s in a new breach.')
  }

  return (
    <section aria-labelledby="breach-heading" className="space-y-3 text-sm leading-6 text-slate-300">
      <div>
        <h2 id="breach-heading" className="flex items-center gap-2 text-lg font-semibold text-white"><ShieldAlert size={18} className="text-cyan-300" aria-hidden="true" /> Breach alerts</h2>
        <p>When a company is hacked, lists of its customers often end up online. We can tell you when your email address is in a new one.</p>
      </div>
      {error && <p role="alert" className="rounded-lg border border-red-400/40 bg-red-500/10 p-3 text-red-200">{error}</p>}
      <p role="status" className={said ? 'text-emerald-200' : 'sr-only'}>{said}</p>
      {watches.length > 0 && (
        <ul className="divide-y divide-slate-800 rounded-xl border border-slate-800 bg-[#0d1524]">
          {watches.map((watch) => (
            <Watched key={watch.id} watch={watch} on={page.on}
              onSeen={() => void trying(async () => {
                const seen = await markBreachesSeen(watch.id)
                return watches.map((one) => (one.id === seen.id ? seen : one))
              }, 'Good. The reminder is gone.')}
              onStop={() => void trying(async () => {
                await stopWatching(watch.id)
                return watches.filter((one) => one.id !== watch.id)
              }, 'Stopped. What we found for it is deleted.')} />
          ))}
        </ul>
      )}
      {page.on && watches.length < page.most && (
        <form onSubmit={add} aria-label="Watch an email address" className="space-y-3 rounded-xl border border-slate-800 bg-[#0d1524] p-4">
          <div>
            <label htmlFor={addressId} className="block font-medium text-slate-200">Your email address</label>
            <input id={addressId} type="email" required maxLength={254} value={address} onChange={(event) => setAddress(event.target.value)}
              className="mt-1 block w-full max-w-md rounded-lg border border-slate-600 bg-slate-950 px-3 py-2.5 text-sm text-slate-100" />
          </div>
          <label className="flex items-start gap-3">
            <input type="checkbox" required checked={agreed} onChange={(event) => setAgreed(event.target.checked)} className="mt-1 h-5 w-5 shrink-0" />
            <span>This address is mine, and it may be sent to <Source />, a service outside Security Hub, once a day until I stop it.</span>
          </label>
          <button type="submit" disabled={busy || !agreed || !address.trim()} className={secondary}>Watch this address</button>
        </form>
      )}
      <p className="text-xs leading-5 text-slate-400">
        Breach information comes from <Source />. They don’t show everything here: breaches on sensitive websites are only shown on their own site, to the address’s owner.
      </p>
    </section>
  )
}
