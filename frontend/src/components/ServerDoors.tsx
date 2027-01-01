import { useCallback, useEffect, useState } from 'react'
import { CheckCircle2, CircleAlert, Info } from 'lucide-react'

import { apiErrorMessage, checkServerDoors, getServerDoors, setServerDoors, type Domain, type ServerDoors as Doors } from '../services/api'
import { SERVER_DOORS } from '../data/serverDoors'
import { useLoading } from '../utils/useLoading'
import CopyButton from './CopyButton'
import { FormError } from './auth/fields'
import LoadError from './LoadError'

const primaryButton = 'rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:cursor-not-allowed disabled:opacity-60'
const linkButton = 'text-sm font-medium text-cyan-300 hover:underline disabled:opacity-60'

const list = (numbers: number[]) => (numbers.length ? numbers.join(', ') : 'none')

/** Which doors are open on the server of a verified domain (owners only). */
export default function ServerDoors({ domain }: { domain: Domain }) {
  const [state, setState] = useState<Doors | null>(null)
  const [mine, setMine] = useState(false)
  const [busy, setBusy] = useState<'check' | 'save' | null>(null)
  const [error, setError] = useState('')
  const loading = useLoading('The doors of this server couldn’t be loaded. Try again.')
  const { attempt, loaded, failed } = loading

  const load = useCallback(() => getServerDoors(domain.id), [domain.id])
  useEffect(() => {
    let current = true
    load().then((found) => {
      if (!current) return
      setState(found)
      loaded()
    }, (problem) => current && failed(problem))
    return () => {
      current = false
    }
  }, [load, loaded, failed, attempt])

  async function doing(what: 'check' | 'save', work: () => Promise<Doors>, otherwise: string) {
    setBusy(what)
    setError('')
    try {
      setState(await work())
      if (what === 'check') setMine(false)
    } catch (problem) {
      setError(apiErrorMessage(problem, otherwise))
    }
    setBusy(null)
  }

  function check() {
    if (!mine) {
      setError('Tick the box first.')
      return
    }
    void doing('check', () => checkServerDoors(domain.id), 'The check couldn’t be done. Try again in a minute.')
  }

  const found = state?.found
  const kind = (number: number) => state?.doors.find((item) => item.number === number)?.door ?? ''
  const toggle = (number: number, yes: boolean) => state && void doing('save', () => setServerDoors(
    domain.id, state.doors.map((item) => item.number).filter((item) => (item === number ? yes : state.should_be_open.includes(item)))),
  'That couldn’t be saved. Try again.')

  return (
    <section aria-labelledby="server-doors" className="rounded-xl border border-slate-800 bg-[#0d1524] p-5 text-sm leading-6 text-slate-300">
      <h3 id="server-doors" className="font-semibold text-white">Open doors on its server</h3>
      <p className="mt-1 max-w-3xl">
        A “door” (a port) is where a server waits for connections. On the internet, an open one is often found within hours. This
        tries {state ? state.doors.length : 'a few'} common ones, never signs in, and sends nothing through them.
      </p>
      <LoadError loading={loading} />

      <div role="status">{busy === 'check' && <p className="mt-3 text-slate-100">Checking that it’s yours, then trying each door. This can take half a minute.</p>}</div>

      {state && found && (
        <div className="mt-4">
          {!found.answered ? (
            <p className="flex items-start gap-2 text-slate-200"><Info size={16} className="mt-1 shrink-0 text-slate-400" aria-hidden="true" />
              No door answered this time, although the website did. Something may be blocking the check, so this doesn’t say they’re closed.</p>
          ) : found.unexpected.length === 0 ? (
            <p className="flex items-start gap-2 text-slate-200"><CheckCircle2 size={16} className="mt-1 shrink-0 text-emerald-300" aria-hidden="true" />
              Nothing is open that shouldn’t be, of the doors on this list.</p>
          ) : (
            <>
              <p className="flex items-start gap-2 font-medium text-white"><CircleAlert size={16} className="mt-1 shrink-0 text-amber-300" aria-hidden="true" />
                {found.unexpected.length === 1 ? 'One door is open that you didn’t say should be' : `${found.unexpected.length} doors are open that you didn’t say should be`}</p>
              <ul className="mt-2 divide-y divide-slate-800">
                {found.unexpected.map((number) => {
                  const words = SERVER_DOORS[kind(number)]
                  return (
                    <li key={number} className="py-3">
                      <p className="font-medium text-white">{words.title} <span className="font-normal text-slate-400">(port {number})</span></p>
                      <p className="max-w-3xl">{words.what}</p>
                      <div className="mt-1 flex flex-wrap items-start gap-x-5 gap-y-1">
                        <details className="min-w-0">
                          <summary className={`cursor-pointer ${linkButton}`}>How to close it</summary>
                          <ol className="mt-2 max-w-3xl list-decimal space-y-1 pl-5">{words.close.map((step) => <li key={step}>{step}</li>)}</ol>
                        </details>
                        <button type="button" disabled={busy !== null} onClick={() => toggle(number, true)} aria-label={`It should be open: port ${number}`} className={linkButton}>It should be open</button>
                      </div>
                    </li>
                  )
                })}
              </ul>
            </>
          )}
          <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-4">
            <dt className="text-slate-400">Open now</dt><dd className="text-slate-200">{list(found.open)}</dd>
            <dt className="text-slate-400">Checked</dt>
            <dd className="text-slate-200">{new Date(found.at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}, at {found.address}</dd>
          </dl>
          <details className="mt-3">
            <summary className={`cursor-pointer ${linkButton}`}>What should be open: {list(state.should_be_open)}</summary>
            <fieldset disabled={busy !== null} className="mt-2 grid gap-x-6 gap-y-1 sm:grid-cols-2">
              <legend className="mb-1">Anything else that’s open is flagged.</legend>
              {state.doors.map(({ number, door }) => (
                <label key={number} className="flex items-start gap-2 text-slate-200">
                  <input type="checkbox" checked={state.should_be_open.includes(number)} onChange={(event) => toggle(number, event.target.checked)} className="mt-1 h-4 w-4 shrink-0 accent-cyan-500" />
                  {number}, {SERVER_DOORS[door].title[0].toLowerCase() + SERVER_DOORS[door].title.slice(1)}
                </label>
              ))}
            </fieldset>
          </details>
        </div>
      )}

      {state && busy !== 'check' && (state.again_in > 0 ? (
        <p className="mt-3 text-slate-400">You can check it again in {Math.ceil(state.again_in / 60)} minute{state.again_in > 60 ? 's' : ''}.</p>
      ) : (
        <div className="mt-4 border-t border-slate-800 pt-4">
          <p className="font-medium text-white">First show that the server is yours too</p>
          <p className="max-w-3xl">
            The DNS record shows that the name is yours, but a name can point at anyone’s server. So put this one line in a file on the
            server, at <code className="break-all font-mono text-cyan-200">{domain.name}{state.file}</code>. It’s read again before every check.
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <code className="break-all rounded bg-slate-900 px-2 py-1 font-mono text-cyan-200">{domain.verification_record}</code>
            <CopyButton text={domain.verification_record} label="Copy line" />
          </div>
          <label className="mt-3 flex max-w-3xl items-start gap-2 text-slate-200">
            <input type="checkbox" checked={mine} onChange={(event) => setMine(event.target.checked)} className="mt-1 h-4 w-4 shrink-0 accent-cyan-500" />
            This server is mine, or I’m allowed to check it. It isn’t shared hosting, or a service such as Cloudflare, Shopify or Squarespace.
          </label>
          <button type="button" onClick={check} className={`mt-3 ${primaryButton}`}>{found ? 'Check again' : 'Check which doors are open'}</button>
        </div>
      ))}
      <div className="mt-3"><FormError message={error} /></div>
    </section>
  )
}
